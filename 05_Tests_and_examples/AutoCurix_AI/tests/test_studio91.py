from unittest.mock import patch

import pytest

from phoenix.discovery import inspect_code
from phoenix.repair91 import local_candidate, python_source
from test_studio4 import app
from test_studio7 import run
from test_studio8 import ask

MODEL='phoenix.discovery.OllamaClient.generate'
GOAL='Mere Python code calc.py mein error find karke fix karo'


def test_live_scenario_without_model(app):
    path=app.cfg.workspace/'sources/calc.py'
    original='def add(a,b):\n    return a-b\n'
    path.write_text(original)
    with patch(MODEL,side_effect=AssertionError('unnecessary model call')) as model:
        r=ask(app,GOAL)
        result=run(app,r['plan'])
        model.assert_not_called()
    assert result['status']=='checked'
    assert result['stages'][1]['output']['examples_passed']==5
    assert path.read_text()==original
    reply=app.api('chats',dict(thread=r['thread']))['messages'][-1]['reply']
    assert 'Local operator repair' in reply and 'return a + b' in reply


def test_saved_failure_recovery(app):
    with patch('phoenix.repair91.local_candidate',return_value=None),patch(MODEL,return_value='bad syntax !!!'):
        r=ask(app,'Debug add.py')
        failed=run(app,r['plan'])
    assert failed['status']=='failed' and failed.get('proposal')
    assert 'Syntax error at line' in failed['stages'][0]['error']
    retry=ask(app,'Retry',r['thread'],retry=failed['id'])
    assert len(app.flow.recent())==1
    assert run(app,retry['plan'])['status']=='checked'


@pytest.mark.parametrize('source',[
    'Here is your fix:\n```python\ndef add(x,y): return x+y\n```\nDone.',
    '~~~Python3\r\ndef add(x,y): return x+y\r\n~~~',
    '{"code":"def add(x,y): return x+y"}',
    'def add(x,y): return x+y'])
def test_draft_forms(app,source):
    with patch(MODEL,return_value=source):
        p=ask(app,'Debug add.py',examples='[[3,4,7]]')['plan']
        assert run(app,p)['status']=='checked'


@pytest.mark.parametrize('draft',['','```python\npass','```js\na\n```','```py\nx\n```\n```py\ny\n```'])
def test_invalid_draft(draft):
    with pytest.raises(ValueError):
        python_source(draft)


def test_ambiguous_and_unsupported():
    assert not local_candidate('def f(x,y):return x*y',[[1,0,1],[2,0,2],[3,0,3]],inspect_code)
    assert not local_candidate('def f(x,y):return x*y+1',[[1,2,3]]*3,inspect_code)
    assert not local_candidate('def f(x,y):return x*y',[[1,2,3]],inspect_code)


def test_second_draft_preserves_input(app):
    p=ask(app,'Debug add.py',examples='[[5,4,9]]',repair_once=True)['plan']
    with patch(MODEL,side_effect=['invalid !!!','def add(x,y): return x+y']) as gen:
        assert run(app,p)['status']=='checked'
        assert 'return x-y' in gen.call_args.args[0] and 'invalid !!!' in gen.call_args.args[0]
