"""Read-only workflow evidence. Suggestions cannot grant approval or create sources."""
from collections import Counter, defaultdict
import json
import re

from .experience7 import concepts

DOMAINS = ('Data science','Software engineering','Research','Business automation')
RULES = (
    ('input changed|dataset changed|fingerprint|resource changed','Input changed','Recheck the latest file and rebuild dependent checks'),
    ('width|headers|empty csv','CSV structure','Fix column counts and headers before profiling'),
    ('target|training|model did not','Training input','Verify target spelling, class counts and split size'),
    ('syntax|invalid python','Python syntax','Check parser feedback and review a revised draft'),
    ('example|arithmetic|numeric','Example mismatch','Review expected values and isolate the failing expression'),
    ('invoice|different amounts|subtotal|tax','Invoice discrepancy','Reconcile ID and amounts with the source document'),
    ('no matching|readable|references|no titles','Missing evidence','Narrow the search terms or review an alternate source'),
    ('http|timeout|timed out|provider|network','Provider unavailable','Review a different approved provider or import local evidence'),
    ('ollama','Local model unavailable','Check the local model and retry with reviewed settings'),
)
DEFAULTS = {
    'Data science':'Recheck the CSV schema and training assumptions',
    'Software engineering':'Check syntax and add independent examples',
    'Research':'Inspect cited passages and source relevance',
    'Business automation':'Review invoice totals and delivery scope',
}


def diagnosis(step):
    message = step.get('error','')
    for pattern, cause, action in RULES:
        if re.search(pattern,message,re.I):
            return dict(cause=cause,action=action,evidence=message[:220])
    return dict(cause='Unclassified failure',action=DEFAULTS.get(step['domain'],'Inspect the failed check'),
                evidence=message[:220])


def history(store):
    for raw, in store.query('SELECT record FROM workflows ORDER BY rowid DESC LIMIT 128'):
        try:
            row=json.loads(raw)
            if row['status'] in ('partial','checked','failed') and isinstance(row['stages'],list):
                yield row
        except (TypeError,ValueError,KeyError):
            continue


def episodes(records):
    for row in records:
        for s in row['stages']:
            if s.get('reused_from') or s.get('status') not in ('failed','checked'):
                continue
            yield row,s


def strategies(records):
    """Count only attempts linked to a failed parent, keyed by actual observed change."""
    parents={r['id']:r for r in records}
    tally=defaultdict(Counter)
    for row,s in episodes(records):
        parent=parents.get(row.get('retry_of'))
        if not parent or s.get('previous')!='failed' or s['id']>len(parent['stages']):
            continue
        old=parent['stages'][s['id']-1]
        if old['tool']!=s['tool'] or old['status']!='failed':
            continue
        option=(s.get('sources') or [{}])[0]
        original=(old.get('sources') or [{}])[0]
        if s.get('recovery12'):
            method=s['recovery12']['method']
        elif s.get('target')!=old.get('target'):
            method='Correct target'
        elif option.get('name')!=original.get('name'):
            method='Switch source'
        elif option.get('digest')!=original.get('digest'):
            method='Refresh input'
        elif option.get('repair_once'):
            method='Review extra repair pass'
        else:
            method='Retry reviewed settings'
        tally[s['domain'],diagnosis(old)['cause'],method][s['status']]+=1
    ranked=[]
    for (domain,cause,method),counts in tally.items():
        wins=counts['checked']
        n=wins+counts['failed']
        ranked.append(dict(domain=domain,cause=cause,method=method,wins=wins,total=n,
                           score=round((wins+1)/(n+2),4)))
    return sorted(ranked,key=lambda x:(-x['score'],-x['total'],x['method']))


