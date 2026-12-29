"""Live planning through the same server and operator boundary used by Studio."""
from dataclasses import replace
from http.client import HTTPConnection
import json
from threading import Thread
import pytest
from checks.goals_live import PAIRS, EDITS, runtime
from phoenix.studio import Config, Studio, Server


@pytest.mark.parametrize('index', range(4), ids=['data', 'software', 'research', 'business'])
def test_studio_live(tmp_path, index):
    runtime(tmp_path, True)
    (tmp_path / 'sources/router.py').write_text('def route(x): return x\n', encoding='utf8')
    app = Studio(replace(Config.from_env(), workspace=tmp_path))
    with Server(app) as server:
        t = Thread(target=server.serve_forever)
        t.start()

        def send(action, **payload):
            conn = HTTPConnection(server.host, timeout=15)
            conn.request('POST', '/api/'+action, json.dumps(payload), {
                'Origin': 'http://'+server.host, 'Content-Type': 'application/json', 'X-Studio': server.token})
            response = conn.getresponse()
            assert response.status == 200
            result = json.loads(response.read())
            conn.close()
            if action != 'state':
                app.worker.join(360)
                return send('state')
            return result
        try:
            text, capability, arguments, *_ = PAIRS[index]
            s = send('new', mode='plan', text=text)
            assert s['status'] == 'preview', s
            step, = s['preview']['scope']['plans']['goal_1']['steps']
            assert (step['capability'], step['arguments']) == (capability, arguments)
            s = send('start', id=s['id'], token=s['preview']['approval_sha256'])
            if EDITS[index]:
                r = s['progress']['review']
                p = r['body']['change']
                assert (p['change']['field'], p['change']['new']) == EDITS[index]
                s = send('decide', id=s['id'], token=r['review_sha256'], accept=True,
                         revision=p['revised_plan_sha256'])
            assert s['status'] == 'verified' and s['progress']['goals'][0]['proofs']
            assert s['results']['goal_1']['steps']
        finally:
            server.shutdown()
            t.join()
            app.close()
