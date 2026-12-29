import pytest
from phoenix.config import Config
from phoenix.state import TaskState

def test_workspace(tmp_path):
    c = Config(tmp_path)
    c.initialize(); c.initialize()
    assert all((tmp_path / n).is_dir() for n in ('datasets','artifacts','logs','memory'))

def test_valid_path(tmp_path):
    assert Config(tmp_path).dataset_path('a.csv') == tmp_path / 'datasets/a.csv'

@pytest.mark.parametrize('name', ['../secret.csv','a.exe','/outside.csv'])
def test_invalid_path(tmp_path,name):
    with pytest.raises(ValueError): Config(tmp_path).dataset_path(name)

@pytest.mark.parametrize('kwargs', [{'max_retries':-1},{'timeout':0},{'model':''}])
def test_invalid_config(tmp_path,kwargs):
    with pytest.raises(ValueError): Config(tmp_path,**kwargs)

def test_env(tmp_path,monkeypatch):
    monkeypatch.setenv('PHOENIX_WORKSPACE',str(tmp_path)); monkeypatch.setenv('PHOENIX_MAX_RETRIES','2')
    assert Config.from_env().max_retries == 2
    assert Config.from_env().workspace == tmp_path

def test_state():
    s=TaskState('Inspect CSV'); s.transition('running'); s.transition('succeeded')
    assert s.status=='succeeded' and len(s.events)==2
    with pytest.raises(ValueError): s.transition('running')

def test_empty():
    with pytest.raises(ValueError): TaskState(' ')

def test_unique():
    assert TaskState('a').task_id != TaskState('a').task_id

def test_failure():
    s=TaskState('a'); s.transition('running'); s.transition('failed'); assert s.status=='failed'
