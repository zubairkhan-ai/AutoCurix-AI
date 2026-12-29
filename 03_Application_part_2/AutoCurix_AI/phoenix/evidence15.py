"""Read-only projections from audited Studio observations and local intervention checks."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from math import sqrt
import csv
import re
from . import recovery12 as old, discovery as d, generalize15 as more


@dataclass(frozen=True)
class Policy:
    retry: bool = True
    vector: bool = True
    graph: bool = True
    diagnosis: bool = True
    adaptive: bool = True
    prevention: bool = True


FULL = Policy()


def similarity(a,b):
    if len(a)!=len(b):
        return 0.
    denom = sqrt(sum(x*x for x in a)*sum(x*x for x in b))
    return sum(x*y for x,y in zip(a,b))/denom if denom else 0.


class Evidence:
    """A source supports at most one edge per context. Never retain source text."""
    def __init__(self, records, policy):
        from .skills13 import portable
        self.policy = policy
        self.edges = defaultdict(Counter)
        self.vectors = defaultdict(list)
        self.support = defaultdict(Counter)
        seen = set()
        for stage, ok in old.observations(records):
            if not ok or stage.get('rejected14') or not stage.get('sha256'):
                continue
            plan = stage['recovery12']
            prefix = ()
            for step in plan.get('trace',[]):
                label = step.get('method')
                if step.get('state')!='candidate' or label not in plan.get('path',[]):
                    continue
                scope = '*' if portable(label) else stage['domain']
                family = step.get('family')
                context = (scope,prefix,family)
                key = (stage['sha256'],context,label)
                if key not in seen:
                    seen.add(key)
                    if policy.graph:
                        self.edges[context][label]+=1
                        # A verified step with a failed omission control also
                        # supports related paths ending at this same predecessor.
                        pair = plan.get('intervention15',{})
                        if pair.get('control')=='same view' and any(
                                item.get('omitted')==label and item.get('required_here') is True
                                for item in pair.get('trials',[])):
                            self.support[scope,prefix[-1:],family][label]+=1
                    values = step.get('layout',[])
                    if policy.vector and family and values and all(
                            type(x) in (int,float) and 0<=x<=1 for x in values):
                        self.vectors[scope,family].append((tuple(values),label))
                prefix += (label,)

    def rank(self,domain,path,group,layout,options):
        from .skills13 import portable
        scores = {}
        for label in options:
            scope = '*' if portable(label) else domain
            votes = self.edges.get((scope,path,group),{})
            hits = votes.get(label,0)
            linked = self.support.get((scope,path[-1:],group),{})
            local = linked.get(label,0)
            sim = max((similarity(layout,x) for x,y in self.vectors.get((scope,group),())
                       if y==label),default=0.)
            # Shrink rare continuations toward vector similarity.
            scores[label] = dict(nearest=round(sim,5),links=hits,omission_support=local,
                                 priority=round(sim+(hits+local)/(2+sum(votes.values())+sum(linked.values())),5))
        return scores


def subtype(raw,job,group,options):
    """Explain current evidence before testing a repair. Never read a benchmark label."""
    if group=='encoding':
        if raw.startswith((b'\xff\xfe\x00\x00',b'\x00\x00\xfe\xff')):
            return 'utf32'
        return 'utf8-repeat' if raw.startswith(b'\xef\xbb\xbf') else 'utf16'
    if group=='separator':
        counts = [m for m,s in old.DELIMITERS.items() if s.encode() in raw.splitlines()[0]]
        return 'delimiter' if len(counts)==1 else 'uncertain table'
    if group=='invoice':
        return 'amount format'
    if group=='python':
        return 'example mismatch'
    if group=='research':
        return 'term mismatch'
    from . import adapters13 as a, skills13 as s, generalize14 as g, repair_ext as ext
    return {more.GRID:'alignment row', more.GUTTER:'line numbers', more.OBJECT:'invoice object',
            s.UNWRAP:'fence',g.FRAME:'export frame',g.TOKEN:'compound delimiter',
            ext.MULTI:'repeated delimiter',ext.ENVELOPE:'envelope',a.SYNTAX:'syntax',
            g.PIVOT:'horizontal invoice',a.FIELDS:'invoice labels',g.CURRENCY:'currency',
            a.DECLARED:'declaration'}.get(options[0],'other')


def impossible(raw,method,group):
    """A separator absent from the entire file cannot split any record."""
    return group=='separator' and method in old.DELIMITERS and old.DELIMITERS[method].encode() not in raw


def intervention(raw,job,adapter,solved):
    """Replay the same plan with each action omitted, using an unchanged acceptance target."""
    from . import skills13 as s, adapters13 as a
    from hashlib import sha256
    path = solved.path
    if len(raw)>65536 or len(path)>8 or job['tool'] not in ('analysis','invoice','research','debug'):
        return dict(scope='withheld',reason='Outside local comparison limits',trials=[])
    def evaluate(omit):
        view = raw
        test = {k:v for k,v in job.items() if k not in ('currency14','method12','path13','expected12')}
        kept = []
        try:
            for i,method in enumerate(path):
                if i==omit:
                    continue
                if method not in s.diagnosis(view,test,adapter)[1]:
                    return 'precondition failed'
                view = s.apply_step(method,view,test,adapter)
                if not view or len(view)>old.LIMIT:
                    return 'transform failed'
                kept.append(method)
            if job['tool']=='research':
                if kept and kept[-1] in a.TERMINAL:
                    adapter.preview(view,test,kept)
                else:
                    if adapter.diagnose(view,test)[0]:
                        return 'missing evidence'
            else:
                adapter.preview(view,test,kept)
            if test.get('currency14')!=job.get('currency14'):
                return 'currency changed'
            return 'same view' if sha256(view).digest()==sha256(solved.raw).digest() else 'another valid view'
        except (ValueError,ArithmeticError,SyntaxError,csv.Error,RecursionError):
            return 'check failed'
    control = evaluate(None)
    if control!='same view':
        return dict(scope='withheld',reason=control,trials=[])
    trials = []
    for index,method in enumerate(path):
        outcome = evaluate(index)
        trials.append(dict(omitted=method,outcome=outcome,
                           required_here=outcome not in ('same view','another valid view')))
    return dict(scope='fixed path, local checks only',control=control,trials=trials)


def excluded_by_structure(raw,method,job):
    """Cheap necessary conditions for chained arithmetic edits, before any search."""
    import ast
    from . import repair_ext as ext, generalize14 as g
    if method==g.AFFINE:
        return len(job['examples'])<6
    if method in (old.CODE,ext.PAIR):
        tree = ast.parse(raw.decode('utf-8-sig'))
        count = sum(isinstance(n,(ast.BinOp,ast.Compare)) for n in ast.walk(tree))
        if method==ext.PAIR:
            return count<2
        return count!=1
    return False
