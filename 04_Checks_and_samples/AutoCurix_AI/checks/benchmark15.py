"""Paired offline FailureBench. Every arm receives identical inputs and the same tool limits."""
import argparse
import csv
from dataclasses import asdict, replace
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import random
import statistics
import sys
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.cases15 import TOOLS, suite, oracle
from checks.verify_studio131 import offline, upload, standalone
from phoenix import skills13, agent_review, discovery, recovery12, team7
from phoenix.evidence15 import FULL
from phoenix.workflows import DOMAINS

RETRY = replace(FULL,vector=False,graph=False,adaptive=False,prevention=False)
ARMS = {'A_single':replace(RETRY,retry=False),'B_retry':RETRY,
        'C_vector':replace(RETRY,vector=True),'D_full':FULL,
        'no_graph':replace(FULL,graph=False),'no_diagnosis':replace(FULL,diagnosis=False),
        'no_memory':replace(FULL,graph=False,vector=False,adaptive=False),
        'no_adaptive':replace(FULL,adaptive=False),'no_prevention':replace(FULL,prevention=False)}
SEEDS = [19141,34147,52709,73607,94111]
DEV = 489070


def learn():
    """Use only public, successful job and audit records. Freeze them before testing."""
    with offline() as app:
        for task in suite(DEV,3,True):
            upload(app,task.case)
            result=standalone(app,task.case)
            if result['status']!='checked' or not oracle(task,result['output']):
                raise RuntimeError((task.tool,task.variant,result.get('error')))
        return agent_review.history(app.store,[])


def execute(agent,task,policy,history,budget):
    c=task.case
    job=dict(name=c.name,tool=task.tool,examples=json.loads(c.examples or '[]'),goal=c.goal,url='')
    domain=DOMAINS[task.tool]
    stage=dict(domain=domain,tool=task.tool,options=[job],goal=c.goal,examples=job['examples'])
    monitor={}
    started=perf_counter_ns()
    cpu=process_time_ns()
    out=None
    reason=''
    try:
        view=skills13.prepare(stage,c.raw,history,False,policy=policy,budget=budget,monitor=monitor)
        if stage.get('clarify12'):
            raise ValueError(stage['clarify12'])
        if policy.retry:
            reviewer=team7.ROLES[domain]()
            reviewer.store=agent.store
            reviewer.review(stage,None,view,[])
        # Restrict this experiment to local input repair. Never call a model fallback.
        if job.get('path13'):
            view=skills13.replay(job,c.raw)
        elif job.get('method12'):
            view=recovery12.apply(job,c.raw)
        elif task.tool=='debug':
            discovery.inspect_code(view.decode('utf-8-sig'),job['examples'])
        result=agent.process_view(job,view,[])
        if job.get('method12'):
            recovery12.verify(job,view,result)
        if policy.retry:
            record=dict(job,domain=domain,events=[],agent=type(reviewer).__name__)
            agent_review.audit(record,result)
        out=result
    except skills13.EXPECTED as exc:
        reason=str(exc)[:140] or type(exc).__name__
    elapsed=(perf_counter_ns()-started)/1e6
    cpu_ms=(process_time_ns()-cpu)/1e6
    meta=stage.get('recovery12',{})
    trace=monitor.get('trace',[])
    if len(trace)>budget:
        raise RuntimeError('Probe ceiling exceeded')
    trials=meta.get('intervention15',{}).get('trials',[])
    attempted=[t['method'] for t in trace]
    misses=sum(t['state']=='not applicable' for t in trace)
    recoverable=int(c.truth is not None)
    correct=out is not None and oracle(task,out)
    diagnoses=monitor.get('diagnoses',[])
    return dict(tool=task.tool,variant=task.variant,uid=task.uid,positive=recoverable,
                recovered=int(correct),blocked=int(out is None),wrong=int(out is not None and not correct),
                budget_stop=int('budget reached' in reason),reason=reason,probes=len(trace),
                prevented=monitor.get('prevented',0),misses=misses,
                retries=sum(t['state']=='not applicable' for t in trace[:-1]),
                repeated=int(any(x['state']==y['state']=='not applicable' and x['cause']==y['cause']
                                 for x,y in zip(trace,trace[1:]))),
                diagnosis=int(tuple(diagnoses)==task.causes) if policy.diagnosis else '',
                expected=' / '.join(task.causes),observed=' / '.join(diagnoses),
                interventions=len(trials),required=sum(t['required_here'] for t in trials),
                methods=' / '.join(attempted),chosen=' / '.join(meta.get('path',[])),
                elapsed_ms=round(elapsed,5),cpu_ms=round(cpu_ms,5),tokens=0)


