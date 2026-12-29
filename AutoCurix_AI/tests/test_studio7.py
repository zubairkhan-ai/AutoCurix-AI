import json
from unittest.mock import patch

import pytest

from phoenix.studio import Studio, RequestError
from test_studio4 import app


def build(a,goal,mode='concepts',**extra):
    return a.api('planFlow',dict(goal=goal,intelligence=mode,**extra))


def run(a,p,confirm=True,choices=None):
    selections=choices or {str(s['id']):[0] for s in p['stages'] if s.get('options')}
    a.api('runFlow',dict(token=p['token'],choices=selections,approve=True,confirm_risk=confirm))
    a.flow.worker.join(25)
    assert not a.flow.worker.is_alive()
    return a.flow.recent()[0]


def test_predict_and_protect(app):
    goal='Analyze people.csv then train a classifier with target Label'
    p=build(app,goal)
    assert p['stages'][2]['change']==dict(field='target',before='Label',after='label')
    with pytest.raises(RequestError):
        run(app,p,False)
    assert not app.flow.recent()
    r=run(app,p)
    assert r['status']=='checked' and 'proposal' not in r
    with pytest.raises(RequestError):
        run(app,p)
    assert not app.api('graph',{})['recent']


def test_ambiguous_target(app):
    (app.cfg.workspace/'datasets/people.csv').write_text('x,Label,label\n1,2,3')
    p=build(app,'Analyze people.csv then train a classifier with target LABEL')
    assert p['stages'][0]['advice']['confidence']=='clarify'
    with pytest.raises(RequestError):
        run(app,p)


def test_team_restart(app):
    goal='Analyze people.csv\nDebug add.py\nResearch returns in policy.md\nCheck invoice bill.txt\nDraft a summary email'
    p=build(app,goal,examples='[[1,2,3]]')
    with patch('phoenix.discovery.OllamaClient.generate',return_value='def add(a,b): return a+b'):
        r=run(app,p)
    assert r['status']=='checked'
    assert len(set(r['stages'][-1]['handoff']))==4
    assert all(s['agent']==s['verified_by'] for s in r['stages'])
    other=Studio(app.cfg)
    try:
        p=build(other,goal.replace('returns','refunds'),examples='[[1,2,3]]')
        advice=[s['advice'] for s in p['stages'] if 'advice' in s]
        assert len(advice)==4 and all(a['matches'][0]['workflow']==r['id'] for a in advice)
        assert len(other.api('evaluation7',{}))==4
    finally:
        other.close()


def test_graph_provider_reasoning(app):
    p=build(app,'Research artificial intelligence in education')
    with patch('phoenix.discovery.fetch', side_effect=[TimeoutError(),b'{"message":{"items":[{"DOI":"10.5/a","title":["Artificial intelligence in education"]}]}}']):
        r=run(app,p,choices={'1':[0,1]})
    assert r['status']=='checked'
    with patch('phoenix.discovery.fetch') as get:
        proposed=build(app,'Research AI in schools')['stages'][0]
        assert proposed['options'][0]['name']=='Crossref'
        assert proposed['advice']['matches'][0]['path'][-2:]==['Fallback','Outcome']
        get.assert_not_called()


def test_no_auto_dispatch(app):
    p=build(app,'Research cloud computing\nAnalyze people.csv')
    with patch('phoenix.discovery.fetch',side_effect=TimeoutError()) as get:
        r=run(app,p)
        assert r['status']=='partial' and r['proposal']['reused']==1
        assert r['proposal']['steps'][0]['source']=='Crossref'
        assert get.call_count==1
        assert 'token' not in json.dumps(r)
        assert app.flow.pending is None
        revision=app.api('retryFlow',dict(id=r['id']))
        with patch('phoenix.discovery.fetch',return_value=b'{"message":{"items":[{"DOI":"10.1/p","title":["Cloud computing"]}]}}'):
            fixed=run(app,revision)
        assert fixed['status']=='checked'
        scores=app.api('evaluation7',{})
        assert scores['Research']['recovered']==1
        assert scores['Data science']['reused']==1
        g=app.api('network',dict(key='workflow:'+fixed['id']))
        assert any(n['kind']=='Experience' for n in g['nodes'])


def test_invoice_hold(app):
    run(app,build(app,'Check invoice bill.txt'))
    (app.cfg.workspace/'documents/bill.txt').write_text('Invoice: B01\nSubtotal: 1\nTax: 0\nTotal: 1')
    p=build(app,'Check invoice bill.txt')
    with pytest.raises(RequestError,match='different amounts'):
        run(app,p)


def test_embedding_and_fallback(app):
    run(app,build(app,'Research returns in policy.md'))
    with patch('phoenix.llm.OllamaClient._request',return_value={'embeddings':[[1,0],[1,0]]}) as request:
        advice=build(app,'Research reimbursements in policy.md','vectors')['stages'][0]['advice']
        assert advice['matches'] and 'nomic' in advice['method']
        assert '15 days' not in str(request.call_args)
    with patch('phoenix.llm.OllamaClient._request',return_value={'embeddings':[]}):
        advice=build(app,'Research refunds in policy.md','vectors')['stages'][0]['advice']
        assert 'unavailable' in advice['method'] and advice['matches']


def test_profile_after_change(app):
    p=build(app,'Analyze people.csv')
    (app.cfg.workspace/'datasets/people.csv').write_text('a,b\n1,2')
    r=run(app,p)
    assert r['status']=='failed' and 'proposal' in r


def test_legacy_isolation(app):
    r=run(app,build(app,'Analyze people.csv',mode='legacy'))
    assert 'intelligence' not in r and app.api('evaluation7',{})=={}
