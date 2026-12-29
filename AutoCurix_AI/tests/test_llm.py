import io
import json
from unittest.mock import patch
from urllib.error import URLError, HTTPError
import pytest
from phoenix.config import Config
from phoenix.llm import OllamaClient, LLMError

@pytest.fixture
def client(tmp_path):
    return OllamaClient(Config(tmp_path))

def response(value):
    return io.BytesIO(json.dumps(value).encode())

def test_smoke(client):
    with patch('phoenix.llm.urlopen', side_effect=[response({'models':[{'name':'qwen2.5:3b'}]}), response({'done':True,'response':'{"answer":4}'})]) as mock:
        assert client.smoke_test() == {'answer':4}
        payload = json.loads(mock.call_args.args[0].data)
        assert payload['stream'] is False and payload['format']['type'] == 'object'
        assert mock.call_args.kwargs['timeout'] == 300

@pytest.mark.parametrize('error',[TimeoutError(), URLError('offline'), HTTPError('http://localhost',500,'error',None,None)])
def test_transport(client,error):
    with patch('phoenix.llm.urlopen',side_effect=error), pytest.raises(LLMError):
        client.models()

@pytest.mark.parametrize('value',[{}, {'models':None}, {'models':[{}]}, {'error':'bad'}])
def test_bad_models(client,value):
    with patch('phoenix.llm.urlopen',return_value=response(value)), pytest.raises(LLMError):
        client.models()

def test_missing_model(client):
    with patch('phoenix.llm.urlopen',return_value=response({'models':[]})), pytest.raises(LLMError,match='not installed'):
        client.smoke_test()

@pytest.mark.parametrize('value',['bad','{"answer":"4"}','{"answer":5}','{"answer":4,"extra":1}','[]'])
def test_bad_structured(client,value):
    with patch.object(client,'models',return_value=[client.config.model]), patch.object(client,'generate',return_value=value), pytest.raises(LLMError):
        client.smoke_test()

def test_empty_prompt(client):
    with pytest.raises(ValueError): client.generate(' ')

def test_incomplete(client):
    with patch('phoenix.llm.urlopen',return_value=response({'done':False,'response':'hello'})), pytest.raises(LLMError):
        client.generate('hello')

def test_bad_json(client):
    with patch('phoenix.llm.urlopen',return_value=io.BytesIO(b'bad')), pytest.raises(LLMError):
        client.models()
