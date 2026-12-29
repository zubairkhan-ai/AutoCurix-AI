"""Single-user AutoCurix AI Studio. The browser requests decisions, GoalSession owns execution."""
import argparse
import base64
import codecs
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3
from .studio_store import RunStore, archive_value
from . import assistant8, guide9
import secrets
import tempfile
import threading
import time
import webbrowser

from .config import Config
from .goals import GoalSession, RunBudget
from .graph_consolidation import GraphConsolidator
from .graph_store import FailureGraph
from .llm import OllamaClient
from .local_inputs import safe_name, _read, _check_entry
from .work_adapters import _routing_rules

from .discovery import Agent, document
from .workflows import Workflow, query_for, mail_settings, review_mail, deliver

KINDS = {'.pdf': ('documents',5000000), '.html': ('documents',1000000), '.csv': ('datasets', 5_000_000), '.py': ('sources', 128000),
         '.md': ('documents', 1000000), '.txt': ('documents', 1000000),
         '.json': ('business', 32000)}
ASSETS = {'/autocurix.png': ('autocurix.png', 'image/png'),
          '/': ('studio.html', 'text/html'), '/studio.css': ('studio.css', 'text/css'),
          '/studio.js': ('studio.js', 'application/javascript')}
MAX_POST = 7_000_000


class RequestError(ValueError):
    pass


def require(ok, message='This decision has expired. Refresh the run.'):
    if not ok:
        raise RequestError(message)


def input_text(path,raw):
    """Validate the preview without converting the stored bytes."""
    encoding='utf-8-sig'
    if path.suffix.lower() in ('.csv','.py','.md','.txt') and len(raw)<=512_000:
        if raw.startswith((codecs.BOM_UTF32_BE,codecs.BOM_UTF32_LE)):
            encoding='utf-32'
        elif raw.startswith((codecs.BOM_UTF16_BE,codecs.BOM_UTF16_LE)):
            encoding='utf-16'
    try:
        text=raw.decode(encoding)
    except UnicodeError:
        raise RequestError('Check the encoding. Use UTF-8 or supported marked text.') from None
    require('\x00' not in text,'Use text without embedded nulls.')
    if encoding!='utf-8-sig':
        require(text.strip() and not re.search(r'[\x01-\x08\x0b\x0e-\x1f]',text),
                'Expected readable text after decoding.')
    return text


def location(config, name):
    require(safe_name(name, KINDS), 'Choose a simple filename with a supported extension.')
    folder, limit = KINDS[Path(name).suffix.lower()]
    if folder == 'business':
        require(name == 'routing.json', 'The policy must be named routing.json.')
    if folder == 'datasets':
        limit = min(limit, config.dataset_max_bytes)
    directory = config.workspace / folder
    require(directory.resolve() == directory, 'Linked folders are unavailable.')
    _check_entry(directory.lstat())
    return directory / name, limit


def outputs(board):
    data = {}
    for goal, record in board.results().items():
        steps = []
        for run in record.get('runs', []):
            for step in run.get('steps', []):
                outcome = step.get('outcome') or {}
                steps.append(dict(tool=step['capability'], status=step['status'],
                                  output=outcome.get('result', outcome)))
        data[goal] = dict(steps=steps, reason=record.get('reason'),
                          evidence=record.get('causal_evidence'), ranking=record.get('rankings'))
    return data


