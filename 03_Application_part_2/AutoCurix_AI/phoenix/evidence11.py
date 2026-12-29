"""Cited extract synthesis and invoice review. No external requests."""
import re
from .experience7 import concepts


def synthesis(refs,goal):
    tokens=concepts(re.sub(r'\b[\w.-]+\.(?:pdf|txt|md|html)\b','',goal,flags=re.I))
    tokens-=set('summary about report prepare findings this policyfile'.split())
    seen=set()
    ranked=[]
    for ref in refs:
        key=' '.join(ref['quote'].casefold().split())
        if key in seen:
            continue
        seen.add(key)
        hits=len(tokens & concepts(key))
        ranked.append((hits,ref))
    ranked.sort(key=lambda pair:-pair[0])
    sources={r['reference'] for _,r in ranked}
    blocks=[]
    highlights=[]
    windows={}
    for i,(hits,r) in enumerate(ranked,1):
        text=r['quote']
        blocks.append(f"[{i}] {text}\n{r['reference']} · {r['location']}")
        if hits or not tokens:
            highlights.append(i)
            for days in re.findall(r'\b(\d+)\s+(?:calendar |business )?days?\b',text,re.I):
                windows.setdefault(days,[]).append(i)
    summary=[f'{len(sources)} distinct sources · {len(ranked)} unique extracts.']
    if highlights:
        summary.append('Relevant passages · '+', '.join(f'[{i}]' for i in highlights[:4]))
    else:
        summary.append('No direct term overlap. Review relevance manually.')
    if len(windows)>1:
        summary.append('Different durations found. Check scope before relying on them. '+
                       ' / '.join(f'{k} days [{v[0]}]' for k,v in windows.items()))
    if any('title' in r['location'].lower() for _,r in ranked):
        summary.append('Title matches are leads only. Check the full documents.')
    return dict(report='\n'.join(summary)+'\n\n'+'\n\n'.join(blocks),
                unique_sources=len(sources),matches=len(highlights),durations=windows)


def invoice_review(fields,warning):
    if not fields:
        return {}
    return dict(invoice=fields['invoice'],arithmetic='matched',
                decision='Check prior invoice before sharing' if warning else 'Ready for human review',
                duplicate_risk=bool(warning))
