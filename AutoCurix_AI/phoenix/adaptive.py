"""Evidence-based choices for approved Studio workflows. No network or model calls."""
from hashlib import sha256
import re
from urllib.parse import parse_qs, urlsplit

from .local_inputs import _read


def words(text):
    return set(re.findall(r'[^\W_]+', text.casefold())) - set(
        'a an for from in on of to and by the with is about research investigate search please'.split())


def rank_references(refs, url):
    params = parse_qs(urlsplit(url).query)
    query = (params.get('gsrsearch') or params.get('query.bibliographic') or [''])[0]
    terms = words(query)
    ranked = []
    seen = set()
    for ref in refs:
        if ref['reference'] in seen:
            continue
        seen.add(ref['reference'])
        title = ref['quote'] if ref['location']=='Crossref title' else ref['location']
        hits = words(title) & terms
        coverage = (words(ref['quote']) & terms) | hits
        exact = title.strip().casefold() == query.strip().casefold()
        score = (exact, len(coverage), len(hits), -len(words(title)-terms))
        ranked.append((score, dict(ref, matched_terms=sorted(coverage))))
    ranked.sort(key=lambda x:x[0], reverse=True)
    # When a focused result exists, drop broad matches missing query concepts.
    full = bool(terms) and any(s[1]==len(terms) for s,_ in ranked)
    selected = [r for s,r in ranked if not full or s[1]==len(terms)]
    if not selected:
        raise ValueError('No usable references.')
    return dict(references=selected, excluded=len(refs)-len(selected),
                relevance='All search terms matched' if full else 'Weak term match. Review before relying on these results.')


def digest(cfg, location, name):
    return sha256(_read(*location(cfg,name))).hexdigest()


def prepare_retry(old, plan):
    """Only reuse checked local leaf reads. Recompute every downstream check."""
    if len(plan['stages'])!=len(old['stages']):
        raise ValueError('Workflow structure changed. Build a fresh plan.')
    plan['retry_of']=old['id']
    for s, prior in zip(plan['stages'],old['stages']):
        if any(s.get(k)!=prior.get(k) for k in ('id','tool','after','goal','kind')):
            raise ValueError('Workflow changed. Build a fresh plan.')
        s['previous']=prior['status']
        if 'options' not in s:
            continue
        # Do not switch files on a retry without showing the selected source.
        candidates=s['options']
        first=prior['sources'][0]
        if s['tool']!='research' or not first['url']:
            candidates.sort(key=lambda o:(o['name'],o['url'])!=(first['name'],first['url']))
        same = next((o for o in candidates if not o['url'] and o['digest'] and
                     o['name']==prior.get('name') and o['digest']==prior.get('sha256')),None)
        if (prior['status']=='checked' and prior['tool'] not in ('invoice','email') and not prior['after'] and same and
                prior.get('examples')==s.get('examples') and
                not any(src['url'] for src in prior['sources']) and
                prior.get('output') is not None):
            s['reuse']=dict(name=same['name'],sha256=same['digest'],source=same)
            s.pop('options')
    plan['reused']=sum('reuse' in s for s in plan['stages'])


def prior_output(store, cfg, location, plan, stage):
    import json
    proof=stage['reuse']
    row=store.query('SELECT record FROM workflows WHERE id=?',plan['retry_of'])
    if not row:
        raise ValueError('Earlier execution unavailable.')
    prior=json.loads(row[0][0])['stages'][stage['id']-1]
    if (prior.get('status')!='checked' or prior.get('name')!=proof['name'] or
            prior.get('sha256')!=proof['sha256'] or
            digest(cfg,location,proof['name'])!=proof['sha256']):
        raise ValueError('Saved evidence changed. Replan before continuing.')
    stage.update(name=prior['name'],sha256=prior['sha256'],reused_from=plan['retry_of'])
    return prior['output']


def learning(records):
    """Count actual outcomes. Reused results never earn fresh success credit."""
    groups={}
    for r in records:
        for step in r['stages']:
            if step.get('reused_from'):
                continue
            group=groups.setdefault(step['domain'],dict(checked=0,failed=0,blocked=0,recovered=0))
            status=step['status']
            if status in ('checked','failed','blocked'):
                group[status]+=1
            attempts=step.get('attempts',[])
            if status=='checked' and (step.get('previous')=='failed' or
                                      any(a['status']=='failed' for a in attempts)):
                group['recovered']+=1
    return groups


def target_revision(prior, plan):
    """Propose a unique case correction only on a pinned, reviewed profile."""
    for step in plan['stages']:
        if step['tool']!='train' or step.get('previous')!='failed':
            continue
        base=step['after'][0]-1
        if not plan['stages'][base].get('reuse'):
            continue
        columns=[c['column'] for c in prior['stages'][base]['output']['columns']]
        wanted=step['target']
        matches=[c for c in columns if c.casefold()==wanted.casefold()]
        if wanted not in columns and len(matches)==1 and re.fullmatch(r'[A-Za-z_]\w*',matches[0]):
            step.update(target=matches[0],change=dict(field='target',before=wanted,after=matches[0]),
                        label='Train and verify '+step['kind']+' · target '+matches[0])


def invoice_history(store, fields):
    """Flag duplicate IDs. Never infer that a historical draft was delivered."""
    duplicate=False
    for job in store.jobs():
        previous=(job.get('output') or {}).get('fields',{})
        if job['tool']=='invoice' and previous.get('invoice')==fields['invoice']:
            from decimal import Decimal
            if previous.get('currency')!=fields.get('currency'):
                return 'Invoice ID previously recorded with different amounts or currency. Reconcile before sending.'
            if any(Decimal(fields[k])!=Decimal(previous[k]) for k in ('tax','subtotal','total')):
                return 'Invoice ID previously recorded with different amounts. Reconcile before sending.'
            duplicate=True
    return 'Invoice ID seen before. Check for a duplicate.' if duplicate else ''
