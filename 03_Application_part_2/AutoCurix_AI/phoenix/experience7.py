"""Workspace-scoped episodic retrieval. Only goal text goes to optional local embeddings."""
from contextlib import closing
import json
import math
import re

from .llm import OllamaClient
from .adaptive import words

ALIASES = {
    'explore':'profile','exploratory':'profile','profiling':'profile','audit':'check',
    'troubleshoot':'debug','fault':'debug','malfunction':'debug',
    'reimbursement':'refund','reimbursements':'refund','evidence':'research',
    'payment':'invoice','charges':'invoice','reconcile':'check',
    'analyse':'profile','analyze':'profile','analysis':'profile','inspect':'profile',
    'classification':'classifier','predict':'train','build':'train',
    'fix':'debug','repair':'debug','bug':'debug','function':'python',
    'investigate':'research','lookup':'research','search':'research',
    'school':'education','schools':'education','learning':'education',
    'bill':'invoice','verify':'check','validate':'check','compose':'draft',
    'summarize':'profile','dataset':'data','datasets':'data',
    'debugging':'debug','correct':'debug','defect':'debug','errors':'debug',
    'papers':'research','literature':'research','sources':'research',
    'billing':'invoice','receipt':'invoice','mail':'email','refunds':'refund','returns':'refund','return':'refund',
}


def concepts(text):
    text=re.sub(r'\bai\b','artificial intelligence',text.casefold())
    tokens = words(text) | set(re.findall(r'\b(?:research|investigate|search)\b',text))
    return {ALIASES.get(t,t) for t in tokens} - {'csv','py','md','txt','pdf','then'}


def cosine(a,b):
    norm=math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
    return sum(x*y for x,y in zip(a,b))/norm if norm else 0.


def vectorize(cfg, texts):
    response=OllamaClient(cfg)._request('/api/embed',dict(model='nomic-embed-text',input=texts))
    rows=response['embeddings']
    if (not isinstance(rows,list) or len(rows)!=len(texts) or not rows or
            any(not isinstance(v,list) or not v or len(v)!=len(rows[0]) or
                any(type(x) not in (float,int) or not math.isfinite(x) for x in v) for v in rows)):
        raise ValueError('Invalid vectors')
    return rows


def episodes(store):
    # Rebuild the compact projection from the durable journal. No second copy of inputs.
    from .knowledge import Graph, describe
    with closing(store.connect()) as db:
        for key,raw in db.execute('SELECT id,record FROM workflows ORDER BY rowid DESC'):
            try:
                record=json.loads(raw)
                if record['status'] not in ('checked','partial','failed'):
                    continue
                graph=Graph(describe('workflow',key,record))
                graph.stages(record['stages'])
                children={}
                for e in graph.edges:
                    if e['relation']!='requires prior result':
                        children.setdefault(e['source'],[]).append(e['target'])
                for node in graph.nodes:
                    tool=node['details'].get('tool')
                    if not tool:
                        continue
                    stage=record['stages'][node['details']['stage']-1]
                    if not stage.get('goal') or stage.get('reused_from'):
                        continue
                    stack=[node['id']]
                    path=[]
                    while stack:
                        i=stack.pop()
                        n=graph.nodes[i]
                        path.append(n)
                        if n['kind']=='Outcome':
                            break
                        stack.extend(children.get(i,[]))
                    if path[-1]['kind']!='Outcome' or path[-1]['status'] not in ('checked','failed'):
                        continue
                    resources=[n for n in path if n['kind'] in ('Resource','Fallback')]
                    yield dict(workflow=key,stage=stage['id'],tool=tool,goal=stage['goal'],
                               state=path[-1]['status'],source=resources[-1]['label'] if resources else '',
                               failed=[n['label'] for n in resources if n['status']=='failed'],
                               path=[n['kind'] for n in path])
            except (ValueError,KeyError,TypeError,IndexError,AttributeError):
                continue


class Recall:
    def __init__(self,store,cfg,mode):
        self.items=list(episodes(store))
        self.cfg=cfg
        self.mode=mode

    def find(self,step):
        query=step.get('goal','')
        terms=concepts(query)
        candidates=[]
        for item in self.items:
            if item['tool']!=step['tool']:
                continue
            previous=concepts(item['goal'])
            score=len(previous & terms)/math.sqrt(max(1,len(previous)*len(terms)))
            # A resource match can break ties, but cannot make unrelated goals relevant.
            same = bool(item['source'] and any(o['name']==item['source'] and not o.get('url')
                        for o in step.get('options',[])))
            if same and score>=.4:
                score += .2*(1-score)
            candidates.append(dict(item,score=score,same_resource=same))
        candidates.sort(key=lambda x:-x['score'])
        method='Local concepts'
        if self.mode=='vectors' and candidates:
            top=candidates[:24]
            try:
                vectors=vectorize(self.cfg,[query]+[x['goal'] for x in top])
                for row,v in zip(top,vectors[1:]):
                    row['score']=.75*cosine(vectors[0],v)+.25*row['score']
                candidates=sorted(top,key=lambda x:-x['score'])
                method='nomic-embed-text + concepts'
            except (RuntimeError,ValueError,KeyError,TypeError,OSError,ArithmeticError):
                method='Local concepts · embeddings unavailable'
        found=[]
        for item in candidates:
            if item['score']<.55 or len(found)>=3:
                break
            item['score']=round(item['score'],3)
            item.pop('goal')
            found.append(item)
        return method,found


def evaluation(store):
    """Compare actual observed first attempts and retries by domain, without causal claims."""
    totals={}
    with closing(store.connect()) as db:
        for raw, in db.execute('SELECT record FROM workflows'):
            try:
                r=json.loads(raw)
                if r.get('intelligence') not in ('concepts','vectors') or r['status'] not in ('partial','failed','checked'):
                    continue
                for s in r['stages']:
                    counts=totals.setdefault(s['domain'],dict(attempts=0,checked=0,recovered=0,
                                                              reused=0,blocked=0,with_memory=0,retries=0,timed=0,elapsed_ms=0))
                    if s.get('reused_from'):
                        counts['reused']+=1
                    elif s['status']=='blocked':
                        counts['blocked']+=1
                    elif s['status'] in ('checked','failed'):
                        counts['attempts']+=1
                        counts['retries']+=int(s.get('previous')=='failed' or
                            any(a['status']=='failed' for a in s.get('attempts',[])))
                        if 'elapsed_ms' in s:
                            counts['timed']+=1
                            counts['elapsed_ms']+=s['elapsed_ms']
                        counts['with_memory']+=bool(s.get('advice',{}).get('matches'))
                        if s['status']=='checked':
                            counts['checked']+=1
                            counts['recovered']+=int(s.get('previous')=='failed' or
                                                      any(a['status']=='failed' for a in s.get('attempts',[])))
            except (ValueError,TypeError,AttributeError,KeyError):
                continue
    return totals
