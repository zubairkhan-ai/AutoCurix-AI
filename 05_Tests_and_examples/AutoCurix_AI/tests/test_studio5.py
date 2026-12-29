import json
from unittest.mock import patch

import pytest
from phoenix.studio import Studio, Config, RequestError
from test_studio4 import app, approve
from test_studio2 import execute


def selected(a, **params):
    listing = a.api('knowledge', params)
    assert listing['total'] == 1
    return a.api('network', {'key':listing['records'][0]['key']})


def test_research_restart_and_unused_fallback(app):
    goal = 'Research artificial intelligence in education'
    plan = app.api('planFlow', dict(goal=goal))
    data = dict(query=dict(pages=[dict(title='AI education',extract='Private excerpt')]))
    with patch('phoenix.discovery.fetch',return_value=json.dumps(data).encode()):
        approve(app,plan,{'1':[0,1]})
    other = Studio(app.cfg)
    try:
        graph = selected(other, domain='Research assistant')
        assert 'AI education' in str(graph)
        for private in ('Crossref','Private excerpt','token','?action'):
            assert private not in str(graph)
        assert not other.api('graph',{})['recent']
    finally:
        other.close()


def test_actual_fallback_and_ranking(app):
    goal = 'Research learning'
    plan = app.api('planFlow',dict(goal=goal))
    with patch('phoenix.discovery.fetch',side_effect=[TimeoutError(),b'{"message":{"items":[{"DOI":"10.1/a","title":["Paper"]}]}}']):
        approve(app,plan,{'1':[0,1]})
    graph = selected(app)
    assert [(n['label'],n['status']) for n in graph['nodes'] if n['kind'] in ('Resource','Fallback')] == [
        ('Wikipedia search','failed'), ('Crossref','checked')]
    assert 'https://doi.org/10.1/a' in str(graph)
    with patch('phoenix.discovery.fetch') as fetch:
        assert app.api('planFlow',dict(goal=goal))['stages'][0]['options'][0]['name']=='Crossref'
        assert app.api('planFlow',dict(goal='Research physics'))['stages'][0]['options'][0]['name']=='Wikipedia search'
        fetch.assert_not_called()


def test_combined(app):
    plan=app.api('planFlow',dict(goal='Analyze people.csv\nDebug add.py\nResearch returns in policy.md\nCheck invoice bill.txt\nDraft a summary email',examples='[[2,3,5]]'))
    with patch('phoenix.discovery.OllamaClient.generate',return_value='def add(x,y): return x+y'):
        approve(app,plan)
    graph=selected(app)
    assert len(graph['item']['domains'])==4
    for domain in graph['item']['domains']:
        assert selected(app,domain=domain)==graph
    assert all(0<=e['source']<e['target']<len(graph['nodes']) for e in graph['edges'])
    assert sum(e['relation']=='requires prior result' for e in graph['edges'])==8
    assert 'def add' not in str(graph)
    assert not app.api('knowledge',dict(kind='agent'))['total']


def test_legacy_agent_and_paging(app):
    for i in range(43):
        app.store.query('INSERT INTO jobs(report) VALUES(?)', json.dumps(dict(
            name='bill.txt',goal='Check invoice',tool='invoice',status='checked',created=i,
            output=dict(body='private body'))))
    app.store.query('INSERT INTO jobs(report) VALUES(?)','bad json')
    rows=app.api('knowledge',dict(search='INVOICE',offset=40))
    assert rows['skipped']==1 and len(rows['records'])==3
    assert 'private body' not in str(app.api('network',rows['records'][0]))
    for value in ('turns:1','workflow:fake','agent:1 OR 1=1'):
        with pytest.raises(RequestError):
            app.api('network',dict(key=value))


def test_task(app):
    result=execute(app,'Check Python syntax of total = sum([2, 4')
    assert result['status']=='review_required'
    from test_studio2 import wait
    review=result['progress']['review']
    app.api('decide',dict(id=result['id'],accept=True,token=review['review_sha256'],
                          revision=review['body']['change']['revised_plan_sha256']))
    wait(app)
    g=selected(app,kind='task')
    assert [n['status'] for n in g['nodes'] if n['kind']=='Tool']==['failed','succeeded']
