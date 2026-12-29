from http.client import HTTPConnection
from threading import Thread
from pathlib import Path
import autocurix
from phoenix import studio


def test_legacy_entry():
    assert autocurix.main is studio.main


def test_identity_and_logo(tmp_path):
    app = studio.Studio(studio.Config(tmp_path))
    with studio.Server(app) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            for path in ('/', '/studio.js', '/autocurix.png'):
                client = HTTPConnection(server.host)
                client.request('GET', path)
                response = client.getresponse()
                raw = response.read()
                assert response.status == 200
                if path.endswith('.png'):
                    assert response.getheader('Content-Type') == 'image/png'
                    assert raw.startswith(b'\x89PNG') and raw == Path(studio.__file__).with_name('autocurix.png').read_bytes()
                else:
                    assert b'AutoCurix AI' in raw and b'PhoenixAI' not in raw
                    assert b'/autocurix.png' in raw and b'#bird' not in raw
                client.close()
        finally:
            server.shutdown()
            thread.join()
            app.close()
