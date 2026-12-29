"""Bounded specialist agents. The supervisor owns approvals, dependencies and dispatch."""
import csv
import io
from hashlib import sha256

from . import discovery, learning11, recovery12, skills13
from .experience7 import Recall
from .local_inputs import _read


class Specialist:
    def review(self, stage, child, raw, evidence):
        return 'Review the proposed resource.',False

    def verify(self,s,out):
        return bool(out)


class DataAgent(Specialist):
    def review(self,s,child,raw,evidence):
        if not raw:
            return 'Remote dataset. Header checks wait for approved acquisition.',False
        names=next(csv.reader(io.StringIO(raw.decode('utf-8-sig'))),[])
        if len(names)<2 or len(set(names))!=len(names):
            raise ValueError('Fix missing or duplicate CSV headers.')
        if child:
            target=child['target']
            if target not in names:
                matches=[x for x in names if x.casefold()==target.casefold()]
                if len(matches)!=1:
                    raise ValueError('Specify a unique target. Available columns: '+', '.join(names)[:240])
                return 'Confirm target correction before training.',True
        return 'Local CSV headers checked.',False

    def verify(self,s,out):
        if s['tool']=='analysis':
            return out.get('rows',0)>0 and bool(out.get('columns'))
        return bool(out)


class CodeAgent(Specialist):
    def review(self,s,child,raw,evidence):
        if not raw:
            return 'Review generated or external code and supply tests.',True
        try:
            discovery.inspect_code(raw.decode('utf-8-sig'),s['examples'])
        except (ValueError,SyntaxError,ArithmeticError) as exc:
            return 'Preflight detected '+str(exc)[:120]+'. Review the repair scope.',True
        return ('Local examples passed.' if s['examples'] else 'Syntax only. Add examples for behavior checks.'),not s['examples']

    def verify(self,s,out):
        return out.get('syntax')=='valid' and out.get('examples_passed')==len(s['examples'])


class ResearchAgent(Specialist):
    def review(self,s,child,raw,evidence):
        if raw:
            if not any(line.strip() for _,line in discovery.document(s['options'][0]['name'],raw)):
                raise ValueError('No readable text. Select a text document.')
            return 'Readable text found. Verify the cited passages.',False
        return 'Review the public query and fallback. Prior results cannot establish relevance.',False

    def verify(self,s,out):
        if s['tool']=='report':
            return bool(out.get('report'))
        refs=out.get('references',[])
        return bool(refs) and all(r['quote'].strip() and r['reference'] and r['location'] for r in refs)


class BusinessAgent(Specialist):
    def review(self,s,child,raw,evidence):
        if raw and s['tool']=='invoice':
            from .adaptive import invoice_history
            text='\n'.join(line for _,line in discovery.document(s['options'][0]['name'],raw))
            current=discovery.invoice(text)
            if s['options'][0].get('currency14'):
                current['currency']=s['options'][0]['currency14']
            warning=invoice_history(self.store,current)
            if 'different amounts' in warning:
                raise ValueError(warning)
            return warning or 'Invoice arithmetic verified. Draft only.',bool(warning)
        return 'Draft only. Delivery requires a separate decision.',False

    def verify(self,s,out):
        if s['tool']=='audit':
            return out.get('delivery')=='Not sent'
        return out.get('sent') is False and bool(out.get('body','').strip())


ROLES={'Data science':DataAgent,'Software engineering':CodeAgent,
       'Research':ResearchAgent,'Business automation':BusinessAgent}


def advise(flow,plan,location):
    records=list(learning11.history(flow.store))
    review_rows=records
    if plan.get('skills13'):
        from .agent_review import history
        review_rows=history(flow.store,records,negatives=True)
    memory=Recall(flow.store,flow.cfg,plan['intelligence'])
    for s in plan['stages']:
        agent=ROLES[s['domain']]()
        agent.store=flow.store
        s['agent']=type(agent).__name__
        s['handoff']=[plan['stages'][i-1]['agent'] for i in s['after']]
        if 'reuse' in s and s['tool']=='analysis':
            # Keep an already approved target when another branch failed.
            for t in plan['stages']:
                if t['tool']=='train' and t['after'][0]==s['id'] and t.get('previous')=='checked':
                    import json
                    row=flow.store.query('SELECT record FROM workflows WHERE id=?',plan['retry_of'])
                    prior=json.loads(row[0][0])['stages'][t['id']-1]
                    if prior.get('target')!=t['target']:
                        t.update(change=prior.get('change'),target=prior['target'],label=prior['label'])
        if not s.get('options'):
            continue
        learning11.prepare(s,records,bool(plan.get('retry_of')))
        method,matches=memory.find(s)
        options=s['options']
        if s['tool']=='research' and options[0]['name'] in ('Wikipedia search','Crossref'):
            # Follow the newest matching provider outcome only when a successful fallback exists.
            for hit in matches[:1]:
                if hit['state']=='checked' and options[0]['name'] in hit['failed']:
                    options.sort(key=lambda x:x['name']!=hit['source'])
        first=options[0]
        advice=dict(method=method,matches=matches,source=first['name'],confidence='standard')
        s['advice']=advice
        child=next((t for t in plan['stages'] if t['tool']=='train' and t['after'][0]==s['id']),None)
        try:
            raw=None
            if first['digest']:
                raw=_read(*location(flow.cfg,first['name']))
                if sha256(raw).hexdigest()!=first['digest']:
                    raise ValueError('Resource changed during planning.')
            if plan.get('enhanced'):
                engine=skills13 if plan.get('skills13') else recovery12
                raw=engine.prepare(s,raw,review_rows,child is not None)
            message,confirm=agent.review(s,child,raw,matches)
            if child and confirm:
                names=next(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
                requested=child['target']
                new=next(x for x in names if x.casefold()==requested.casefold())
                child.update(change=dict(field='target',before=requested,after=new),target=new,
                             label='Train and verify '+child['kind']+' · target '+new)
                s['pinned']=True
            advice['message']=message
            if confirm or (matches and matches[0]['state']=='failed') or (
                    len(options)>1 and first.get('score')==options[1].get('score') and not first['url']):
                advice['confidence']='confirm'
        except Exception as exc:
            advice.update(confidence='clarify',message=str(exc)[:260] if isinstance(exc,ValueError)
                          else 'Unreadable input. Check the file and rebuild.')
        learning11.advise(s,records)
        if plan.get('enhanced'):
            recovery12.explain(s)
    plan['needs_review']=any(s.get('change') or s.get('advice',{}).get('confidence')=='confirm'
                             for s in plan['stages'])


def validate(plan,request):
    discovery.check(not plan['needs_review'] or request.get('confirm_risk') is True,
                    'Confirm the flagged decisions before running.')
    for s in plan['stages']:
        if not s.get('advice'):
            continue
        indexes=request.get('choices',{}).get(str(s['id']),[])
        if not indexes or not isinstance(indexes,list):
            raise ValueError('Select a source.')
        if indexes[0]==0:
            discovery.check(s['advice']['confidence']!='clarify',s['advice']['message'])
        else:
            discovery.check(not s.get('pinned'),'Name the new dataset in the goal and rebuild.')
            discovery.check(request.get('confirm_risk') is True,'Review the alternative source.')
            s['advice']['message']='Alternative selected. Checks deferred until execution.'
            s['advice']['confidence']='confirm'


def verify(stage):
    agent=ROLES[stage['domain']]()
    discovery.check(agent.verify(stage,stage['output']),'Specialist rejected the returned evidence.')
    stage['verified_by']=type(agent).__name__
