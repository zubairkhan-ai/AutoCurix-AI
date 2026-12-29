import json
from pathlib import Path
from unittest.mock import patch
import pytest
from phoenix.studio import Studio,Config,RequestError


@pytest.fixture
def app(tmp_path):
    a=Studio(Config(tmp_path))
    (tmp_path/'datasets/people.csv').write_text('x,y,label\n'+''.join(f'{i},{i%2},{i%2}\n' for i in range(60)))
    (tmp_path/'documents/bill.txt').write_text('Invoice: B01\nSubtotal: 14\nTax: 6\nTotal: 20')
    (tmp_path/'documents/policy.md').write_text('Returns within 15 days.')
    (tmp_path/'sources/add.py').write_text('def add(x,y): return x-y')
    yield a
    a.close()


def approve(a,p,options=None):
    opts=options or {str(s['id']):[0] for s in p['stages'] if 'options' in s}
    a.api('runFlow',dict(token=p['token'],choices=opts,approve=True))
    a.flow.worker.join(25)
    return a.api('flows',{})['records'][0]


def test_four(app):
    p=app.api('planFlow',dict(goal='Analyze people.csv then train a classifier with target label\nDebug add.py\nResearch returns in policy.md\nCheck invoice bill.txt\nDraft a summary email',examples='[[2,3,5]]'))
    with patch('phoenix.discovery.OllamaClient.generate',return_value='def add(x,y): return x+y'):
        r=approve(app,p)
    assert r['status']=='checked' and len(r['stages'])==10
    assert r['stages'][-1]['after']==[3,5,7,9]
    assert 'Returns within' in r['stages'][-1]['output']['body']
    assert r['stages'][4]['output']['examples_passed']==1
    assert 'token' not in r
    with pytest.raises(RequestError):
        approve(app,p)
    other=Studio(app.cfg)
    assert other.api('flows',{})['records'][0]['id']==r['id']
    other.close()


def test_fallback(app):
    goal='Research artificial intelligence in education'
    with patch('phoenix.discovery.fetch',side_effect=[TimeoutError(),json.dumps(
         dict(message=dict(items=[dict(DOI='10.1/xyz',title=['Education'])]))).encode()]) as get:
        assert app.api('discover',dict(goal=goal))['options'][0]['name']=='Wikipedia search'
        p=app.api('planFlow',dict(goal=goal))
        assert 'artificial+intelligence+in+education' in p['stages'][0]['options'][0]['url']
        get.assert_not_called()
        r=approve(app,p,{'1':[0,1]})
        assert get.call_count==2 and r['status']=='checked'
        assert 'doi.org' in r['stages'][1]['output']['report']


def test_partial(app):
    p=app.api('planFlow',dict(goal='Analyze people.csv then check invoice bill.txt\nResearch returns in policy.md'))
    (app.cfg.workspace/'datasets/people.csv').write_text('a,b\n2,4')
    r=approve(app,p)
    assert [s['status'] for s in r['stages']]==['failed','blocked','blocked','blocked','checked','checked']


def test_consent(app):
    p=app.api('planFlow',dict(goal='Check invoice bill.txt'))
    for extra in ({},{'approve':True,'choices':{'1':[10]}}):
        with pytest.raises(RequestError):
            app.api('runFlow',dict(token=p['token'],**extra))
    assert not app.flow.recent()


def test_mail(app,monkeypatch):
    for k,v in dict(HOST='example.invalid',USER='tester',PASSWORD='private',FROM='a@example.org',TO='b@example.org').items():
        monkeypatch.setenv('AUTOCURIX_SMTP_'+k,v)
    with patch('phoenix.workflows.send_message') as send:
        r=approve(app,app.api('planFlow',dict(goal='Check invoice bill.txt')))
        mail=app.api('reviewMail',dict(id=r['id'],stage=1))
        assert 'private' not in str(mail)
        send.assert_not_called()
        app.api('deliver',dict(token=mail['token'],approve=True))
        with pytest.raises(RequestError):
            app.api('deliver',dict(token=mail['token'],approve=True))
        send.assert_called_once()


def test_model_guard(app):
    with patch('phoenix.workflows.OllamaClient.generate',return_value='{"steps":[{"text":"invented","tool":"research","after":[]}]}'):
        with pytest.raises(RequestError):
            app.api('planFlow',dict(goal='Research AI',model=True))


def test_external_software(app):
    app.api('register',dict(name='remote.py',url='https://example.org/file.py'))
    with patch('phoenix.discovery.fetch',return_value=b'def add(x,y): return x+y'):
        r=approve(app,app.api('planFlow',dict(goal='Debug remote.py',examples='[[1,2,3]]')))
    assert r['stages'][1]['output']['examples_passed']==1
