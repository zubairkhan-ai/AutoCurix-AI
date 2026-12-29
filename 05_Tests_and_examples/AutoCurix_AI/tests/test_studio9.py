from unittest.mock import patch
import pytest
from phoenix.studio import RequestError
from phoenix.guide9 import cases
from test_studio4 import app
from test_studio7 import run
from test_studio8 import ask


@pytest.mark.parametrize('goal,tool',[
 ('Meri dataset ko analyze karo','analysis'),
 ('people.csv ko analyze karo aur classifier train karo target label','analysis'),
 ('Mere Python code mein error find karke fix karo','debug'),
 ('Fix the bug in my calculator.','debug'),
 ('Is PDF mein refund ki policy kya hai?','research'),
 ('Is invoice ko check karo aur client ke liye email banao','invoice'),
 ('Research invoice policy in policy.md','research'),
 ('Summarize policy.md','research'),
 ('Generate Python function to multiply two numbers','generate')])
def test_guidance(app,goal,tool):
    selected='policy.md' if 'PDF' in goal else 'bill.txt'
    result=ask(app,goal,selected=selected,watch='one')
    assert result['plan']['stages'][0]['tool']==tool
    assert app.api('activity',dict(watch='one'))['events'][-1]=='Plan ready for approval'
    assert not app.api('activity',dict(watch='other'))['events']
    assert not app.flow.recent()


def test_interpret_and_repair(app):
    p=ask(app,'Fix the bug in my calculator.')['plan']
    first=p['stages'][0]
    assert first['generated_cases'] and len(first['examples'])==5
    assert first['examples'][0]==[2,3,5] and p['needs_review']
    with pytest.raises(RequestError):
        run(app,p,False)
    with patch('phoenix.discovery.OllamaClient.generate',return_value='def add(a,b): return a+b'):
        result=run(app,p)
    assert result['stages'][1]['output']['examples_passed']==5
    assert 'x-y' in (app.cfg.workspace/'sources/add.py').read_text()


def test_manual_precedence(app):
    p=ask(app,'Debug add.py',examples='[[7,4,11]]')['plan']
    assert p['stages'][0]['examples']==[[7,4,11]]
    assert cases('Debug calc.py',b'def arbitrary(x,y):return x*y')==[]
    assert cases('Generate Python to divide two numbers')[0][-1]==2/3
    with pytest.raises(RequestError,match='Tools'):
        ask(app,'[[2,3,5]]')


def test_named_only(app):
    for action,data in [('assist',dict(text='Research policy in missing.pdf')),
                        ('discover',dict(goal='Research policy in missing.pdf'))]:
        with pytest.raises(RequestError,match='missing.pdf'):
            app.api(action,data)
    p=app.api('discover',dict(goal='Research billing policy in policy.md',query='billing'))
    assert [o['name'] for o in p['options']]==['policy.md']
    assert app.api('columns',dict(name='people.csv'))['columns']==['x','y','label']
    with pytest.raises(RequestError):
        app.api('columns',dict(name='../people.csv'))


def test_summary_and_context(app):
    r=ask(app,'Summarize policy.md')
    assert run(app,r['plan'])['status']=='checked'
    assert ask(app,'Explain the results in simple words.',r['thread'])['route']=='recap'
    assert 'Returns within' in app.api('chats',dict(thread=r['thread']))['messages'][-1]['reply']
    assert 'policy.md' in ask(app,'Use the same file again.',r['thread'])['plan']['goal']
    with pytest.raises(RequestError):
        ask(app,'Use the same file again.')


def test_recovery(app):
    r=ask(app,'Research returns in policy.md')
    (app.cfg.workspace/'documents/policy.md').write_text('Returns are reviewed in 6 days.')
    assert run(app,r['plan'])['status']=='failed'
    assert ask(app,'Why did it fail?',r['thread'])['route']=='recap'
    p=ask(app,'Fix this problem.',r['thread'])['plan']
    assert p['retry_of'] and len(app.flow.recent())==1
    assert run(app,p)['status']=='checked'


def test_ambiguous(app):
    with pytest.raises(RequestError):
        ask(app,'Is invoice ko check karo')
    with pytest.raises(RequestError):
        ask(app,'Meri dataset ko analyze karo aur best model train karo')


def test_profile_report(app):
    p=ask(app,'Analyze people.csv for a profile report')['plan']
    report=run(app,p)['stages'][1]['output']['report']
    assert '60 rows' in report and 'label' in report


def test_linked_invoice(app):
    p=ask(app,'Check invoice bill.txt then draft a summary email')['plan']
    assert [s['tool'] for s in p['stages']]==['invoice','audit','brief']
    assert run(app,p)['stages'][-1]['output']['sent'] is False
