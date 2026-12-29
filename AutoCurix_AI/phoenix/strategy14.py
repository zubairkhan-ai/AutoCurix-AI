"""Specialist method families. A prediction changes probe order, never acceptance."""
import ast
import re
from . import generalize14 as g, recovery12 as old, repair_ext as ext

SINGLE='Repair one expression'
RELATED='Match related concepts'
SPACE='Read space-grouped amounts'
CODE=(old.CODE,SINGLE,ext.PAIR,g.AFFINE)
RESEARCH=(ext.FOLD,old.SEARCH,RELATED,g.JOIN)
MONEY=(ext.DECIMAL,SPACE,old.MONEY)
GROUPS={'python':CODE,'research':RESEARCH,'invoice':MONEY}


def features(raw, options, job):
    """Bounded structural features. No filenames, raw quotes or expected answers."""
    group=next((k for k,v in GROUPS.items() if v==tuple(options)),None)
    if not group:
        return '',[]
    text=raw.decode('utf-8-sig')
    if group=='python':
        nodes=list(ast.walk(ast.parse(text)))
        counts=[min(1,sum(isinstance(n,t) for n in nodes)/3)
                for t in (ast.BinOp,ast.Compare,ast.If,ast.Constant,ast.Mult,ast.Add,ast.Sub)]
        layout=counts+[min(len(job['examples'])/8,1)]
    elif group=='research':
        terms=old.research_words(job['goal'],job['name'])
        from .adapters13 import LEXICON
        layout=[not text.isascii(),not job['goal'].isascii(),min(len(terms)/4,1),
                bool(terms.intersection(LEXICON)),any(t.endswith('s') for t in terms),
                bool(re.search(r'\w[-\u2010\u2011\u00ad]\w',text)),
                bool(re.search(r'\w+s\b',text)),bool(re.search(r'[^\x00-\x7f]',text[:200]))]
    else:
        cells=[line.partition(': ')[2] for line in text.splitlines()
               if line.partition(': ')[0] in ('Subtotal','Tax','Total')]
        layout=[sum(bool(re.search(pattern,v)) for v in cells)/max(1,len(cells))
                for pattern in (r',\d\d$',r'\.\d\d$',r'\d,\d{3}',r'\d\.\d{3}',
                                r'\d[ \u00a0\u202f]\d',r'^\d+$',r',',r'\.')]
    return group,[round(float(v),4) for v in layout]


def evidence(records):
    """Distinct rejected probes and final failed audits, scoped to exact input layout."""
    from collections import defaultdict
    seen=defaultdict(set)
    for stage,ok in old.observations(records):
        recovery=stage['recovery12']
        digest=stage.get('sha256','')
        if not digest or not recovery.get('path') or 'Input changed' in str(stage.get('error','')):
            continue
        for step in recovery.get('trace',[]):
            family=step.get('family')
            layout=step.get('layout')
            if not family or not isinstance(layout,list) or not all(type(v) in (int,float) for v in layout):
                continue
            key=(stage['domain'],family,tuple(layout),step.get('method'))
            if ok and step.get('state')=='not applicable':
                seen[key,'miss'].add(digest)
            elif step.get('state')=='candidate' and step.get('method') in recovery['path']:
                if ok:
                    seen[key,'pass'].add(digest)
                elif step.get('method')==recovery['path'][-1]:
                    seen[key,'audit'].add(digest)
    return {key:len(v) for key,v in seen.items()}


def penalties(history,domain,family,layout,options):
    result={}
    for method in options:
        key=(domain,family,tuple(layout),method)
        misses,failures,wins=[history.get((key,kind),0) for kind in ('miss','audit','pass')]
        if misses or failures:
            result[method]=dict(misses=misses,failures=failures,verified=wins,
                                demoted=(misses>=4 or failures>=2) and misses+2*failures>wins)
    return result
