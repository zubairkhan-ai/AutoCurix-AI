from unittest.mock import patch
import json
import pytest
from test_studio4 import app
from test_studio7 import run
from test_studio8 import ask
from phoenix.workflows import decompose
from phoenix.discovery import inspect_code
from phoenix.studio10 import consolidate
from phoenix.verify10 import repair
from phoenix.experience7 import concepts

GOAL = """Analyze people.csv
Debug add.py to add two numbers
Research returns in policy.md
Verify invoice bill.txt and draft an email
Then prepare a summary email from all checked results"""


def test_four_domain_handoff_and_evidence(app):
    p=ask(app,GOAL)['plan']
    assert len(p['stages'])==9
    assert p['stages'][-1]['after']==[2,4,6,8]
    r=run(app,p)
    assert r['status']=='checked'
    assert len([s for s in r['stages'] if s['tool']=='brief'])==1
    out=r['stages'][-1]['output']
    assert not out['sent']
    for word in ['B01','15 days','5 examples passed','missing cells','policy.md']:
        assert word in out['body']
    assert 'sha256' not in out['body'] and 'X-Unsent' not in out['body']
    assert 'Workflow report' in r['report_text']
    assert all(s['elapsed_ms']>=0 for s in r['stages'])
    metrics=app.api('evaluation7',{})
    assert len(metrics)==4 and sum(t['timed'] for t in metrics.values())==9


@pytest.mark.parametrize('task',['Analyze a.csv','Debug c.py','Research refunds in a.md','Check invoice b.txt'])
def test_duplicate_goals(task):
    rows=decompose(task+'\n'+task+'\nDraft a summary email\nPrepare a summary email from all checked results',None,False)
    assert len(rows)==2 and rows[1]['after']==[1]


def test_distinct_and_scoped():
    tasks=decompose('Check invoice bill.txt\nDraft an email for Alice\nDraft an email for Bob',None,False)
    assert len(tasks)==3
    tasks=decompose('Analyze a.csv\nDraft a summary email\nAnalyze b.csv\nDraft a summary email',None,False)
    assert len(tasks)==4 and tasks[-1]['after']==[1,3]


def test_model_partition():
    steps=[dict(text='Analyze a.csv',tool='analysis',after=[])]*2
    steps.append(dict(text='Draft a summary email',tool='brief',after=[1,2]))
    with patch('phoenix.workflows.OllamaClient.generate',return_value=json.dumps(dict(steps=steps))):
        rows=decompose(' '.join(s['text'] for s in steps),None,True)
    assert len(rows)==2 and rows[-1]['after']==[1]


def test_multi_statement(app):
    path=app.cfg.workspace/'sources/add.py'
    original='def add(x,y):\n    result=x-y\n    return result\n'
    path.write_text(original)
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError):
        result=run(app,ask(app,'Debug add.py to add two numbers')['plan'])
    assert result['status']=='checked'
    assert result['stages'][0]['output']['repair_method']=='Local multi-statement repair'
    assert path.read_text()==original


def test_branch():
    code='def absolute(x):\n if x > 0:\n  return -x\n return x'
    cases=[[-4,4],[1,1],[0,0]]
    assert repair(code,cases,inspect_code) is None  # < and <= both fit, ambiguity must stop
    assert inspect_code(code.replace('>','<'),cases)['examples_passed']==3


@pytest.mark.parametrize('body',['import os\n return x','return open(x)','while x: pass','return x.real'])
def test_reject_unsupported(body):
    with pytest.raises(ValueError):
        inspect_code('def f(x):\n '+body,[[1,1]])


@pytest.mark.parametrize('a,b',[('billing','invoice'),('debugging','repair'),('profiling','analysis'),('literature','research')])
def test_concepts(a,b):
    assert concepts(a)==concepts(b) and concepts(a)


def test_review_feedback(app):
    with patch('phoenix.discovery.OllamaClient.generate',return_value='invalid !'):
        r=run(app,ask(app,'Debug add.py',examples='[[3,4,7]]')['plan'])
    assert r['status']=='failed' and r['proposal']
    p=app.api('retryFlow',dict(id=r['id']))
    assert p['needs_review'] and p['stages'][0]['options'][0]['repair_once']
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=['invalid !','def add(x,y): return x+y']):
        recovered=run(app,p)
    assert recovered['status']=='checked'
    assert app.api('evaluation7',{})['Software engineering']['recovered']==1


def test_dependency_in_chat(app):
    p=ask(app,'Analyze people.csv\nThen debug add.py to add two numbers')['plan']
    assert p['stages'][2]['after']==[2]


def test_no_inferred_send(app):
    with pytest.raises(Exception,match='outgoing'):
        ask(app,'Check invoice bill.txt and send an email')
