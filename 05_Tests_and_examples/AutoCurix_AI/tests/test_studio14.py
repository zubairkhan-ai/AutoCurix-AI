"""Public API acceptance, negative experience, generalization and scope labels."""
import json
from copy import deepcopy
from unittest.mock import patch

import pytest

from checks.verify_studio14 import (Case, challenges, pair, controls, stopped, comparison,
                                    lesson, upload, standalone, proposal, run, check)
from phoenix import discovery as d, generalize14 as g, skills13, strategy14
from phoenix.studio import RequestError
from test_studio4 import app


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.delenv('AUTOCURIX_NEURAL',raising=False)
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError('Unexpected model')), \
         patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected network')):
        yield


def option(app,case):
    return app.api('discover',dict(goal=case.goal,examples=case.examples))['options'][0]


@pytest.mark.parametrize('case',list(challenges(99573,3)))
def test_new_inputs_both_routes(case):
    pair(case)


@pytest.mark.parametrize('case',list(controls(115,2)))
def test_hard_stops(case):
    stopped(case)


@pytest.mark.parametrize('group',['separator','python','research','invoice'])
def test_ranking_changes_order_without_changing_answer(group):
    result=comparison(group)
    assert result['changed'] and result['correct']==result['validation']==2


def test_combined_workflow_with_fresh_exports(app):
    cases=list(challenges(94,2))[4:]
    for c in cases:
        upload(app,c)
    goal='\n'.join(c.goal for c in cases)+'\nThen prepare a summary email from all checked results'
    p=app.api('planFlow',dict(goal=goal,intelligence='concepts',skills13=True,
                              enhanced=True,examples=cases[1].examples))
    assert len(p['stages'])==9 and p['needs_review']
    result=run(app,p)
    assert result['status']=='checked'
    for i,c in enumerate(cases):
        first,second=result['stages'][2*i:2*i+2]
        check(c,first['output'],second['output'])
        assert next(app.cfg.workspace.rglob(c.name)).read_bytes()==c.raw
    assert result['stages'][-1]['output']['sent'] is False
    assert cases[3].truth['currency'] in result['stages'][-1]['output']['body']


def test_syntax_only_cannot_claim_behavior(app):
    c=Case('sample.py','Debug sample.py',b'~~~\ndef measure(x,y): return (x-y)+17\n~~~',None)
    upload(app,c)
    result=standalone(app,c)
    assert result['output']['verification14']==dict(scope='syntax_only',distinct_inputs=0)
    assert 'behavior untested' in result['events'][-1]
    plan=proposal(app,c)
    r=run(app,plan)
    assert 'Behavior untested' in r['report_text']
    assert r['stages'][1]['output']['verification14']['scope']=='syntax_only'
    assert app.api('learning11',{})['neural13']['python']['unique']==0


def test_branch_counts_and_repeated_inputs():
    code='def f(x):\n    if x>1: return 2\n    return 1'
    assert d.inspect_code(code,[[2,2],[2,2]])['verification14']==dict(
        scope='examples',distinct_inputs=1,branches_checked=1,branches_total=2)
    assert d.inspect_code(code,[[2,2],[1,1]])['verification14']['branches_checked']==2


def test_negative_audit_is_local_deduplicated_and_not_a_training_success(app):
    for i in (0,0,1):
        c=lesson('invoice',i,True)
        if not (app.cfg.workspace/'documents'/c.name).exists():
            upload(app,c)
        with patch('phoenix.agent_review.verify_output',side_effect=ValueError('Injected bad audit')):
            assert standalone(app,c)['status']=='failed'
    info=app.api('learning11',{})
    assert info['feedback14']['audit']==2 and info['neural13']['invoice']['unique']==0
    assert not info['skills13']
    c=lesson('invoice',8,True)
    upload(app,c)
    r=standalone(app,c)
    assert r['status']=='checked'
    trace=r['recovery12']['trace']
    assert trace[0]['method']!=strategy14.MONEY[0]
    assert next(t for t in trace if t['state']=='candidate')['negative14']['demoted']
    other=lesson('invoice',9,False)
    upload(app,other)
    assert not any(t.get('negative14') for t in option(app,other)['recovery12']['trace'])


