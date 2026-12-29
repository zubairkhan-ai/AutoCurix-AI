from unittest.mock import patch
import pytest
from test_studio4 import app
from phoenix.studio import RequestError
from checks.verify_studio8 import run, check


def ask(app,text,key='',**kwargs):
    return app.api('assist',dict(text=text,thread=key,**kwargs))


def test_collaboration_and_restart(tmp_path):
    check(tmp_path)


def test_recall(app):
    choice=ask(app,'Please analyze people.csv')
    assert choice['route']=='workflow' and not app.flow.recent()
    key=choice['thread']
    with pytest.raises(RequestError):
        app.api('runFlow',dict(token=choice['plan']['token'],approve=False))
    assert run(app,choice['plan'])['status']=='checked'
    with pytest.raises(RequestError):
        run(app,choice['plan'])
    follow=ask(app,'Now train a classifier with target label',key)
    assert 'people.csv' in follow['plan']['goal']
    assert run(app,follow['plan'])['status']=='checked'
    assert ask(app,'What happened?',key)['route']=='recap'
    m=app.api('chats',dict(thread=key))['messages']
    assert len(m)==3 and 'target label' in m[-1]['reply']
    assert 'people.csv' in ask(app,'Profile it',key)['plan']['goal']
    with pytest.raises(RequestError):
        ask(app,'Profile it')
    with pytest.raises(RequestError):
        ask(app,'Retry',retry=m[0]['workflow'])


def test_chat_memory(app):
    with patch('phoenix.llm.OllamaClient.stream_chat',side_effect=lambda msgs: iter(['Hi',' there'])) as stream:
        c=ask(app,'What is an invoice?')
        app.worker.join(5)
        key=c['state']['thread']
        assert c['route']=='chat'
        run(app,ask(app,'Check invoice bill.txt',key)['plan'])
        ask(app,'How do tax rates work?',key)
        app.worker.join(5)
        assert len(stream.call_args.args[0])==4
        assert 'Hi there' in str(stream.call_args.args[0])
        assert 'B01' not in str(stream.call_args.args[0])


def test_task_bridge(app):
    r=ask(app,'Check Python syntax of total = sum([2, 4')
    app.worker.join(5)
    assert r['route']=='task' and app.snapshot()['status']=='preview'
    assert app.api('chats',dict(thread=r['thread']))['messages'][0]['id']=='task-'+r['state']['id']


@pytest.mark.parametrize('goal',['Send a payment','Analyze people.csv then delete it',
    'Analyze missing.csv','Check invoice bill.txt and policy.md','Train a classifier on people.csv',
    'Route ticket OP-530 with category late_delivery then research policy.md'])
def test_guard(app,goal):
    with pytest.raises(RequestError):
        ask(app,goal)
    assert not app.flow.recent()


def test_stale_plan(app):
    old=ask(app,'Analyze people.csv')
    ask(app,'Check invoice bill.txt')
    with pytest.raises(RequestError):
        run(app,old['plan'])
    assert not app.flow.recent()


def test_debug(app):
    reply=ask(app,'Debug add.py',examples='[[2,3,5]]')
    with patch('phoenix.discovery.OllamaClient.generate',return_value='def add(x,y): return x+y'):
        assert run(app,reply['plan'])['status']=='checked'
    assert 'examples passed: 1' in app.api('chats',dict(thread=reply['thread']))['messages'][0]['reply']
