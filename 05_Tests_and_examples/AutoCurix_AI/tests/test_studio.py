"""HTTP boundaries, operator decisions, session isolation and real tool execution."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import base64
import json
import threading

import pytest

from phoenix.config import Config
from phoenix.studio import Studio, Server, RequestError


@pytest.fixture
def app(tmp_path):
    studio = Studio(Config(tmp_path))
    yield studio
    studio.close()


@pytest.fixture
def client(app):
    with Server(app) as s:
        thread = threading.Thread(target=s.serve_forever, kwargs={'poll_interval': .025})
        thread.start()

        def call(path, data=None, **extra):
            c = HTTPConnection(s.host, timeout=20)
            headers = {'Origin': 'http://'+s.host, 'Content-Type': 'application/json', 'X-Studio': s.token}
            headers.update(extra)
            c.request('GET' if data is None else 'POST', path,
                      None if data is None else json.dumps(data), headers)
            response = c.getresponse()
            assert "frame-ancestors 'none'" in response.getheader('Content-Security-Policy')
            raw = response.read()
            c.close()
            return response.status, json.loads(raw) if data is not None else raw
        try:
            yield call
        finally:
            s.shutdown()
            thread.join()


def finish(app):
    app.worker.join(40)
    assert not app.worker.is_alive()
    return app.snapshot()


def begin(app):
    app.api('new', {'mode': 'sample'})
    s = finish(app)
    return dict(id=s['id'], token=s['preview']['approval_sha256'], dependencies=True)


def decision(s):
    r = s['progress']['review']
    return dict(id=s['id'], token=r['review_sha256'], accept=True,
                revision=r['body']['change']['revised_plan_sha256'])


def test_real_reviews_over_http(app, client):
    def send(action, **data):
        status, result = client('/api/'+action, data)
        assert status == 200, result
        return result
    send('new', mode='sample')
    s = finish(app)
    assert s['progress']['calls'] == 0
    send('start', id=s['id'], token=s['preview']['approval_sha256'], dependencies=True)
    for _ in range(4):
        finish(app)
        s = send('state')
        d = decision(s)
        assert client('/api/decide', dict(d, revision='stale'))[0] == 409
        send('decide', **d)
        assert client('/api/decide', d)[0] == 409
    s = finish(app)
    assert s['status'] == 'verified' and s['progress']['calls'] == 8
    assert s['results']['route']['steps'][-1]['output']['dispatched'] is False
    assert all(g['proofs'] for g in s['progress']['goals'])
    assert send('history')[0]['id'] == s['id']
    assert send('graph')['summary']['cases'] == 0
    g = send('graph', sample=True)
    assert len(g['summary']['domains']) == 4
    assert send('audit', sample=True)['counts']['cases'] == 4
    for row in g['recent']:
        trace = send('trace', sample=True, incident=row['id'])
        nodes = {node['id'] for node in trace['nodes']}
        assert trace['edges'] and all({e['source'], e['target']} <= nodes for e in trace['edges'])


@pytest.mark.parametrize('headers', [{'Host': 'example.org'}, {'Origin': 'null'},
    {'X-Studio': ''}, {'Content-Type': 'text/plain'}, {'Sec-Fetch-Site': 'cross-site'}])
def test_cross_origin(client, headers):
    assert client('/api/state', {}, **headers)[0] == 403


@pytest.mark.parametrize('path', ['/', '/studio.js', '/studio.css', '/../../README.md', '/api/state'])
def test_static_whitelist(client, path):
    status, raw = client(path)
    assert status == (200 if path in ('/', '/studio.js', '/studio.css') else 404)
    assert b'__SESSION__' not in raw


@pytest.mark.parametrize('name', ['../x.csv', 'x\\x.py', 'NUL.txt', 'x.json', 'x.exe', 'a/b.md', 'x.py:ads'])
def test_invalid_path(name, client):
    for action in ('read', 'upload'):
        assert client('/api/'+action, {'name': name, 'content': 'YQ=='})[0] == 409


@pytest.mark.parametrize('name', ['sample.csv', 'report.md', 'file.txt', 'module.py', 'routing.json'])
def test_import_once(app, name):
    raw = b'{"abc":{"queue":"Care","response_hours":12}}' if name.endswith('json') else b'raise Exception()'
    d = dict(name=name, content=base64.b64encode(raw).decode())
    app.api('upload', d)
    assert app.api('files', {})[0]['name'] == name
    assert app.api('read', d)['text'] == raw.decode()
    with pytest.raises(RequestError):
        app.api('upload', d)


def test_double_start_and_cancel(app, client):
    data = begin(app)
    assert client('/api/start', dict(data, dependencies=False))[0] == 409
    assert client('/api/start', dict(data, token='old'))[0] == 409
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda d: client('/api/start', d)[0], [data]*2)) == [200, 409]
    assert finish(app)['progress']['calls'] == 1
    app.api('cancel', data)
    s = finish(app)
    assert s['progress']['calls'] == 1 and s['status'] == 'stopped'


def test_decline(app):
    app.api('start', begin(app))
    d = decision(finish(app))
    app.api('decide', dict(d, accept=False))
    s = finish(app)
    assert s['progress']['review']['body']['goal'] == 'research'
    app.api('decide', decision(s))
    assert finish(app)['status'] == 'partial'


def test_stale_policy(app):
    app.api('start', begin(app))
    for _ in range(3):
        app.api('decide', decision(finish(app)))
    d = decision(finish(app))
    (app.sample.workspace / 'business/routing.json').write_text('{}')
    app.api('decide', d)
    s = finish(app)
    assert not s['progress']['verified'] and s['progress']['calls'] == 7


def test_isolated_chat(app, monkeypatch):
    monkeypatch.setattr('phoenix.studio.OllamaClient.generate', lambda self, prompt: 'Approved')
    app.api('new', dict(mode='chat', text='hello'))
    assert finish(app)['reply'] == 'Approved'
    assert app.board is None and not app.api('graph', {})['recent']


def test_limits(app):
    app.api('new', {'mode': 'sample', 'limit': 1})
    assert finish(app)['status'] == 'error'
    d = begin(app)
    with pytest.raises(RequestError):
        app.api('new', dict(mode='chat', text='hi'))
    app.api('cancel', d)
    with pytest.raises(RequestError):
        app.api('start', d)