def metrics(rows):
    pos=[r for r in rows if r['positive']]
    neg=[r for r in rows if not r['positive']]
    def avg(items,key):
        return round(statistics.mean(r[key] for r in items),5) if items else None
    safe=sum(r['blocked'] for r in neg)
    hits=sum(r['recovered'] for r in pos)
    return dict(n=len(rows),recoverable=len(pos),controls=len(neg),recovered=hits,
                recovery=avg(pos,'recovered'),task_success=round((hits+safe)/len(rows),5),
                diagnosis=avg([r for r in pos if r['diagnosis']!=''],'diagnosis'),
                safe_escalation=avg(neg,'blocked'),wrong=sum(r['wrong'] for r in rows),
                positive_stops=sum(r['blocked'] for r in pos),budget_stops=sum(r['budget_stop'] for r in rows),
                probes=avg(rows,'probes'),retries=avg(rows,'retries'),repeat_rate=avg(rows,'repeated'),
                latency_ms=avg(rows,'elapsed_ms'),cpu_ms=avg(rows,'cpu_ms'),tokens=sum(r['tokens'] for r in rows),
                p95_ms=sorted(r['elapsed_ms'] for r in rows)[(95*len(rows)-1)//100],
                paired_steps=sum(r['interventions'] for r in pos),required=sum(r['required'] for r in pos))


def interval(values):
    """Cluster bootstrap on paired seed-level differences, never treat retries as independent."""
    rng=random.Random(389)
    draws=sorted(statistics.mean(rng.choices(values,k=len(values))) for _ in range(3000))
    return [round(x,5) for x in (statistics.mean(values),draws[74],draws[2924])]


def write_csv(path,rows):
    with path.open('w',encoding='utf-8',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def report(rows,dest):
    groups=[]
    comparisons=[]
    for budget in sorted({r['budget'] for r in rows}):
        paired={}
        for arm in ARMS:
            subset=[r for r in rows if r['arm']==arm and r['budget']==budget]
            for tool in ('all',*TOOLS):
                items=[r for r in subset if tool=='all' or r['tool']==tool]
                groups.append(dict(budget=budget,arm=arm,domain=tool,**metrics(items)))
            paired[arm]={}
            for seed in sorted({r['seed'] for r in subset}):
                sample=[r for r in subset if r['seed']==seed]
                paired[arm][seed]=metrics(sample)
        for arm in ARMS:
            if arm=='D_full':
                continue
            for key in ('recovery','probes','task_success','cpu_ms'):
                diffs=[paired['D_full'][seed][key]-v[key] for seed,v in paired[arm].items()]
                delta,low,high=interval(diffs)
                comparisons.append(dict(budget=budget,comparison='D_full minus '+arm,metric=key,
                                        mean=delta,low95=low,high95=high,by_seed=json.dumps(diffs)))
    write_csv(dest/'summary.csv',groups)
    write_csv(dest/'paired.csv',comparisons)
    for r in groups:
        if r['domain']=='all':
            print(r['budget'],r['arm'],r['recovered'],'/',r['recoverable'],'wrong',r['wrong'],
                  'safe',r['safe_escalation'],'probes',r['probes'],'diagnosis',r['diagnosis'])


def benchmark(dest,seeds=SEEDS,rounds=3):
    dest.mkdir(parents=True,exist_ok=False)
    tasks=[(seed,task) for seed in seeds for task in suite(seed,rounds)]
    training={task.uid for task in suite(DEV,3,True)}
    test={t.uid for _,t in tasks}
    if training & test or len(test)!=len(tasks):
        raise RuntimeError('Overlapping source content')
    rows=[]
    with patch.dict(os.environ,AUTOCURIX_NEURAL='1'),offline() as app:
        history=learn()
        frozen=json.dumps(history,sort_keys=True)
        if {r['stages'][0]['sha256'] for r in history}!=training:
            raise RuntimeError('Training records missing')
        print('Frozen audits',len(history),'held out',len(test),flush=True)
        rng=random.Random(681)
        for i,(seed,task) in enumerate(tasks):
            order=[(b,a) for b in (5,24) for a in ARMS]
            rng.shuffle(order)
            for budget,arm in order:
                result=execute(app.agent,task,ARMS[arm],history,budget)
                rows.append(dict(seed=seed,budget=budget,arm=arm,**result))
            if i%100==99:
                print('Completed inputs',i+1,flush=True)
        if json.dumps(history,sort_keys=True)!=frozen or app.store.jobs():
            raise RuntimeError('Holdout mutation')
    write_csv(dest/'trials.csv',rows)
    manifest=dict(seeds=seeds,rounds=rounds,training_seed=DEV,training_hashes=sorted(training),
                  test_size=len(test),arms={a:asdict(p) for a,p in ARMS.items()},
                  python=sys.version,platform=platform.system(),model='offline, no generation',
                  trials_sha256=sha256((dest/'trials.csv').read_bytes()).hexdigest())
    (dest/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    report(rows,dest)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path,help='New output directory')
    parser.add_argument('--quick',action='store_true')
    args=parser.parse_args()
    benchmark(args.directory,[17011] if args.quick else SEEDS,1 if args.quick else 3)