class Studio:
    def __init__(self, config):
        self.cfg = replace(config, workspace=config.workspace.absolute())
        self.cfg.initialize()
        for folder, _ in KINDS.values():
            (self.cfg.workspace / folder).mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(prefix='autocurix_studio_')
        self.sample = None
        self.lock = threading.RLock()
        self.history = []
        self.store = None
        self.storage_error = False
        try:
            self.store = RunStore(self.cfg.workspace)
        except (OSError, sqlite3.Error, ValueError):
            self.storage_error = True
        self.flow = Workflow(self.cfg,self.store)
        self.agent = Agent(self.cfg,self.store)
        self.agent_busy = False
        self.state = dict(id='', status='idle', sample=False)
        self.busy = False
        self.board = None
        self.stop = False
        self.worker = None

    def close(self):
        with self.lock:
            self.stop = True
            if self.board:
                self.board.cancel()
        if self.worker:
            self.worker.join()
        self.flow.cancel.set()
        if self.flow.worker:
            self.flow.worker.join()
        self.temp.cleanup()

    def snapshot(self):
        with self.lock:
            state = dict(self.state, busy=self.busy, cancelling=self.stop)
            if self.board:
                state['progress'] = self.board.progress()
            return state

    def _work(self, operation):
        def run():
            try:
                update = operation()
                with self.lock:
                    if isinstance(update, GoalSession):
                        if self.stop:
                            self.state.update(status='cancelled')
                        else:
                            self.board = update
                            self.state.update(status='preview', preview=update.preview())
                    elif isinstance(update, str):
                        self.state.update(status='cancelled' if self.stop else 'answered',
                                          reply=self.state.get('reply','') if self.stop else update)
                    else:
                        if self.stop and update.get('review'):
                            update = self.board.decide(update['review']['review_sha256'], accept=False)
                        self.state.update(status=update['status'], results=outputs(self.board))
            except Exception as exc:
                hints = {'planning_blocked': 'No valid plan. Check the model, filename and required arguments.',
                         'insufficient_call_budget': 'Increase the call limit to cover this plan.',
                         'unsupported_goal_contract': 'This tool has no supported read-only goal contract.',
                         'unresolved_goal': 'Resolve any missing inputs or constraints first.'}
                with self.lock:
                    self.state.update(status='error', message=hints.get(str(exc),
                        f'{type(exc).__name__}. Check local inputs, Ollama and model availability.'))
            finally:
                with self.lock:
                    self.busy = False
                    if self.state['status'] not in ('preview', 'review_required'):
                        self._archive()
        self.busy = True
        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()
        return self.snapshot()

    def _archive(self):
        if self.state.get('thread'):
            try:
                self.store.query('UPDATE turns SET reply=?,status=? WHERE id=?',
                                 self.state.get('reply',''),self.state['status'],self.state['id'])
            except (ValueError,OSError,sqlite3.Error):
                self.storage_error=True
                self.state['message']='Chat save failed.'
            return
        row = archive_value(self.snapshot())
        row['stored'] = False
        if self.store and row['mode'] == 'plan':
            try:
                self.store.save(row)
                if row.get('conversation'):
                    self.store.query("UPDATE turns SET reply=? WHERE id=?",'Task '+row['status']+'. Open the saved run for evidence.','task-'+row['id'])
                row['stored'] = True
            except (OSError, sqlite3.Error, ValueError, TypeError):
                self.storage_error = True
        self.history = [row, *self.history[:19]]

    def _task(self, goals, limit):
        # Exact, incomplete numeric assignments only. Keep multiple intents on the normal planner.
        plans = None
        if len(goals) == 1:
            text = goals[0]['objective']
            match = re.fullmatch(r'(?i:check python syntax of) +([A-Za-z_]\w* *= *(?:[A-Za-z_]\w*)?[(\[][0-9 ,.+*/()\[\]-]*)', text)
            if match and any(text.count(a) > text.count(b) for a,b in ('()', '[]')):
                from .domains import build_coordinator, preview_tasks
                result = preview_tasks(build_coordinator(self.cfg), text, [
                    dict(capability='check_python_syntax', source=text, arguments={'source': match[1]})])
                if result.get('plan'):
                    plans = {goals[0]['id']: result['plan']}
        return GoalSession(self.cfg, goals, plans=plans, model=None if plans else OllamaClient(self.cfg),
                           budget=RunBudget(limit, 900))

    def _prepare(self, data, conversation=None):
        mode = data.get('mode')
        require(mode in ('plan', 'sample', 'chat'), 'Choose a planning mode.')
        text = data.get('text', '')
        require(type(text) is str and len(text) <= 12000 and (mode == 'sample' or text.strip()),
                'Enter a request of up to 12,000 characters.')
        limit = data.get('limit', 12)
        require(type(limit) is int and 1 <= limit <= 48, 'Use a call limit from 1 to 48.')
        goals = []
        for line in text.splitlines():
            if line.strip():
                after = [goals[-1]['id']] if goals and data.get('chain') is True else []
                goals.append(dict(id=f'goal_{len(goals)+1}', objective=line.strip(), after=after))
        if mode == 'sample':
            from PhoenixAI_8EF_Demo import setup
            from PhoenixAI_10_Demo import board_for
            if not self.sample:
                self.sample = setup(Path(self.temp.name) / 'lab')
            text = 'Four-domain recovery lab'
            operation = lambda: board_for(self.sample, budget=RunBudget(limit, 900))
        elif mode == 'chat':
            require(self.store,'Chat database unavailable.')
            key=data.get('thread') or secrets.token_hex(12)
            require(type(key) is str and re.fullmatch('[0-9a-f]{24}',key))
            prior=self.store.messages(key)
            require(prior or not data.get('thread'),'Chat unavailable.')
            messages=[]
            left=13500-len(text)
            for turn in reversed(prior):
                if turn['status']!='answered':
                    continue
                left-=len(turn['text'])+len(turn['reply'])+30
                if left<0:
                    break
                messages[:0]=[dict(role='user',content=turn['text']),dict(role='assistant',content=turn['reply'])]
            messages.insert(0,dict(role='system',content='AutoCurix AI chat. No tools or approvals.'))
            messages.append(dict(role='user',content=text))

            def operation():
                client=OllamaClient(self.cfg)
                if not data.get('stream'):
                    return client.generate(json.dumps(messages))
                for part in client.stream_chat(messages):
                    with self.lock:
                        if self.stop:
                            return ''
                        self.state['reply']+=part
                if not self.state['reply'].strip():
                    raise ValueError('empty_chat')
                return self.state['reply']
        else:
            operation = lambda: self._task(goals, limit)
        uid=secrets.token_hex(12)
        if mode=='chat':
            self.store.query("INSERT INTO turns(thread,id,prompt,reply,status) VALUES(?,?,?,'','writing')",key,uid,text)
        self.stop = False
        self.board = None
        self.state = dict(id=uid, status='planning', text=text,
                          mode=mode, sample=mode == 'sample', created=int(time.time()))
        if mode=='chat':
            self.state.update(thread=key,reply='')
        if conversation:
            self.state['conversation']=conversation
            self.store.query("INSERT INTO turns(thread,id,prompt,reply,status) VALUES(?,?,?,'Review this task in Run monitor.','task')",
                             conversation,'task-'+uid,text)
        return self._work(operation)

    def command(self, action, data, conversation=None):
        with self.lock:
            current = self.state
            if action == 'new':
                require(not self.agent_busy and not self.busy and current['status'] not in ('preview', 'review_required'),
                        'Resolve or cancel the current run first.')
                return self._prepare(data,conversation)
            require(current['id'] and current['id'] == data.get('id'))
            if action == 'cancel':
                require(self.busy or current['status'] in ('preview', 'review_required'))
                self.stop = True
                if self.board:
                    self.board.cancel()
                if self.busy:
                    return self.snapshot()
                if current['status'] == 'preview':
                    self.state.update(status='cancelled')
                    self._archive()
                    return self.snapshot()
                token = self.board.progress()['review']['review_sha256']
                return self._work(lambda: self.board.decide(token, accept=False))
            require(not self.busy and self.board is not None)
            token = data.get('token')
            if action == 'start':
                require(current['status'] == 'preview' and token == current['preview']['approval_sha256'])
                deps = current['preview']['scope']['dependencies_review_required']
                require(not deps or data.get('dependencies') is True, 'Review dependencies first.')
                return self._work(lambda: self.board.start(token, dependencies_reviewed=deps))
            require(action == 'decide' and current['status'] == 'review_required')
            review = self.board.progress()['review']
            accept = data.get('accept')
            require(type(accept) is bool and token == review['review_sha256'])
            revision = data.get('revision') if accept else None
            require(not accept or revision == review['body']['change']['revised_plan_sha256'])
            return self._work(lambda: self.board.decide(token, accept=accept, revised_plan_sha256=revision))

    def api(self, action, data):
        if action in ('knowledge','network'):
            from .knowledge import catalog, network
            require(self.store, 'Storage unavailable.')
            try:
                return catalog(self.store, data) if action == 'knowledge' else network(self.store, data.get('key'))
            except (TypeError, KeyError, ValueError, AttributeError):
                raise RequestError('Cannot read this execution. Refresh the graph list.') from None
        if action=='activity':
            with self.lock:
                info=getattr(self,'planning9',None)
                return dict(events=list(info[1]) if info and info[0]==data.get('watch') else [])
        if action=='assist':
            require(self.store,'Storage unavailable.')
            with self.lock:
                require(not self.agent_busy and not self.busy and self.state['status'] not in ('review_required','preview'),
                        'Finish the current operation first.')
                self.agent_busy=True
                self.planning9=(data.get('watch'),[])
            try:
                result=assistant8.prepare(self,data,location,self.planning9[1].append)
            except (ValueError,TypeError,KeyError) as exc:
                raise RequestError(str(exc)[:300]) from None
            finally:
                with self.lock:
                    self.agent_busy=False
            if result['route']=='chat':
                result['state']=self.command('new',dict(mode='chat',text=data['text'],thread=data.get('thread'),stream=True))
            if result['route']=='task':
                result['state']=self.command('new',dict(mode='plan',text=result['goal']),result['thread'])
            return result
        if action=='chats':
            require(self.store,'Chat database unavailable.')
            with self.lock:
                threads=self.store.threads()
                key=data.get('thread') or (threads[0]['id'] if threads else '')
                return dict(threads=threads,thread=key,messages=assistant8.transcript(self.store,key))
        if action=='learning11':
            from .learning11 import dashboard
            require(self.store,'Storage unavailable.')
            return dashboard(self.store)
        if action=='evaluation7':
            from .experience7 import evaluation
            require(self.store,'Storage unavailable.')
            return evaluation(self.store)
        if action=='flows':
            require(self.store,'Storage unavailable.')
            from .adaptive import learning
            records=self.flow.recent()
            return dict(records=records,smtp=bool(mail_settings()),learning=learning(records))
        if action=='stopFlow':
            with self.flow.lock:
                require(self.flow.current and self.flow.current['status']=='running' and
                        self.flow.current['id']==data.get('id'))
                self.flow.cancel.set()
                return dict(stopping=True)
        if action=='runFlow':
            with self.lock:
                require(self.store and not self.agent_busy and not self.busy and
                        self.state['status'] not in ('review_required','preview'),'Finish the active operation first.')
                try:
                    plan=self.flow.approve(data)
                except ValueError as exc:
                    raise RequestError(str(exc)) from None
                self.agent_busy=True
                def work():
                    try:
                        self.flow.run(plan,location,lambda:self.api("files",{}))
                    except Exception:
                        self.storage_error=True
                        plan['status']='interrupted'
                        try:
                            self.flow.save(plan)
                        except Exception:
                            pass
                    finally:
                        with self.lock:
                            self.agent_busy=False
                self.flow.worker=threading.Thread(target=work,daemon=True)
                self.flow.worker.start()
                return dict(id=plan['id'],thread=plan.get('conversation'))
        if action in ('discover','execute','resources','register','planFlow','retryFlow','reviewMail','deliver'):
            require(self.store,'Storage unavailable.')
            if action=='resources':
                return self.agent.index()
            with self.lock:
                require(not self.agent_busy and not self.busy and self.state['status'] not in ('review_required','preview'),
                        'Finish the active operation first.')
                self.agent_busy=True
            try:
                if action=='reviewMail':
                    return review_mail(self.flow,data)
                if action=='deliver':
                    return deliver(self.flow,data)
                if action=='register':
                    return self.agent.register(data)
                if action=='retryFlow':
                    self.flow.pending=None
                    return self.flow.retry(data,self.api('files',{}),location)
                if action=='planFlow':
                    self.flow.pending=None
                    return self.flow.plan(data,self.api('files',{}),location)
                if action=='discover':
                    files=self.api('files',{})
                    if guide9.RECAP.fullmatch(data['goal'].strip()):
                        raise ValueError('Open Chat and ask in the original conversation. For this workspace use Inspect output below.')
                    data=dict(data,strict=True,auto_cases=True)
                    if not data.get('tool') and data['goal'].lower().startswith('research '):
                        data['tool']='research'
                    proposal=self.agent.plan(data,files,location,standalone=True)
                    if proposal['tool']=='research' and not data.get('query') and query_for(data['goal']):
                        auto=self.agent.plan(dict(data,query=query_for(data['goal'])),files,location,standalone=True)
                        auto['options'].sort(key=lambda o:0 if not o['url'] and o['score']>5 else 1 if o['name']=='Wikipedia search' else 2)
                        return auto
                    return proposal
                return self.agent.execute(data.get('token'),location,confirm_recovery=data.get('confirm_recovery'))
            except ValueError as exc:
                raise RequestError(str(exc)[:220]) from None
            except sqlite3.IntegrityError:
                raise RequestError('Resource name already registered.') from None
            finally:
                with self.lock:
                    self.agent_busy=False
        if action == 'state':
            s = self.snapshot()
            stamp = ':'.join((s['id'], s['status'], str(s['busy']).lower(), str(s['cancelling']).lower(),
                              str(len(s['progress']['events'])) if 'progress' in s else ''))
            return {'unchanged': True} if data.get('stamp') == stamp and not (s.get('thread') and s['busy']) else s
        if action == 'history':
            with self.lock:
                try:
                    stored = self.store.list() if self.store else []
                except (OSError, sqlite3.Error, ValueError):
                    stored = []
                    self.storage_error = True
                ids = {r['id'] for r in stored}
                temporary = [{k: r[k] for k in ('id','sample','status','text','created','mode')}
                             for r in self.history if r['id'] not in ids]
                return sorted(temporary + stored, key=lambda r: -r['created'])
        if action == 'archive':
            key = data.get('id')
            require(type(key) is str and re.fullmatch('[a-f0-9]{24}', key), 'Invalid run ID.')
            with self.lock:
                row = next((r for r in self.history if r['id'] == key), None)
                if not row and self.store:
                    row = self.store.load(key)
                require(row, 'This run is unavailable in this workspace.')
                return row
        if action == 'storage':
            return dict(workspace=self.cfg.workspace.name, available=not self.storage_error)
        if action == 'health':
            try:
                status = 'online' if self.cfg.model in OllamaClient(
                    replace(self.cfg, timeout=2)).models() else 'model missing'
            except Exception:
                status = 'offline'
            return dict(model=self.cfg.model, status=status)
        cfg = self.sample if data.get('sample') is True else self.cfg
        require(cfg is not None, 'Start a sample first.')
        if action == 'graph':
            graph = FailureGraph(cfg)
            return dict(summary=graph.summary(), recent=graph.recent(limit=50))
        if action == 'trace':
            return FailureGraph(cfg).trace(data['incident'])
        if action == 'audit':
            return GraphConsolidator(cfg).audit()
        if action=='columns':
            import csv, io
            from .failures import FailureSignal
            name=data.get('name','')
            require(isinstance(name,str) and name.lower().endswith('.csv'),'Choose a CSV file.')
            try:
                text=_read(*location(cfg,name)).decode('utf-8-sig')
                return dict(columns=[x for x in next(csv.reader(io.StringIO(text)),[]) if re.fullmatch(r'[A-Za-z_]\w*',x)][:200])
            except (ValueError,OSError,csv.Error,FailureSignal):
                raise RequestError('Check the CSV header and encoding.') from None
        if action == 'files':
            files = []
            for folder in sorted({v[0] for v in KINDS.values()}):
                directory = cfg.workspace / folder
                if directory.resolve() != directory or not directory.is_dir():
                    continue
                for path in sorted(directory.iterdir()):
                    try:
                        target, limit = location(cfg, path.name)
                        if target == path and path.is_file() and not path.is_symlink():
                            files.append(dict(name=path.name, folder=folder, size=path.stat().st_size))
                    except (ValueError, OSError):
                        continue
            return files
        if action in ('read', 'upload'):
            path, limit = location(cfg, data['name'])
            if action == 'read':
                raw = _read(path, limit)
                if path.suffix.lower()=='.pdf':
                    return dict(text='\n'.join(t for _,t in document(path.name,raw))[:8000],bytes=len(raw))
                return dict(text=input_text(path,raw)[:8000], bytes=len(raw))
            require(cfg is self.cfg, 'Sample files are read-only.')
            raw = base64.b64decode(data['content'], validate=True)
            require(0<len(raw)<=limit,'Check file size.')
            if path.suffix.lower()=='.pdf':
                require(raw.startswith(b'%PDF-'),'Expected PDF data.')
            else:
                decoded=input_text(path,raw)
            if path.suffix == '.json':
                _routing_rules(decoded)
            with self.lock:
                require(not self.agent_busy and not self.busy and self.state['status'] not in ('preview', 'review_required'),
                        'Finish or cancel the current run before importing.')
                try:
                    with path.open('xb') as out:
                        out.write(raw)
                except FileExistsError:
                    raise RequestError('File already exists. Existing files are never replaced.') from None
            return dict(name=path.name)
        return self.command(action, data)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(12)

    def send(self, status, body, mime='application/json'):
        if mime == 'application/json':
            body = json.dumps(body, default=str, allow_nan=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime if mime == 'image/png' else mime + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        return self.headers.get_all('Host') == [self.server.host] and self.headers.get(
            'Sec-Fetch-Site', 'none') in ('same-origin', 'none')

    def do_GET(self):
        if not self.local() or self.path not in ASSETS:
            return self.send(404, {})
        name, mime = ASSETS[self.path]
        content = Path(__file__).with_name(name).read_bytes()
        if self.path == '/':
            content = content.replace(b'__SESSION__', self.server.token.encode())
        self.send(200, content, mime)

    def do_POST(self):
        if (not self.local() or self.headers.get('Origin') != 'http://' + self.server.host
                or self.headers.get('X-Studio') != self.server.token
                or self.headers.get_content_type() != 'application/json'
                or not self.path.startswith('/api/') or self.headers.get('Transfer-Encoding')):
            return self.send(403, {'error': 'Reopen Studio from the terminal URL.'})
        try:
            size = int(self.headers.get('Content-Length', '-1'))
            require(0 < size <= MAX_POST, 'Request too large or missing.')
            data = json.loads(self.rfile.read(size))
            require(type(data) is dict, 'Expected an object.')
            self.send(200, self.server.app.api(self.path[5:], data))
        except RequestError as error:
            self.send(409, dict(error=str(error)))
        except Exception:
            self.send(400, dict(error='Request rejected. Check the file format, scope or local evidence.'))


class Server(ThreadingHTTPServer):
    def __init__(self, app, port=0):
        super().__init__(('127.0.0.1', port), Handler)
        self.host = f'127.0.0.1:{self.server_port}'
        self.token = secrets.token_hex(32)
        self.app = app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    app = Studio(Config.from_env())
    try:
        with Server(app, args.port) as server:
            url = 'http://' + server.host + '/'
            print(f'AutoCurix AI Studio\nOpen in your browser: {url}\nWorkspace  {app.cfg.workspace}\nCtrl+C to stop', flush=True)
            if not args.no_browser:
                def open_ui():
                    try:
                        if webbrowser.open(url, new=2):
                            return
                    except (OSError, webbrowser.Error):
                        pass
                    print(f'Open this address in your browser: {url}', flush=True)
                threading.Timer(.4, open_ui).start()
            server.serve_forever()
    except KeyboardInterrupt:
        print('Stopping after the current call.')
    finally:
        app.close()


if __name__ == '__main__':
    main()
