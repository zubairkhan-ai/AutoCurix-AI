"""Read-only graph projections over Studio's three execution journals."""
import json
from contextlib import closing
from urllib.parse import urlsplit

from .workflows import DOMAINS

TABLES = {
    'workflow': ('workflows', 'id', 'record'),
    'agent': ('jobs', 'seq', 'report'),
    'task': ('runs', 'id', 'snapshot'),
}


def domain(value):
    label = value.replace('_', ' ').lower()
    return 'Research assistant' if label == 'research' else label.capitalize()


def describe(kind, key, r):
    if kind == 'workflow':
        labels = [s['domain'] for s in r['stages']]
    elif kind == 'agent':
        labels = [DOMAINS.get(r['tool'], 'Other')]
    else:
        labels = [d for g in r.get('progress', {}).get('goals', []) for d in g['domains']]
    return dict(key=f'{kind}:{key}', kind=kind, created=r['created'],
                goal=r.get('goal') or r.get('text') or 'Untitled',
                status=r['status'], domains=sorted({domain(d) for d in labels}))


def catalog(store, filters):
    """Stream records individually. Only return one page of matching metadata."""
    offset = filters.get('offset', 0)
    if type(offset) is not int or offset < 0:
        raise ValueError('Invalid offset')
    query = str(filters.get('search', '')).casefold().strip()
    rows, skipped = [], 0
    with closing(store.connect()) as db:
        db.execute('BEGIN')
        for kind, (table, identity, column) in TABLES.items():
            if filters.get('kind') and filters['kind'] != kind:
                continue
            for key, payload in db.execute(f'SELECT {identity},{column} FROM {table} ORDER BY rowid DESC'):
                try:
                    r = json.loads(payload)
                    if kind == 'agent' and r.get('parent_workflow'):
                        continue
                    item = describe(kind, key, r)
                    if filters.get('domain') and filters['domain'] not in item['domains']:
                        continue
                    if filters.get('status') and filters['status'] != item['status']:
                        continue
                    if query in item['goal'].casefold():
                        rows.append(item)
                except (ValueError, KeyError, TypeError, AttributeError):
                    skipped += 1
    rows.sort(key=lambda x: -x['created'])
    return dict(records=rows[offset:offset+40], total=len(rows), skipped=skipped)


def public_ref(url):
    try:
        parsed = urlsplit(url)
        if parsed.scheme == 'https' and parsed.hostname and not parsed.username:
            return 'https://' + parsed.hostname + parsed.path
    except ValueError:
        pass
    return ''


class Graph:
    def __init__(self, item):
        self.nodes, self.edges = [], []
        self.item = item
        self.add('Goal', item['goal'], status=item['status'])

    def add(self, kind, label, parents=(), relation='contains', status='', **details):
        key = len(self.nodes)
        self.nodes.append(dict(id=key, kind=kind, label=str(label), status=status,
                               details={k:v for k,v in details.items() if v}))
        for p in parents:
            self.edges.append(dict(source=p, target=key, relation=relation))
        return key

    def stages(self, stages):
        ends = {}
        for s in stages:
            deps = [ends[i] for i in s.get('after', [])]
            step = self.add(domain(s['domain']), s['label'], deps or [0],
                            'requires prior result' if deps else 'plans', s['status'], tool=s['tool'],stage=s['id'],agent=s.get('agent'),handoff=s.get('handoff'),verified_by=s.get('verified_by'))
            last = step
            if s.get('previous'):
                last=self.add('Recovery plan', 'Earlier state: '+s['previous'], [last], 'replanned',
                              change=s.get('change'))
            if s.get('reused_from'):
                last=self.add('Saved evidence',s['name'],[last],'rechecked digest',s['status'],
                              workflow=s['reused_from'],sha256=s['sha256'])
            for i, a in enumerate(s.get('attempts', [])):
                source = s['sources'][i] if i < len(s.get('sources', [])) else {}
                last = self.add('Fallback' if i else 'Resource', a['name'], [last],
                                'retried with' if i else 'attempted', a['status'],
                                source=public_ref(source.get('url','')), events=a.get('events'),
                                error=a.get('error'), prior=source.get('memory'))
            out = s.get('output') or {}
            ends[s['id']] = self.add('Outcome', s['status'], [last], 'result', s['status'],
                                      sha256=s.get('sha256'), error=s.get('error'),
                                      checks={k:out[k] for k in ('rows','examples_passed','accuracy','draft','macro_f1')
                                              if k in out})
            for ref in out.get('references', []):
                self.add('Reference', ref['location'], [ends[s['id']]], 'cites',
                         source=public_ref(ref['reference']) or ref['reference'].split('?')[0])

            if s.get('advice'):
                advice=s['advice']
                self.add('Decision',advice['confidence'],[step],'assessed',
                         reason=advice['message'],method=advice['method'],change=s.get('change'))
                for match in advice['matches']:
                    self.add('Experience',match['source'] or match['tool'],[step],'recalled',match['state'],
                             workflow=match['workflow'],stage=match['stage'],score=match['score'],path=match['path'])

    def task(self, r):
        progress = r.get('progress') or {}
        scope = (r.get('preview') or {}).get('scope') or {}
        goals = {g['id']:g for g in progress.get('goals', [])}
        specs = {g['id']:g for g in scope.get('goals', [])}
        ends = {}
        for key in scope.get('order') or goals:
            g, spec = goals.get(key, {}), specs.get(key, {})
            deps = [ends[i] for i in spec.get('after', []) if i in ends]
            last = self.add(' / '.join(map(domain,g.get('domains', []))) or 'Task',
                            spec.get('objective',key), deps or [0], 'depends on' if deps else 'plans')
            for step in scope.get('plans', {}).get(key, {}).get('steps', []):
                args = step.get('arguments', {})
                filename = args.get('file_name') or args.get('filename')
                if filename:
                    self.add('Resource', filename, [last], 'planned input')
            calls = (r.get('results') or {}).get(key, {}).get('steps', [])
            events = [e['event'] for e in progress.get('events',[]) if e.get('goal')==key]
            repaired = False
            for call in calls:
                if repaired and 'revision_approved' in events:
                    last = self.add('Review', 'Revision approved', [last], 'reviewed')
                last = self.add('Tool', call['tool'], [last], 'called', call['status'])
                repaired = call['status'] == 'failed'
            ends[key] = self.add('Outcome', g.get('reason') or g.get('status', 'Unknown'),
                                 [last], 'result', g.get('status',''), proofs=g.get('proofs'),
                                 timeline=[e['event'] for e in progress.get('events',[]) if e.get('goal')==key])
        if not ends:
            self.add('Outcome', r['status'], [0], 'recorded', r['status'])


def network(store, selected):
    kind, _, key = str(selected).partition(':')
    if kind not in TABLES or not key:
        raise ValueError('Invalid graph selection')
    table, identity, column = TABLES[kind]
    row = store.query(f'SELECT {column} FROM {table} WHERE {identity}=?', key)
    if not row:
        raise ValueError('Unknown execution')
    r = json.loads(row[0][0])
    graph = Graph(describe(kind, key, r))
    if kind == 'task':
        graph.task(r)
    elif kind == 'workflow':
        graph.stages(r['stages'])
    else:
        graph.stages([dict(r, id=1, label=r['tool'], domain=DOMAINS.get(r['tool'],'Other'),
                           attempts=[r], sources=[r])])
    return dict(item=graph.item, nodes=graph.nodes, edges=graph.edges)
