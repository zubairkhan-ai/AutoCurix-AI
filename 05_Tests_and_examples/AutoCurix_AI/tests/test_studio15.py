"""Studio 15 public entry points, counterfactual checks and research safeguards."""
from dataclasses import replace
import json
from unittest.mock import patch

import pytest

from checks.cases15 import suite, oracle
from checks.benchmark15 import ARMS, execute, metrics, interval
from checks.verify_studio131 import offline, upload, standalone, proposal, run
from phoenix import generalize15 as g, adapters13 as adapters, skills13
from phoenix.evidence15 import Evidence, FULL

JOBS=list(suite(17892,1))


@pytest.mark.parametrize('task',JOBS,ids=lambda t:f'{t.tool}-{t.variant}')
def test_agent_and_workflow(task):
    case=task.case
    for mode in ('agent','workflow'):
        with offline() as app:
            upload(app,case)
            if mode=='agent':
                s=standalone(app,case)
            else:
                p=proposal(app,case)
                if p['stages'][0]['advice']['confidence']=='clarify':
                    assert case.truth is None
                    continue
                result=run(app,p)
                s=result['stages'][0]
                if case.truth is not None:
                    assert result['status']=='checked'
            assert next(app.cfg.workspace.rglob(case.name)).read_bytes()==case.raw
            if case.truth is None:
                assert s['status']!='checked'
                continue
            assert s['status']=='checked' and oracle(task,s['output'])
            r=s['recovery12']
            paired=r['intervention15']
            assert paired['control']=='same view'
            assert [t['omitted'] for t in paired['trials']]==r['path']
            assert r['probes']==len(r['trace'])<=24
            assert len(r['path'])<=8


def test_mixed_workflow():
    tasks=[t for t in JOBS if t.variant==7]
    with offline() as app:
        for task in tasks:
            upload(app,task.case)
        goal='\n'.join(t.case.goal for t in tasks)+'\nThen prepare a summary email from all checked results'
        p=app.api('planFlow',dict(goal=goal,examples=tasks[1].case.examples,
                                 intelligence='concepts',skills13=True,enhanced=True))
        assert p['needs_review'] and len(p['stages'])==9
        r=run(app,p)
        assert r['status']=='checked' and r['stages'][-1]['output']['sent'] is False
        for t,s in zip(tasks,r['stages'][::2]):
            assert oracle(t,s['output'])


def test_rank_and_holdout_conditions():
    pts=[[x,y,x*y+2*x-4*y+10] for x in range(3) for y in range(3)]
    text='def add(x,y): return x+y'
    assert g.interaction(text,pts)
    assert not g.interaction(text,pts[:7])
    assert not g.interaction(text,[[x,x,x*x] for x in range(10)])
    assert not g.interaction(text,pts+[[1,1,4]])
    assert not g.interaction(text.replace('x+y','abs(x)+y'),pts)
    assert not g.interaction('@deco\n'+text,pts)


@pytest.mark.parametrize('value',[
    '{"Invoice":"x","Tax":"1","Subtotal":10,"Total":11,"Total":11}',
    '{"Invoice":"x","Tax":true,"Subtotal":10,"Total":11}',
    '{"Invoice":"x","Tax":1,"Subtotal":10,"Total":11,"Grand total":11}',
    '{"Invoice":"x","Tax":1,"Subtotal":10,"Total":"11\\nTotal: 11"}',
    '{"Invoice":"x","Tax":1,"Subtotal":10,"Total":11,"Currency":"PKR"}'])
def test_strict_json(value):
    with pytest.raises(adapters.Review):
        g.invoice_object(value)


def test_preservation_and_ambiguity():
    body=g.grid('| Key | N |\n|:---|---:|\n|a\\|b|1|')
    assert b'a|b,1' in body
    with pytest.raises(adapters.Review):
        g.gutter('L1: def f(x):\nL3:     return x')
    job=dict(goal='Research resume deadline in memo.md',name='memo.md')
    assert not g.spelling_refs(job,'Ré_su_mé\ndeadline'.encode())
    assert g.spelling_refs(job,'Ré_su_mé deadline'.encode())[0]['quote']=='Ré_su_mé deadline'


@pytest.mark.parametrize('name',ARMS)
def test_method_ceiling_and_oracle_isolation(name):
    task=JOBS[29]
    with offline() as app:
        a=execute(app.agent,task,ARMS[name],[],1)
        b=execute(app.agent,replace(task,case=replace(task.case,truth=None)),ARMS[name],[],1)
        assert a['probes']==b['probes']==1
        assert a['methods']==b['methods'] and not a['recovered'] and not b['wrong']


def test_graph_distinct_and_negative():
    task=JOBS[28]
    with offline() as app:
        upload(app,task.case)
        job=standalone(app,task.case)
        record=dict(stages=[job,job['audit13']])
        a=Evidence([record,record],FULL)
        assert sum(sum(c.values()) for c in a.edges.values())==len(job['path13'])
        assert a.support
        assert not Evidence([record],ARMS['no_graph']).edges
        job['audit13']['status']='failed'
        assert not Evidence([record],FULL).edges


def test_source_changed():
    with offline() as app:
        c=JOBS[28].case
        upload(app,c)
        o=app.api('discover',dict(goal=c.goal))['options'][0]
        next(app.cfg.workspace.rglob(c.name)).write_bytes(b'new,value\nx,4')
        r=app.api('execute',dict(token=o['token'],confirm_recovery=True))
        assert r['status']=='failed' and 'Input changed' in r['error']


def test_known_metrics():
    with offline() as app:
        rows=[execute(app.agent,t,FULL,[],24) for t in JOBS]
    m=metrics(rows)
    assert m['wrong']==0 and m['safe_escalation']==1 and m['recovered']==32
    assert m['task_success']==1 and m['controls']==8
    assert interval([.25]*5)==[.25,.25,.25]
