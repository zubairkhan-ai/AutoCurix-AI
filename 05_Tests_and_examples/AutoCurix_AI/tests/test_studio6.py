from unittest.mock import patch
import json
import pytest
from test_studio4 import app, approve
from phoenix.studio import RequestError
from phoenix.adaptive import rank_references


def plan(app,goal,**kwargs):
    return app.api('planFlow',dict(goal=goal,**kwargs))


def retry(app,r):
    return app.api('retryFlow',dict(id=r['id']))


def test_rank_and_duplicates():
    refs=[dict(reference=str(i),location=t,quote='Short extract') for i,t in enumerate(
        ['Artificial intelligence','Artificial intelligence in education','Artificial intelligence act'])]
    r=rank_references(refs+[refs[1]],'https://example.org/?gsrsearch=artificial+intelligence+in+education')
    assert r['references'][0]['location']==refs[1]['location'] and r['excluded']==3
    assert 'Weak' in rank_references(refs,'https://example.org/?gsrsearch=climate')['relevance']


def test_reviewed_training_repair(app):
    r=approve(app,plan(app,'Analyze people.csv then train a classifier with target Label'))
    assert r['status']=='partial'
    p=retry(app,r)
    assert p['reused']==1 and p['stages'][2]['change']['after']=='label'
    with pytest.raises(RequestError):
        app.api('runFlow',dict(token=p['token'],approve=False))
    result=approve(app,p)
    assert result['status']=='checked' and result['retry_of']==r['id']
    assert 'Saved evidence' in str(app.api('network',dict(key='workflow:'+result['id'])))
    assert app.api('flows',{})['learning']['Data science']['recovered']==1
    with pytest.raises(RequestError):
        approve(app,p)


def test_changed_and_repeated(app):
    r=approve(app,plan(app,'Analyze people.csv\nCheck invoice bill.txt'))
    assert r['status']=='checked'
    with pytest.raises(RequestError):
        retry(app,r)
    f=app.cfg.workspace/'documents/bill.txt'
    f.write_text('Invoice: B01\nSubtotal: 10\nTax: 2\nTotal: 12')
    r=approve(app,plan(app,'Analyze people.csv\nCheck invoice bill.txt'))
    assert r['status']=='partial' and 'different amounts' in r['stages'][-1]['error']
    p=retry(app,r)
    # A conflicting invoice needs a fresh read, even if the file did not change.
    assert p['reused']==1
    (app.cfg.workspace/'datasets/people.csv').write_text('x,y\n1,2')
    r=approve(app,p)
    assert r['stages'][-1]['status']=='failed'
    assert r['stages'][0]['status']=='failed' and r['stages'][1]['status']=='blocked'
    assert retry(app,r)['reused']==0


def test_only_approved_second_draft(app):
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=[
            'def add(x,y): return x-y','def add(x,y): return x+y']) as model:
        r=approve(app,plan(app,'Debug add.py',examples='[[2,3,5]]',repair_once=True))
        assert r['status']=='checked' and model.call_count==2
    with patch('phoenix.discovery.OllamaClient.generate',return_value='invalid !!!') as model:
        r=approve(app,plan(app,'Debug add.py',examples='[[2,3,5]]'))
        assert r['status']=='failed' and model.call_count==1


def test_reviewed_provider_switch(app):
    with patch('phoenix.discovery.fetch',side_effect=TimeoutError()):
        r=approve(app,plan(app,'Research cloud computing'))
    with patch('phoenix.discovery.fetch') as get:
        p=retry(app,r)
        assert p['stages'][0]['options'][0]['name']=='Crossref'
        get.assert_not_called()


def test_repeat_recovery(app):
    with patch('phoenix.discovery.OllamaClient.generate',return_value='invalid !!!'):
        r=approve(app,plan(app,'Research returns in policy.md\nDebug add.py',examples='[[1,2,3]]'))
    assert r['status']=='partial'
    with patch('phoenix.discovery.OllamaClient.generate',return_value='invalid !!!'):
        for _ in range(2):
            p=retry(app,r)
            assert p['reused']==1
            r=approve(app,p)
            assert r['stages'][0]['reused_from']