def test_failed_workflow_audit_penalizes_only_terminal_layout(app):
    c=lesson('separator',1,True)
    upload(app,c)
    p=proposal(app,c)
    with patch('phoenix.workflows.verify_output',side_effect=ValueError('Rejected audit')):
        r=run(app,p)
    assert r['stages'][1]['status']=='failed'
    dashboard=app.api('learning11',{})
    assert dashboard['feedback14']['audit']==1
    assert dashboard['neural13']['separator']['unique']==0


def test_checked_misses_demote_by_layout_without_model(app,monkeypatch):
    monkeypatch.setenv('AUTOCURIX_NEURAL','0')
    for i in range(10):
        c=lesson('invoice',i,i>=6)
        upload(app,c)
        assert standalone(app,c)['status']=='checked'
    c=lesson('invoice',18,True)
    upload(app,c)
    trace=option(app,c)['recovery12']['trace']
    assert trace[0]['method']==strategy14.MONEY[0] and 'neural' not in trace[0]
    assert app.api('learning11',{})['feedback14']['miss']>=4


@pytest.mark.parametrize('case',list(challenges(777,1)))
def test_confirmation_and_digest(case,app):
    upload(app,case)
    o=option(app,case)
    with pytest.raises(RequestError):
        app.api('execute',dict(token=o['token']))
    o['path13'].clear()
    next(app.cfg.workspace.rglob(case.name)).write_bytes(b'changed')
    r=app.api('execute',dict(token=o['token'],confirm_recovery=True))
    assert r['status']=='failed' and 'Input changed' in r['error']
    assert not app.api('learning11',{})['feedback14']


def test_no_weak_coefficient_fit():
    text='def f(x,y): return x-y'
    points=[[i,i,3*i+12] for i in range(9)]
    assert not g.affine(text,points)
    points=[[i,i*i,3*i+i*i+12] for i in range(8)]
    assert g.affine(text,points)
    assert not g.affine(text,points[:5])
    assert not g.affine(text,points+[[0,0,13]])
    assert not g.affine(text.replace('x-y','abs(x)-y'),points)
    assert not g.affine('@other\n'+text,points)


@pytest.mark.parametrize('body',[b'--- BEGIN x ---\na,b\n1,2\n--- END y ---',
    b'--- BEGIN x ---\n--- BEGIN x ---\na,b\n1,2\n--- END x ---\n--- END x ---',
    b'x=>y@#z\n1=>2@#3',b'x=>y\n1=>2=>3',b'x=>x\n1=>2'])
def test_ambiguous_tables_and_frames(app,body):
    c=Case('broken.csv','Analyze broken.csv',body,None)
    upload(app,c)
    assert option(app,c).get('blocked13')


def test_wrong_profile_is_not_learned(app):
    c=lesson('separator',7,True)
    upload(app,c)
    correct=d.profile(b'a,b\n7,2')
    correct['columns'][1]['numeric_mean']=19
    with patch.object(d.Agent,'process',return_value=correct):
        r=standalone(app,c)
    assert r['status']=='failed' and 'CSV audit' in r['error']
    assert not app.api('learning11',{})['neural13']['separator']['unique']


def test_duplicate_currency_guard(app):
    first=Case('curr1.txt','Verify invoice curr1.txt',b'Invoice: ZX900\nSubtotal: USD 3\nTax: USD 1\nTotal: USD 4',None)
    upload(app,first)
    assert standalone(app,first)['status']=='checked'
    second=Case('curr2.txt','Verify invoice curr2.txt',first.raw.replace(b'USD',b'PKR'),None)
    upload(app,second)
    assert 'currency' in option(app,second)['blocked13']


def test_shared_boundary_skill_but_no_specialist_transfer(app):
    cases=list(challenges(921,1))
    upload(app,cases[0])
    standalone(app,cases[0])
    upload(app,cases[2])
    r=option(app,cases[2])['recovery12']
    assert r['shared'][g.FRAME]==['Data science']
    assert not skills13.portable(g.AFFINE) and not skills13.portable(g.JOIN)
