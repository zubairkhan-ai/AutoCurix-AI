import io
import threading
from unittest.mock import patch
import pytest
from phoenix.studio import Studio,Config,RequestError
from phoenix.discovery import fetch,inspect_code
from phoenix.llm import OllamaClient,LLMError


@pytest.fixture
def app(tmp_path):
    a=Studio(Config(tmp_path))
    yield a
    a.close()


def test_chat(app):
    first=threading.Event()
    resume=threading.Event()
    prompts=[]
    def stream(self,messages):
        prompts.append(messages)
        yield 'سلام'
        first.set()
        resume.wait(4)
        yield ' world'
    def send(t,key=''):
        first.clear()
        app.api('new',dict(mode='chat',stream=True,text=t,thread=key))
        assert first.wait(3)
        assert app.snapshot()['reply'].startswith('سلام')
        resume.set()
        app.worker.join(5)
        return app.snapshot()['thread']
    with patch.object(OllamaClient,'stream_chat',stream):
        a=send('My name is Ada')
        b=send('Second')
        assert a!=b and len(prompts[1])==2
        send('Name?',a)
        assert prompts[2][1]['content']=='My name is Ada'
    other=Studio(app.cfg)
    data=other.api('chats',{})
    assert data['thread']==a and len(data['threads'])==2
    assert data['messages'][1]['reply']=='سلام world'
    assert len(other.api('chats',dict(thread=b))['messages'])==1
    other.close()


def test_wire(app):
    model=OllamaClient(app.cfg)
    with patch('phoenix.llm.urlopen',return_value=io.BytesIO(b'{"message":{"content":"a"}}\n{"done":true}\n')):
        assert list(model.stream_chat([]))==['a']
    with patch('phoenix.llm.urlopen',return_value=io.BytesIO(b'{"message":{"content":"a"}}\n')):
        with pytest.raises(LLMError):
            list(model.stream_chat([]))


def job(app,goal,**opts):
    plan=app.api('discover',dict(goal=goal,**opts))
    return app.api('execute',dict(token=plan['options'][0]['token']))


def test_four(app):
    root=app.cfg.workspace
    (root/'datasets/a.csv').write_text('x,y\n1,2\n3,\n')
    assert job(app,'Analyze dataset a.csv')['output']['rows']==2
    (root/'sources/calc.py').write_text('def add(x,y): return x-y')
    with patch.object(OllamaClient,'generate',return_value='def add(x,y): return x+y'):
        assert job(app,'debug calc.py',examples='[[2,3,5]]')['output']['examples_passed']==1
        assert job(app,'generate python function')['output']['syntax']=='valid'
    assert 'x-y' in (root/'sources/calc.py').read_text()
    (root/'documents/policy.md').write_text('Intro\nRefund within 7 days.')
    assert job(app,'research refund policy.md')['output']['references'][0]['location']=='line 2'
    (root/'documents/bill.txt').write_text('Invoice: A45\nSubtotal: 45\nTax: 5\nTotal: 50')
    assert not job(app,'invoice bill.txt')['output']['sent']
    with patch.object(OllamaClient,'generate',return_value='Hello'):
        assert 'X-Unsent' in job(app,'email policy.md')['output']['draft']
    assert len(app.api('resources',{})['jobs'])==6


def test_changed(app):
    path=app.cfg.workspace/'datasets/a.csv'
    path.write_text('x,y\n2,3')
    plan=app.api('discover',dict(goal='dataset a.csv'))
    token=plan['options'][0]['token']
    path.write_text('x,y\n2,4')
    assert app.api('execute',dict(token=token))['status']=='failed'
    with pytest.raises(RequestError):
        app.api('execute',dict(token=token))
    assert app.api('discover',dict(goal='dataset a.csv'))['options'][0]['memory']=='failed'


def test_remote(app):
    with patch('phoenix.discovery.fetch',return_value=b'a,b\n1,2') as get:
        plan=app.api('discover',dict(goal='Analyze iris dataset'))
        get.assert_not_called()
        assert app.api('execute',plan['options'][0])['status']=='checked'
        assert (app.cfg.workspace/'datasets/iris.csv').exists()
    with pytest.raises(ValueError):
        fetch('https://127.0.0.1/private')
    with pytest.raises(ValueError):
        inspect_code('def f(x): return print(x)',[[1,2]])


def test_invoice_mismatch(app):
    path=app.cfg.workspace/'documents/bill.txt'
    path.write_text('Invoice: A45\nSubtotal: 45\nTax: 5\nTotal: 55')
    assert job(app,'invoice bill.txt')['status']=='failed'
    app.api('register',dict(name='info.html',url='https://example.com/info.html'))
    with patch('phoenix.discovery.fetch',return_value=b'<script>bad</script><p>Local evidence.</p>'):
        out=job(app,'Research evidence info.html')['output']
        assert out['references'][0]['quote']=='Local evidence.'


def test_interrupted_stream(app):
    def interrupt(*args):
        yield 'partial'
        raise LLMError('Interrupted')
    with patch.object(OllamaClient,'stream_chat',interrupt):
        app.api('new',dict(mode='chat',stream=True,text='test'))
        app.worker.join(4)
    row=app.api('chats',{})['messages'][0]
    assert row['status']=='error' and row['reply']=='partial'
