import json
from unittest.mock import patch
import pytest
from phoenix.domains import preview_tasks
from phoenix.studio import Config, Studio, RequestError


def wait(app):
    app.worker.join(30)
    assert not app.worker.is_alive()
    return app.snapshot()


def execute(app, text):
    app.api('new', dict(mode='plan', text=text))
    s = wait(app)
    assert s['status'] == 'preview', s
    app.api('start', dict(id=s['id'], token=s['preview']['approval_sha256'], dependencies=True))
    return wait(app)


def test_ticket_restart(tmp_path):
    cfg = Config(tmp_path)
    app = Studio(cfg)
    (tmp_path/'business/routing.json').write_text('{"late_delivery":{"queue":"Team","response_hours":5}}')
    def plan(service, text, model):
        return preview_tasks(service, text, [dict(source=text, capability='route_ticket',
                                                  arguments=dict(ticket='OP-530', category='late_delivery'))])
    with patch('phoenix.goals.preview_request', plan):
        s = execute(app, 'Route ticket OP-530 with category late_delivery')
    assert s['status'] == 'verified'
    assert not app.api('graph', {})['recent']
    app.close()
    other = Studio(cfg)
    assert other.api('history', {})[0]['id'] == s['id']
    row = other.api('archive', dict(id=s['id']))
    assert 'approval_sha256' not in json.dumps(row)
    assert row['progress']['calls'] == 1
    result = row['results']['goal_1']['steps'][0]['output']
    assert result['queue']=='Team' and result['response_hours']==5 and not result['dispatched']
    with pytest.raises(RequestError):
        other.api('start', dict(id=s['id'], token=s['preview']['approval_sha256']))
    other.close()


def test_incomplete_inline(tmp_path):
    app = Studio(Config(tmp_path))
    s = execute(app, 'Check Python syntax of total = sum([2, 4')
    assert s['status'] == 'review_required'
    assert not app.api('history', {})
    r = s['progress']['review']
    app.api('decide', dict(id=s['id'], accept=True, token=r['review_sha256'],
                           revision=r['body']['change']['revised_plan_sha256']))
    s = wait(app)
    assert s['status'] == 'verified' and s['progress']['calls'] == 2
    app.close()


def test_lab_not_saved(tmp_path):
    app = Studio(Config(tmp_path))
    app.api('new',dict(mode='sample'))
    app.api('cancel',dict(id=wait(app)['id']))
    assert app.api('history', {}) and not app.store.list()
    app.close()
