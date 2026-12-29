from unittest.mock import patch

import pytest

from phoenix import learning11
from phoenix.assistant8 import summary
from phoenix.discovery import inspect_code
from phoenix.evidence11 import synthesis
from phoenix.studio import RequestError
from phoenix.verify10 import repair
from test_studio4 import app
from test_studio7 import build,run
from checks.verify_studio11 import benchmark


def test_tie_break_benchmark():
    stats=benchmark(8061)
    assert set(stats)==set(learning11.DOMAINS)
    assert all(x['cold']==2 and x['warm']==4 for x in stats.values())


def test_risk_transfer_and_review(app):
    root=app.cfg.workspace/'documents'
    (root/'terms.txt').write_text('Invoice: A7\nSubtotal: 10\nTax: 3\nTotal: 13')
    failed=run(app,build(app,'Research oranges in terms.txt'))
    assert failed['status']=='failed'
    p=build(app,'Check invoice terms.txt')
    assert 'Research' in p['stages'][0]['memory11']['transfer']
    assert p['needs_review']
    with pytest.raises(RequestError):
        run(app,p,confirm=False)
    assert run(app,p)['status']=='checked'
    data=app.api('learning11',{})
    assert data['domains']['Business automation']['transfers']==1
    assert data['failures'][0]['cause']=='Missing evidence'


def test_risk_and_linked_retry(app):
    (app.cfg.workspace/'documents/t.txt').write_text('Nothing to see')
    goal='Research refunds in t.txt'
    bad=run(app,build(app,goal))
    assert bad['status']=='failed'
    proposed=build(app,goal)
    assert proposed['stages'][0]['memory11']['risk']=='Missing evidence'
    (app.cfg.workspace/'documents/t.txt').write_text('Refunds accepted.')
    fixed=run(app,app.api('retryFlow',dict(id=bad['id'])))
    assert fixed['status']=='checked'
    ranked=app.api('learning11',{})['ranked']
    assert ranked[0]['method']=='Refresh input' and ranked[0]['wins']==1
    assert 'token' not in str(ranked)


def test_duplicate_warning(app):
    run(app,build(app,'Check invoice bill.txt'))
    record=run(app,build(app,'Check invoice bill.txt\nDraft a summary email'))
    assert record['stages'][1]['output']['review']['duplicate_risk']
    for text in [summary(record),record['report_text']]:
        assert text.count('Invoice ID seen before')==1
    assert not record['stages'][-1]['output']['sent']


def test_ambiguous_file_changed_and_named(app):
    folder=app.cfg.workspace/'datasets'
    (folder/'a.csv').write_text('a,b\n2,1')
    (folder/'z.csv').write_text('a,b\n3,4')
    run(app,build(app,'Analyze retail dataset z.csv'))
    assert build(app,'Profile retail dataset')['stages'][0]['options'][0]['name']=='z.csv'
    assert build(app,'Profile retail dataset a.csv')['stages'][0]['options'][0]['name']=='a.csv'
    (folder/'z.csv').write_text('a,b\n99,4')
    assert not build(app,'Profile retail dataset')['stages'][0]['memory11']['changed']


def test_range_repair():
    code='def total(n):\n s=0\n for i in range(n):\n  s-=i\n return s'
    out=repair(code,[[2,1],[5,10],[10,45]],inspect_code)
    assert out and out['examples_passed']==3 and out['executed'] is False


@pytest.mark.parametrize('body',['for i in range(300):\n  x+=i','for i in open(x):\n  x+=i',
    'for i in range(x):\n  x+=print(i)','for i in range(128):\n  for j in range(128):\n   x+=j'])
def test_limits(body):
    with pytest.raises(ValueError):
        inspect_code('def f(x):\n '+body+'\n return x',[[3,3]])


def test_extracts():
    refs=[dict(reference='a',location='p1',quote='Returns within 30 days.'),
          dict(reference='b',location='p2',quote='Returns within 10 days.')]
    out=synthesis(refs+refs,'Research refunds')
    assert out['unique_sources']==2 and out['matches']==2
    assert out['report'].count('within')==2 and 'Different durations' in out['report']


@pytest.mark.parametrize('domain,msg,expected',[
 ('Business automation','Invoice total mismatch','Invoice discrepancy'),
 ('Research','The source timed out','Provider unavailable'),
 ('Software engineering','Example failed','Example mismatch'),
 ('Data science','Inconsistent CSV width','CSV structure')])
def test_diagnoses(domain,msg,expected):
    assert learning11.diagnosis(dict(domain=domain,error=msg))['cause']==expected


def test_no_false_learning(app):
    assert app.api('learning11',{})['ranked']==[]
    assert not app.flow.recent()
    build(app,'Analyze people.csv')
    assert app.api('learning11',{})['workflows']==0


def test_missing_target_never_guessed(app):
    p=build(app,'Analyze people.csv then train a classifier with target notacolumn')
    with pytest.raises(RequestError):
        run(app,p)


@pytest.mark.parametrize('seed',[311,702,908])
def test_fresh_combined_workload(app,seed):
    """Generated data with new names, no prior runs and no model."""
    from random import Random
    rand=Random(seed)
    tag='case'+str(rand.randrange(10000))
    n=rand.randint(6,18)
    days=rand.randint(20,75)
    cost=rand.randint(100,890)
    root=app.cfg.workspace
    (root/'datasets'/f'{tag}.csv').write_text('size,price\n'+''.join(f'{i},{cost+i}\n' for i in range(n)))
    (root/'documents'/f'{tag}.md').write_text(f'Warranty period is {days} days.')
    (root/'sources'/f'{tag}.py').write_text('def total(n):\n s=0\n for i in range(n):\n  s-=i\n return s')
    (root/'documents'/f'{tag}.txt').write_text(f'Invoice: {tag}\nSubtotal: {cost}\nTax: 7\nTotal: {cost+7}')
    p=build(app,f'Profile {tag}.csv\nDebug {tag}.py\nResearch warranty in {tag}.md\nCheck invoice {tag}.txt\nDraft a summary email',
            examples='[[2,1],[5,10],[10,45]]')
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError):
        record=run(app,p)
    assert record['status']=='checked'
    body=record['stages'][-1]['output']['body']
    for expected in [f'{n} rows','3 examples passed',f'{days} days',f'= {cost+7}.']:
        assert expected in body
    assert app.api('learning11',{})['domains']['Software engineering']['repairs']==1
