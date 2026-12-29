"""Reviewed local recovery. Search over typed, allowlisted transformations only.

Past outcomes supply ordering evidence, never executable functions, source
contents or permission. The selected path is replayed against the approved file.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
import codecs
import csv
import re

from . import recovery12 as old, local_ranker, repair_ext as ext
from . import adapters13 as adapters, generalize14 as g, strategy14 as routes

from . import generalize15 as more, evidence15 as ev

MAX_PROBES = 24
MAX_DEPTH = 8
FORMAT = 'Decode marked UTF-32'
BOM = 'Strip repeated UTF-8 marker'
UNWRAP = 'Unwrap one fenced block'
SHARED = (*local_ranker.DECODERS, UNWRAP, ext.ENVELOPE, g.FRAME, more.GUTTER)
EXPECTED = (ValueError, ArithmeticError, SyntaxError, csv.Error, RecursionError)


def portable(method):
    return method in SHARED or adapters.is_separator(method)


def transport(method, raw, job):
    if method==more.GUTTER:
        return more.gutter(raw.decode('utf-8-sig'))
    if method==g.FRAME:
        return g.boundary(raw.decode('utf-8-sig'),job.get('tool')=='research')
    if method==ext.ENVELOPE:
        return ext.envelope(raw)
    if method==BOM:
        if raw.startswith(codecs.BOM_UTF8 * 2):
            return raw[len(codecs.BOM_UTF8):]
    elif method==FORMAT:
        if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
            return raw.decode('utf-32').encode()
    elif method==old.ENCODING:
        if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return old.transform(method,raw,job)
    elif method==UNWRAP:
        lines=raw.decode('utf-8-sig').splitlines(keepends=True)
        offset=0
        if job.get('tool')=='research':
            offset=next((i for i,s in enumerate(lines) if s.strip()),0)
            lines=lines[offset:]
        if len(lines)<3 or not re.fullmatch(r'(`{3}|~{3})(?:text|txt|csv|md|python|py)?',lines[0].strip(),re.I):
            return None
        if lines[-1].strip()!=lines[0].strip()[:3]:
            return None
        if any(line.strip().startswith(('```','~~~')) for line in lines[1:-1]):
            raise adapters.Review('Multiple code blocks. Supply one unambiguous input.')
        prefix='\n'*(1+offset) if job['tool']=='research' else ''
        return (prefix+''.join(lines[1:-1])).encode()
    return None


def diagnosis(raw,job,adapter):
    if raw.startswith((codecs.BOM_UTF32_LE,codecs.BOM_UTF32_BE,
                       codecs.BOM_UTF16_LE,codecs.BOM_UTF16_BE,codecs.BOM_UTF8*2)):
        return 'Marked text encoding', SHARED[:3]
    try:
        text=raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise adapters.Review('Unknown encoding. Supply UTF-8 or text with a supported byte order mark.')
    if '\0' in text:
        raise adapters.Review('Unexpected binary data. Select a text file.')
    if job.get('tool') in ('analysis','invoice','debug') and re.match(r'^L0*1: ',text):
        if job['tool']!='analysis' or ',' not in text.splitlines()[0] or text.splitlines()[0].partition(': ')[2].startswith('|'):
            if more.gutter(text):
                return 'Consecutive export line numbers',(more.GUTTER,)
    if text.startswith('--- BEGIN ') and g.boundary(text):
        return 'Single matched export frame',(g.FRAME,)
    if job.get('tool') in ('analysis','debug','invoice') and text.lstrip().startswith('{'):
        if ext.envelope(raw):
            return 'One labeled JSON text value',(ext.ENVELOPE,)
        if text.rstrip().endswith('}') and re.search(r'"(?:content|text)"\s*:',text[:1024]):
            raise adapters.Review('Ambiguous or invalid JSON wrapper. Supply one text or content string.')
    if text.lstrip().startswith(('```','~~~')) and text.strip().endswith(('```','~~~')):
        return 'Fenced source', (UNWRAP,)
    return adapter.diagnose(raw,job)


def skills(stage):
    r=stage.get('recovery12',{})
    return r.get('path') or ([r['method']] if r.get('method') else [])


def experience(records):
    """Project persisted workflow evidence without new tables or storing raw inputs."""
    stats=defaultdict(Counter)
    for stage,ok in old.observations(records):
        if stage.get('rejected14'):
            continue  # narrow evidence only, never punish every skill in a failed chain
        if stage.get('attempts') and 'Input changed' in str(stage['attempts'][0].get('error')):
            continue
        for method in skills(stage):
            stats[stage['domain'],method]['verified' if ok else 'failed']+=1
            if stage.get('recovery12',{}).get('shared',{}).get(method):
                stats[stage['domain'],method]['transferred']+=1
    return stats


def sequences(records, domain):
    """Learn conditional steps. A foreign sequence ends at its first specialist step."""
    counts=defaultdict(Counter)
    for stage,ok in old.observations(records):
        if stage.get('rejected14'):
            continue
        origin=stage['domain']
        if 'Input changed' in str(stage.get('error','')):
            continue
        prefix=()
        for method in skills(stage)[:MAX_DEPTH]:
            if origin!=domain and not portable(method):
                break
            counts[prefix,method][origin]+=1 if ok else -1
            prefix+=(method,)
    return counts


def dashboard(records):
    return [dict(domain=d, method=m, verified=c['verified'], failed=c['failed'],
                 transferred=c['transferred'], portable=portable(m))
            for (d,m),c in sorted(experience(records).items())]


def evidence(stats,domain,method):
    wins=losses=0
    peers=[]
    for (source,key),counts in stats.items():
        if key!=method or (domain!=source and not portable(method)):
            continue
        weight=2 if domain==source else 1
        wins+=weight*counts['verified']
        losses+=weight*counts['failed']
        if domain!=source and counts['verified']>counts['failed']:
            peers.append(source)
    return dict(score=round((wins+2)/(wins+losses+4),4),wins=wins,losses=losses,
                transfer=sorted(peers))


@dataclass
class Solution:
    raw: bytes
    path: tuple
    trace: list
    probes: int


def solve(raw,job,stats,domain,adapter,budget=MAX_PROBES,history=None,ranker=None,*,advisor=None,monitor=None):
    """Each diagnosis supplies only compatible methods. Never break semantic ties by popularity."""
    policy=advisor.policy if advisor else ev.FULL
    path=()
    trace=[] if monitor is None else monitor.setdefault('trace',[])
    seen={sha256(raw).digest()}
    probes=0
    while True:
        cause,options=diagnosis(raw,job,adapter)
        if not cause:
            return Solution(raw,path,trace,probes)
        if not options or len(path)>=MAX_DEPTH:
            raise adapters.Review(cause+' Review the input or revise the goal.')
        def support(method):
            observed=(history or {}).get((path,method),{})
            return {origin:n for origin,n in observed.items() if n>0}

        def priority(method):
            # A previously checked continuation outranks an unrelated success.
            return (-sum(support(method).values()),-evidence(stats,domain,method)['score'])
        ordered=sorted(options,key=priority)
        family_options=options[:-1] if options[-1] in (more.SPELLING,more.PRODUCT) else options
        group,layout=local_ranker.features(raw,family_options,job)
        detail=ev.subtype(raw,job,group,options) if policy.diagnosis else 'withheld'
        if monitor is not None:
            monitor.setdefault('diagnoses',[]).append(detail)
        scores=advisor.rank(domain,path,group,layout,options) if advisor else {}
        # Retain historic root-order semantics. Refine the continuation of a chain.
        if scores and (path or (policy.vector and not policy.graph and not policy.adaptive)):
            ordered.sort(key=lambda m:-scores[m]['priority'])
        if policy.diagnosis and path and group=='encoding':
            marked={'utf32':FORMAT,'utf16':old.ENCODING,'utf8-repeat':BOM}[detail]
            ordered.sort(key=lambda m:m!=marked)
        negatives=routes.penalties(getattr(ranker,'negatives',{}),domain,group,layout,options)
        def demoted(m):
            info=negatives.get(m,{})
            return bool(info.get('demoted') and (group in routes.GROUPS or info.get('failures')))
        ordered.sort(key=demoted)
        hint=ranker.recommend(group,layout) if group and ranker else None
        if hint and (hint['method'] not in ordered or demoted(hint['method'])):
            hint=None
        if hint:
            hint['previous_first']=ordered[0]
            ordered.remove(hint['method'])
            ordered.insert(0,hint['method'])
        if not policy.retry and len(ordered)>1 and group in routes.GROUPS:
            ordered=ordered[:1]
        candidates=[]
        # A cheaper valid edit takes precedence over a broader rewrite. Even
        # a confident model cannot suppress a narrower solution or an ambiguity.
        priority_family=group in routes.GROUPS
        best=len(options)
        ties={}
        for method in ordered:
            if priority_family and options.index(method)>=best:
                continue
            if method in path:
                continue
            if policy.prevention and path and ev.impossible(raw,method,group) and (not hint or hint['method']!=method):
                if monitor is not None:
                    monitor['prevented']=monitor.get('prevented',0)+1
                continue
            if policy.diagnosis and path and group=='python' and ev.excluded_by_structure(raw,method,job):
                continue
            if probes>=budget:
                raise adapters.Review('Recovery budget reached. Simplify the source and rebuild.')
            probes+=1
            prior=evidence(stats,domain,method)
            try:
                result=apply_step(method,raw,job,adapter)
            except (adapters.Review,old.Ambiguous) as exc:
                if group!='python':
                    raise
                ties[options.index(method)]=exc
                best=min(best,options.index(method))
                result=None
            except EXPECTED:
                result=None
            step=dict(cause=cause,method=method,score=prior['score'],state='not applicable')
            step['diagnosis15']=detail
            if scores:
                step['evidence15']=scores[method]
            if hint:
                step['neural']=hint
            if group:
                step.update(family=group,layout=layout)
            if method in negatives:
                step['negative14']=dict(negatives[method],demoted=demoted(method))
            trace.append(step)
            if not result or len(result)>old.LIMIT or (method not in adapters.TERMINAL and sha256(result).digest() in seen):
                continue
            if priority_family:
                best=options.index(method)
                for previous in candidates:
                    previous[2]['state']='superseded'
                candidates.clear()
            if not priority_family and prior['losses']>=4 and prior['losses']>prior['wins']:
                raise adapters.Review('Repeated verification failures. Check this input manually.')
            step['state']='candidate'
            step['prior_context']=sorted(support(method))
            candidates.append((method,result,step))
            # Marker types are exclusive. The UTF-16 decoder rejects UTF-32.
            if method in SHARED:
                break
        if best in ties:
            raise ties[best]
        if not candidates and group=='python' and path:
            raise adapters.Review('Examples still fail. Supply a distinguishing example or revise the source.')
        if not candidates and group in ('python','research'):
            # Preserve standard handling for normal search and existing LLM fallback.
            return Solution(raw,path,trace,probes)
        if len(candidates)!=1:
            raise adapters.Review(('Ambiguous recovery. ' if candidates else 'No safe correction. ')+cause)
        method,raw,_=candidates[0]
        prior=evidence(stats,domain,method)
        if prior['losses']>=4 and prior['losses']>prior['wins']:
            raise adapters.Review('Repeated verification failures. Check this input manually.')
        seen.add(sha256(raw).digest())
        path+=method,
        if method in adapters.TERMINAL:
            return Solution(raw,path,trace,probes)


def apply_step(method,raw,job,adapter):
    if method in SHARED:
        return transport(method,raw,job)
    return adapter.transform(method,raw,job)


def prepare(stage,raw,records,training,*,policy=ev.FULL,budget=MAX_PROBES,monitor=None):
    job=stage['options'][0]
    adapter=adapters.REGISTRY.get(job['tool'])
    if (not adapter or not raw or len(raw)>old.LIMIT or training or job.get('url') or
            job['name'].lower().endswith(('.pdf','.html')) or
            job['goal'].lower().startswith('research summary of ')):
        return old.prepare(stage,raw,records,training)
    stats=experience(records) if policy.adaptive else {}
    initial=dict(job)
    trial={} if monitor is None else monitor
    domain=stage['domain']
    try:
        solved=solve(raw,job,stats,domain,adapter,budget=min(budget,MAX_PROBES),
                     history=sequences(records,domain) if policy.graph else None,
                     ranker=local_ranker.Ranker(records) if policy.adaptive else None,
                     advisor=ev.Evidence(records,policy),monitor=trial)
    except (adapters.Review,old.Ambiguous) as exc:
        job.clear()
        job.update(initial)
        stage['clarify12']=str(exc)[:240]
        stage['diagnostic15']=dict(status='review',reason=stage['clarify12'],
                                  findings=trial.get('diagnoses',[]),checks=len(trial.get('trace',[])))
        return raw
    except EXPECTED:
        job.clear()
        job.update(initial)
        # Older syntax-only or specialist fallback may still apply.
        return old.prepare(stage,raw,records,training)
    if not solved.path:
        return old.prepare(stage,raw,records,training)
    path=list(solved.path)
    entry=evidence(stats,domain,path[-1])
    shared={m:evidence(stats,domain,m)['transfer'] for m in path if portable(m)}
    entry['transfer']=sorted({peer for peers in shared.values() for peer in peers})
    digest=sha256(solved.raw).hexdigest()
    label=' → '.join(path)
    try:
        preview=adapter.preview(solved.raw,job,path)
    except EXPECTED as exc:
        job.clear()
        job.update(initial)
        stage['clarify12']='Correction could not be verified. '+str(exc)[:160]
        return raw
    paired=ev.intervention(raw,job,adapter,solved)
    stage['recovery12']=dict(entry,studio15=True,intervention15=paired,method=label,path=path,shared=shared,trace=solved.trace,
                            probes=solved.probes,cause=solved.trace[0]['cause'],confidence='review',
                            version=13,studio14=True,digest=digest,alternatives=[],preview=preview)
    job.update(method12=label,expected12=digest,path13=path)
    return solved.raw


def replay(job,raw):
    adapter=adapters.REGISTRY[job['tool']]
    path=job['path13']
    if not 1<=len(path)<=MAX_DEPTH or len(set(path))!=len(path) or ' → '.join(path)!=job['method12']:
        raise ValueError('Invalid recovery path. Rebuild the plan.')
    for method in path:
        _,choices=diagnosis(raw,job,adapter)
        if method not in choices:
            raise ValueError('Incompatible recovery. Rebuild the plan.')
        raw=apply_step(method,raw,job,adapter)
        if not raw or len(raw)>old.LIMIT:
            raise ValueError('Recovery evidence changed. Rebuild the plan.')
    if sha256(raw).hexdigest()!=job['expected12']:
        raise ValueError('Recovery changed. Rebuild the plan.')
    if job['path13'][-1] not in adapters.TERMINAL:
        cause,_=diagnosis(raw,job,adapter)
        if cause and job['tool']!='research':
            raise ValueError('Recovery did not verify.')
        if cause:
            adapter.preview(raw,job,path)
    return raw
