from unittest.mock import patch

import pytest
from checks.verify_studio12 import CASES, benchmark
from phoenix import recovery12 as heal
from phoenix.studio import RequestError
from test_studio4 import app
from test_studio7 import build, run


def propose(app,case,enhanced=True,encoding='utf-8'):
    folder,name,goal,body,examples=case
    path=app.cfg.workspace/folder/name
    path.write_bytes(body.encode(encoding))
    return build(app,goal,examples=examples,enhanced=enhanced)


def test_paired_benchmark():
    scores=benchmark()
    assert len(scores)==4
    assert all(v['reviewed_checked']==2 and v['baseline_checked']==0 for v in scores.values())


@pytest.mark.parametrize('case',CASES)
def test_review_bound_to_input(app,case):
    p=propose(app,case)
    assert p['needs_review']
    with pytest.raises(RequestError):
        run(app,p,False)
    assert not app.flow.recent()
    path=app.cfg.workspace/case[0]/case[1]
    path.write_bytes(b'changed')
    r=run(app,p)
    assert r['status']=='failed' and 'Input changed' in r['stages'][0]['error']
    assert r['stages'][1]['status']=='blocked'
    with pytest.raises(RequestError):
        run(app,p)


@pytest.mark.parametrize('bad',[
 'Invoice: B\nSubtotal: 1,000\nTax: 2\nTotal: 1,001',
 'Invoice: B\nSubtotal: 1,00\nTax: 2\nTotal: 102',
 'Invoice: B\nSubtotal: 1,000\nTax: 2\nTotal: 1002\nTotal: 1002',
 'Invoice: B\nSubtotal: 1,000\nTax: 2\nTotal: 1002\nTotal: 1,00',
])
def test_no_invented_totals(app,bad):
    p=propose(app,('documents','invoice.txt','Verify invoice invoice.txt',bad,''))
    with pytest.raises(RequestError):
        run(app,p)


def test_duplicate_conflict(app):
    run(app,build(app,'Verify invoice bill.txt'))
    p=propose(app,CASES[3][:3]+(CASES[3][3].replace('T10','B01'),''))
    with pytest.raises(RequestError,match='different amounts'):
        run(app,p)


def test_no_ambiguous_delimiter(app):
    p=propose(app,('datasets','rates.csv','Analyze rates.csv','a;b|c\n1;2|3',''))
    assert 'Ambiguous' in p['stages'][0]['advice']['message']
    with pytest.raises(RequestError):
        run(app,p)


def test_training_keeps_original_contract(app):
    p=propose(app,('datasets','rates.csv','Analyze rates.csv then train a classifier with target b','a;b\n1;2',''))
    with pytest.raises(RequestError):
        run(app,p)


@pytest.mark.parametrize('tests',[
 [[2,3,5],[2,3,5]], [[2,3,5],[2,3,6]], [[2,3,5]],
])
def test_no_ambiguous_patch(tests):
    assert heal.code_patch('def f(a,b):return a-b',tests) is None


def test_ambiguous_operator_requires_clarification(app):
    p=build(app,'Debug add.py',enhanced=True,examples='[[2,2,4],[0,0,0]]')
    with pytest.raises(RequestError,match='distinguishing example'):
        run(app,p)


def test_old_failure_to_new_method(app):
    with patch('phoenix.discovery.OllamaClient.generate',return_value='def f(a,b): return a-b'):
        bad=run(app,propose(app,CASES[1],False))
    assert bad['status']=='failed'
    revised=app.api('retryFlow',dict(id=bad['id'],enhanced=True))
    assert revised['stages'][0]['strategy']==heal.CODE
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError):
        fixed=run(app,revised)
    assert fixed['status']=='checked'
    assert fixed['retry_of']==bad['id']
    assert app.api('learning11',{})['ranked'][0]['method']==heal.CODE


def test_no_blind_retry(app):
    (app.cfg.workspace/'documents/terms.md').write_text('Unrelated text')
    r=run(app,build(app,'Research refunds in terms.md',enhanced=True))
    assert r['status']=='failed'
    p=app.api('retryFlow',dict(id=r['id']))
    with pytest.raises(RequestError,match='already failed'):
        run(app,p)
    (app.cfg.workspace/'documents/terms.md').write_text('Refund in 30 days')
    assert run(app,app.api('retryFlow',dict(id=r['id'])))['status']=='checked'


def test_four_domain_chain(app):
    for case in CASES[:4]:
        propose(app,case)
    goal='\n'.join(x[2] for x in CASES[:4])+'\nDraft a summary email\nDraft a summary email'
    p=build(app,goal,enhanced=True,examples=CASES[1][-1])
    r=run(app,p)
    assert r['status']=='checked' and len(r['stages'])==9
    assert r['stages'][-1]['after']==[2,4,6,8]
    assert r['stages'][-1]['output']['sent'] is False
    assert r['report_text'].count('Reviewed recovery')==4
    stats=app.api('learning11',{})['recovery12']
    assert len(stats)==4 and all(x['verified']==1 for x in stats)


def test_transfer_requires_fresh_evidence(app):
    cases=[('datasets','utf.csv','Analyze utf.csv','x,y\n2,3',''),
           ('documents','utf.md','Research refunds in utf.md','Refunds require receipt',''),
           ('sources','utf.py','Debug utf.py','def f(a,b): return a+b',CASES[1][-1]),
           ('documents','utf.txt','Check invoice utf.txt','Invoice: Q1\nSubtotal: 4\nTax: 1\nTotal: 5','')]
    for i,case in enumerate(cases):
        p=propose(app,case,encoding='utf-16')
        meta=p['stages'][0]['recovery12']
        assert len(meta['transfer'])==i and meta['method']==heal.ENCODING
        assert p['needs_review'] and run(app,p)['status']=='checked'
    assert 'recovery12' not in propose(app,cases[0])['stages'][0]
    assert sum(x['transfers'] for x in app.api('learning11',{})['recovery12'])==3


def test_learning_changes_rank(app):
    r=run(app,propose(app,CASES[4]))
    ranked=heal.rank(r['stages'][0],[r],list(heal.DELIMITERS))
    assert ranked[0]['method']=='Read tab-separated CSV' and ranked[0]['score']>.5


def test_revalidation_catches_incorrect_output(app):
    p=propose(app,CASES[0])
    with patch('phoenix.discovery.Agent.process',return_value=dict(rows=500,columns=[])):
        r=run(app,p)
    assert r['status']=='failed' and 'CSV audit' in r['stages'][0]['error']


def test_chat_and_classic(app):
    propose(app,CASES[0])
    p=app.api('assist',dict(text='Analyze orders.csv',enhanced=True))['plan']
    assert run(app,p)['status']=='checked'
    classic=build(app,'Analyze orders.csv',mode='legacy',enhanced=True)
    assert 'recovery12' not in classic['stages'][0]


def test_upstream_causes_and_independent_branch(app):
    (app.cfg.workspace/'documents/blank.md').write_text('No relevant text')
    (app.cfg.workspace/'datasets/broken.csv').write_text('a,b\n1,2,3')
    p=build(app,'Analyze broken.csv\nResearch refunds in blank.md\nCheck invoice bill.txt\nDraft a summary email',enhanced=True)
    r=run(app,p)
    assert r['status']=='partial' and r['stages'][5]['status']=='checked'
    assert {x['cause'] for x in r['stages'][-1]['blocked_by']}=={'CSV structure','Missing evidence'}
    assert 'output' not in r['stages'][-1]