def dashboard(store):
    records=list(history(store))
    stats={name:Counter(checked=0,failed=0,recall=0,assisted=0,assisted_ok=0,
                        baseline=0,baseline_ok=0,repairs=0,transfers=0) for name in DOMAINS}
    failures=[]
    for row,s in episodes(records):
        if s['domain'] not in stats:
            continue
        counts=stats[s['domain']]
        counts[s['status']]+=1
        counts['repairs']+=int(bool((s.get('output') or {}).get('repair_method')))
        if s['status']=='failed':
            failures.append(dict(domain=s['domain'],id=row['id'],step=s['id'],**diagnosis(s)))
        memory=s.get('memory11')
        if memory is None:
            continue
        counts['recall']+=int(memory['related']>0)
        counts['transfers']+=int(bool(memory['transfer']))
        if memory.get('override'):
            continue
        group='assisted' if memory['changed'] else 'baseline'
        counts[group]+=1
        counts[group+'_ok']+=int(s['status']=='checked')
    from .recovery12 import dashboard as recovery_summary
    from .skills13 import dashboard as skill_summary
    from .agent_review import history as review_history
    from .local_ranker import Ranker
    combined=review_history(store,records,negatives=True)
    ranker=Ranker(combined)
    counters=Counter()
    for ((domain,family,layout,method),kind),n in ranker.negatives.items():
        counters[kind]+=n
    return dict(feedback14=dict(counters),neural13=ranker.status(),skills13=skill_summary(combined),recovery12=recovery_summary(records),workflows=len(records),domains=stats,failures=failures[:12],ranked=strategies(records))


def fingerprint(s):
    first=(s.get('sources') or [{}])[0]
    return s.get('sha256') or first.get('digest')


def prepare(stage, records, retry):
    """Prefer evidence only among equally ranked local choices with identical content to prior checks."""
    options=stage['options']
    first=options[0]
    pool={o['name']:o for o in options if o.get('digest') and not o['url']
          and o.get('score')==first.get('score') and o['examples']==first['examples']}
    terms=concepts(stage['goal'])
    votes=Counter()
    latest={}
    failed=[]
    related=0
    transfer=''
    for row,old in episodes(records):
        name=old.get('name') or (old.get('sources') or [{}])[0].get('name')
        if name not in pool:
            continue
        same=fingerprint(old)==pool[name]['digest']
        if old['domain']!=stage['domain']:
            if not transfer and name==first['name'] and (not same or old['status']=='failed'):
                transfer=old['domain']+' used this file with '+('different contents' if not same else 'a failed check')+'. Review the selected evidence.'
            continue
        if old['tool']!=stage['tool'] or not same:
            continue
        prior=concepts(old.get('goal',''))
        # Never treat shared generic verbs alone as a match for a different subject.
        generic={'check','research','profile','debug','invoice','data','python','email','draft'}
        if terms-generic and not ((terms & prior)-generic):
            continue
        overlap=len(terms & prior)/max(1,min(len(terms),len(prior)))
        if overlap<.6:
            continue
        related+=1
        latest.setdefault(name,old['status'])
        votes[name]+=1 if old['status']=='checked' else -1
        if old['status']=='failed':
            failed.append((name,diagnosis(old)))
    if not retry and first['name'] in pool and len(pool)>1:
        best=max(pool,key=lambda key:votes[key])
        if latest.get(best)=="checked" and votes[best]>0 and votes[best]>votes[first['name']] and sum(votes[k]==votes[best] for k in pool)==1:
            options.insert(0,options.pop(options.index(pool[best])))
    changed=options[0] is not first
    if changed:
        transfer=''
    risk=next((d for name,d in failed if name==options[0]['name']),None)
    stage['memory11']=dict(related=related,changed=changed,original=first['name'],
                           transfer=transfer,risk=risk['cause'] if risk else '')
    if changed:
        stage['memory11']['reason']='Prior checked results broke a tie between unchanged local inputs.'


def advise(stage, records):
    memory=stage['memory11']
    advice=stage['advice']
    options=stage['options']
    notes=[memory.get('reason',''),memory['transfer']]
    if memory['risk']:
        notes.append('Previously observed risk · '+memory['risk'])
    if any(notes) and advice['confidence']=='standard':
        advice['confidence']='confirm'
    advice['message']=' '.join([advice['message']]+[n for n in notes if n])
    alternatives=[DEFAULTS[stage['domain']]]
    if len(options)>1:
        alternatives.append('Review another listed resource before execution')
    ranked=[r for r in strategies(records) if r['domain']==stage['domain']
            and memory['risk'] and r['cause']==memory['risk']]
    if ranked:
        top=ranked[0]
        alternatives.insert(0,f"{top['method']} · {top['wins']}/{top['total']} prior successful retries")
    advice['alternatives']=alternatives
