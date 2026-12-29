import json
import socket
from unittest.mock import patch,MagicMock
import pytest
from phoenix.discovery import wiki_results,fetch
from phoenix.studio import Config,Studio


def test_wiki():
    pages=[dict(title='Machine learning',extract='An introduction')]
    assert wiki_results(json.dumps(dict(query=dict(pages=pages))))[0]['reference'].endswith('Machine_learning')
    with pytest.raises(ValueError,match='ratelimited'):
        wiki_results('{"error":{"code":"ratelimited"}}')
    with pytest.raises(ValueError,match='no usable'):
        wiki_results('{"query":{}}')


def test_dns_and_fallback(tmp_path):
    a=Studio(Config(tmp_path))
    plan=a.api('planFlow',dict(goal='Research artificial intelligence in education'))
    with patch('phoenix.discovery.fetch',side_effect=[socket.gaierror(),b'{"message":{"items":[{},{"DOI":"10.12/a","title":["Study"]}]}}']):
        a.api('runFlow',dict(token=plan['token'],approve=True,choices={'1':[0,1]}))
        a.flow.worker.join()
    record=a.flow.recent()[0]
    assert record['status']=='checked'
    assert 'DNS' in record['stages'][0]['attempts'][0]['error']
    a.close()


def test_pinned_address_and_status():
    with patch('phoenix.discovery.socket.getaddrinfo',return_value=[(0,0,0,0,(ip,443)) for ip in ['1.1.1.1','8.8.8.8']]),patch('phoenix.discovery.HTTPSConnection') as connection,patch('phoenix.discovery.socket.create_connection',side_effect=[TimeoutError(),MagicMock()]) as connect:
        conn=connection.return_value
        conn.request.side_effect=lambda *a,**kw:conn._create_connection()
        conn.getresponse.return_value.status=429
        with pytest.raises(ValueError,match='HTTP 429'):
            fetch('https://example.com/data')
        assert connect.call_count==2
