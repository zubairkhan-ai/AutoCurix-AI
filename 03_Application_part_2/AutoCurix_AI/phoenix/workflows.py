"""Bounded planner for Studio. Only reviewed, server-held proposals can run."""
from copy import deepcopy
from email.message import EmailMessage
from hashlib import sha256
import json
import re
import secrets
import threading
import time
from urllib.parse import urlencode

from . import discovery, adaptive, team7, studio10, recovery12, learning11, evidence11
from .discovery import Agent, TOOLS, check, inspect_code
from .llm import OllamaClient
from .local_inputs import _read

DOMAINS={'analysis':'Data science','debug':'Software engineering','generate':'Software engineering',
         'research':'Research','invoice':'Business automation','email':'Business automation',
         'brief':'Business automation','train':'Data science','test':'Software engineering',
         'report':'Research','audit':'Business automation','summary':'Data science'}
FILE=re.compile(r'(?<![\w.-])[\w-][\w.-]*\.(?:csv|py|html|md|txt|pdf)\b',re.I)
SPLIT=re.compile(r'(?i)(\s*;\s*|\n+|\s+(?:and\s+)?then\s+|\s+and\s+(?=(?:research|analyze|analyse|debug|generate|(?:check|verify|validate) invoice|draft|prepare|write python|profile|investigate|fix python)\b))')


def query_for(goal):
    if FILE.search(goal) or re.search(r'[@:/\\]|\d{6}',goal):
        return ''
    return re.sub(r'(?i)^(?:please\s+)?(?:research|look up|search(?: for)?|find papers on|investigate)\s+',
                  '',goal.strip()).strip(' .?')[:150]


def intent(text):
    if re.match(r'(?i)^research\s+',text):
        return 'research'
    if re.match(r'(?i)^(?:debug|fix python)\s+',text):
        return 'debug'
    if re.match(r'(?i)^draft an email from ',text):
        return 'email'

    if re.search(r'\b(?:draft|prepare|write|compose|create)\b.*\b(?:summary|results?|findings|recap|them|it)\b.*|^email (?:the )?(?:results?|summary|findings)',text,re.I) and re.search(r'e-?mail',text,re.I) and not FILE.search(text):
        return 'brief'
    if re.search(r'\b(?:train|classifier|regress(?:or|ion)|analyse|profile|analyze)\b',text,re.I):
        return 'analysis'
    if re.search(r'(?i)^(?:investigate|look up|find papers on)\b',text):
        return 'research'
    return next((k for k,v in TOOLS.items() if re.search(v[2],text,re.I)),None)


def decompose(goal,cfg,use_model):
    # A model may only partition actual input. It cannot invent URLs or recipients.
    if use_model:
        schema={'type':'object','required':['steps'],'properties':{'steps':{'type':'array',
                'items':{'type':'object','required':['text','tool','after'],'properties':{
                'text':{'type':'string'},'tool':{'enum':[*TOOLS,'brief']},
                'after':{'type':'array','items':{'type':'integer'}}}}}}}
        prompt=('Partition the entire input into ordered verbatim spans. Include conjunctions in spans. '
                'Each step has text, tool and after (earlier 1-based step numbers). Use brief only for '
                'an email from earlier results. Use analysis for CSV or model training. '
                'Use [] for independent steps. Unsupported input returns no steps. Input '+json.dumps(goal))
        rows=json.loads(OllamaClient(cfg).generate(prompt,schema))['steps']
        normalize=lambda t: ' '.join(t.split())
        check(normalize(' '.join(r['text'].strip() for r in rows))==normalize(goal),
              'Model changed the request. Switch to local planning or specify one goal per line.')
    else:
        chunks=SPLIT.split(goal)
        rows=[]
        for index in range(0,len(chunks),2):
            part=chunks[index].strip()
            if not part:
                continue
            after=[len(rows)] if rows and 'then' in chunks[index-1].lower() else []
            if rows and re.match(r'(?i)^then\s+',part):
                after=[len(rows)]
            part=re.sub(r'(?i)^then\s+','',part)
            kind=intent(part)
            if rows and rows[-1]['tool']=='invoice' and 'and' in chunks[index-1].lower() and re.fullmatch(
                    r'(?i)(?:draft|write|prepare|compose) (?:an? |the )?(?:client )?e-?mail[.!]?',part):
                # Verification already includes the invoice-specific unsent draft.
                continue
            if rows and re.match(r'(?i)^(?:train|test|verify|build (?:a )?classifier)\b',part) and not FILE.search(part) and rows[-1]['tool'] in ('analysis','generate','debug'):
                rows[-1]['text']+=' then '+part
                continue
            if rows and re.match(r'(?i)^(?:draft|write|prepare|compose|email)\b',part) and re.search('e-?mail',part,re.I) and not FILE.search(part):
                kind='brief'
            if kind=='brief':
                after=list(range(1,len(rows)+1))
            rows.append(dict(text=part,tool=kind,after=after))
    check(1<=len(rows)<=8,'Provide one to eight supported goals.')
    for i,row in enumerate(rows):
        check(row['text'].strip() and row['tool'] in (*TOOLS,'brief'),
              'Unrecognized goal. Specify the operation and resource or use model planning.')
        check(type(row['after']) is list and all(type(n) is int and 1<=n<=i for n in row['after']),
              'Dependencies must point to earlier goals.')
        check(row['tool']!='brief' or row['after'],'An email summary requires earlier results.')
    return studio10.consolidate(rows)


def train(cfg,source,target,kind,location):
    from .domains import build_coordinator,preview_tasks
    from .goals import GoalSession,RunBudget
    name=source['name']
    check(sha256(_read(*location(cfg,name))).hexdigest()==source['sha256'],'Dataset changed after analysis.')
    action='train_'+kind
    text=f'Train a {kind} on {name} with target {target}'
    plan=preview_tasks(build_coordinator(cfg),text,[dict(source=text,capability=action,
                       arguments=dict(file_name=name,target=target))]).get('plan')
    check(plan,'Training contract rejected these arguments.')
    board=GoalSession(cfg,[dict(id='model',objective=text,after=[])],plans={'model':plan},budget=RunBudget(1,900))
    result=board.start(board.preview()['approval_sha256'],dependencies_reviewed=True)
    check(result['status']=='verified','Model did not verify. Check target spelling, classes and row count in Task mode.')
    check(sha256(_read(*location(cfg,name))).hexdigest()==source['sha256'],'Dataset changed during training.')
    return board.results()['model']['runs'][-1]['steps'][-1]['outcome']['result']



def verify_output(stage,deps):
    tool=stage['tool']
    out=deps[0]['output']
    if tool=='summary':
        check(out['rows']>0 and all(0<=c['missing']<=out['rows'] for c in out['columns']),'Invalid profile.')
        totals=dict(rows=out['rows'],features=len(out['columns']),missing=sum(c['missing'] for c in out['columns']))
        if stage.get('profile_report'):
            lines=['Data quality report · '+deps[0]['name'],
                   f"{totals['rows']} rows, {totals['features']} columns, {totals['missing']} missing cells."]
            for col in out['columns']:
                line=f"{col['column']} · {col['missing']} missing · {col['numeric']} numeric"
                if col.get('numeric_mean') is not None:
                    line+=f" · mean {col['numeric_mean']}"
                lines.append(line)
            totals['report']='\n'.join(lines)
        return totals
    if tool=='test':
        verified=inspect_code(out['code'],stage['examples'])
        return dict(syntax=verified['syntax'],examples_passed=verified['examples_passed'],
                    verification14=verified['verification14'],
                    sha256=sha256(out['code'].encode()).hexdigest())
    if tool=='report':
        refs=out['references']
        check(refs and all(r['reference'] and r['quote'].strip() and r['location'] for r in refs),'Incomplete references.')
        if stage.get('agent'):
            return evidence11.synthesis(refs,deps[0].get('goal',''))
        return dict(report='\n\n'.join(f"[{i}] {r['quote']}\n{r['reference']} · {r['location']}"
                                        for i,r in enumerate(refs,1)))
    if tool=='audit':
        check(out['sent'] is False and out['body'].strip() and 'X-Unsent: 1' in out['draft'],'Invalid draft.')
        if out.get('warning'):
            check('different amounts' not in out['warning'],out['warning'])
        return dict(subject=out['subject'],fields=out['fields'],
                    review=evidence11.invoice_review(out['fields'],out.get('warning')),delivery='Not sent',warning=out.get('warning',''))
    raise ValueError('Unknown verification step.')


class Workflow:
    def __init__(self,cfg,store):
        self.cfg,self.store=cfg,store
        self.lock=threading.RLock()
        self.pending=None
        self.mail=None
        self.cancel=threading.Event()
        self.current=None
        self.worker=None
        if store:
            store.query('CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY,status TEXT)')
            store.query('CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY, record TEXT NOT NULL)')
            for key,record in store.query("SELECT id,record FROM workflows WHERE record LIKE '%\"status\": \"running\"%'"):
                data=json.loads(record)
                if data.pop('preparing',False):
                    self.save(data)
                if data['status']=='running':
                    data['status']='interrupted'
                    self.save(data)

    def save(self,data):
        from contextlib import closing
        with closing(self.store.connect()) as db, db:
            db.execute('INSERT OR REPLACE INTO workflows(id,record) VALUES(?,?)',(data['id'],json.dumps(data)))
            if data.get('conversation'):
                db.execute("INSERT OR IGNORE INTO turns(thread,id,prompt,reply,status) VALUES(?,?,?,'','workflow')",
                           (data['conversation'],'flow-'+data['id'],data['user_text']))
        with self.lock:
            self.current=deepcopy(data)

    def recent(self):
        return [json.loads(x[0]) for x in self.store.query('SELECT record FROM workflows ORDER BY rowid DESC LIMIT 12')]

    def retry(self, data, files, location):
        row=self.store.query('SELECT record FROM workflows WHERE id=?',data.get('id'))
        check(row,'Workflow unavailable.')
        old=json.loads(row[0][0])
        check(old['status'] in ('failed','partial','interrupted'),'Choose a failed or partial workflow.')
        check('rows' in old,'Use goal again for pre-upgrade plans.')
        return self.plan(dict(goal=old['goal'],examples=old['examples'],query=old['query'],
                              skills13=data.get('skills13',old.get('skills13',False)) is True,
                              enhanced=data.get('enhanced',old.get('enhanced',False)) is True,auto_cases=old.get('auto_cases',False),repair_once=old.get('repair_once',False),intelligence=old.get('intelligence')),files,location,old)

    def plan(self,d,files,location,old=None):
        goal=d['goal'].strip()
        check(0<len(goal)<=1800,'Describe your goal.')
        use_model=d.get('model') is True
        rows=deepcopy(old['rows']) if old else decompose(goal,self.cfg,use_model)
        stages=[]
        ends=[]
        def add(tool,label,after,**fields):
            n=len(stages)+1
            stages.append(dict(id=n,tool=tool,domain=DOMAINS[tool],label=label,after=after,**fields))
            return n
        for row in rows:
            text,tool=row['text'],row['tool']
            after=[ends[n-1] for n in row['after']]
            if tool=='brief':
                ends.append(add(tool,'Prepare unsent email from checked results',after,goal=text))
                continue
            agent=Agent(self.cfg,self.store)
            query=(d.get('query','').strip() or query_for(text)) if tool=='research' else ''
            plan=agent.plan(dict(goal=text,tool=tool,query=query,examples=d.get('examples',''),auto_cases=d.get('auto_cases',False),strict=d.get('auto_cases',False)),files,location)
            allowed=[]
            names=FILE.findall(text)
            for opt in plan['options']:
                if names and opt['name'].lower() not in [x.lower() for x in names]:
                    continue
                job,digest,_=agent.pending[opt['token']]
                if tool in ('generate','debug'):
                    job['repair_once']=d.get('repair_once') is True
                allowed.append(dict(job,digest=digest))
            if query and not names:
                allowed.append(dict(name='Crossref',tool=tool,goal=text,examples=[],memory='new',digest='',
                  url='https://api.crossref.org/works?'+urlencode({'query.bibliographic':query,'rows':5})))
                # Use only actual attempts with the same goal and approved URL.
                prior = {}
                for record in self.recent():
                    for past in record['stages']:
                        if past.get('goal') == text and past['tool'] == tool:
                            for resource, attempt in zip(past.get('sources', []), past.get('attempts', [])):
                                prior.setdefault((resource['name'],resource['url']),attempt['status'])
                for option in allowed:
                    key = option['name'], option['url']
                    if key in prior and option['name'] in ('Wikipedia search','Crossref'):
                        option['memory'] = prior[key]
                def rank(x):
                    local=not x['url']
                    related=x.get('score',0)>5
                    if local and related:
                        return (0,0,0)
                    if x['name'] in ('Wikipedia search','Crossref'):
                        return (1, {'checked':0,'new':1,'failed':2}.get(x.get('memory'),1),
                                int(x['name']=='Crossref'))
                    return (2,0,0)
                allowed.sort(key=rank)
            check(allowed,'No matching input for '+text+'. Import a compatible file or register its public HTTPS URL.')
            if tool in ('generate','debug') and d.get('auto_cases'):
                allowed=[o for o in allowed if o['examples']==allowed[0]['examples']]
            base=add(tool,plan['action'],after,goal=text,options=allowed,examples=allowed[0]['examples'])
            if tool=='analysis' and re.search(r'(?i)\bprofile report\b',text):
                stages[-1]['label']='Profile CSV for a data quality report'
            if allowed[0].get('generated_cases'):
                stages[-1]['generated_cases']=True
            if tool=='analysis':
                if re.search(r'(?i)\bprofile report\b',text):
                    last=add('summary','Verify profile and generate data quality report',[base],profile_report=True)
                else:
                    last=add('summary','Verify profile and summarize missing values',[base])
                if re.search(r'(?i)\b(train|classifier|regression|regressor)\b',text):
                    target=re.search(r'(?i)\btarget\s*(?:=|:|is)?\s*([A-Za-z_]\w*)',text)
                    check(target,'Specify a target column for training.')
                    kind='regressor' if re.search('regress',text,re.I) else 'classifier'
                    last=add('train','Train and verify '+kind+' · target '+target[1],[base,last],
                             kind=kind,target=target[1])
            elif tool in ('debug','generate'):
                last=add('test','Validate syntax and '+str(len(allowed[0]['examples']))+' arithmetic examples'
                         if allowed[0]['examples'] else 'Validate syntax only · behavior untested',
                         [base],examples=allowed[0]['examples'])
            elif tool=='research':
                last=add('report','Compile numbered references and verify source links',[base])
            else:
                last=add('audit','Check draft and package for review',[base])
            ends.append(last)
        plan=dict(goal=goal,planner='Ollama' if use_model else 'Local',stages=stages,token=secrets.token_hex(24))
        plan.update(rows=rows,examples=d.get('examples',''),query=d.get('query',''),
                    repair_once=d.get('repair_once') is True)
        if d.get('auto_cases'):
            plan['auto_cases']=True
        if old:
            plan['planner']='Recovery'
            adaptive.prepare_retry(old,plan)
            adaptive.target_revision(old,plan)
        if d.get('intelligence') in ('concepts','vectors'):
            plan['intelligence']=d['intelligence']
            if d.get('enhanced') is True:
                plan['enhanced']=True
                if d.get('skills13') is True:
                    plan['skills13']=True
            team7.advise(self,plan,location)
            if old:
                studio10.revise(plan,old)
                if plan.get('enhanced'):
                    for stage,prior in zip(stages,old['stages']):
                        recovery12.retry_guard(stage,prior)
        self.pending=(deepcopy(plan),time.monotonic()+300)
        return plan

    def approve(self,d):
        check(self.pending,'Create a fresh plan.')
        plan,deadline=deepcopy(self.pending)
        check(d.get('token')==plan['token'] and d.get('approve') is True and time.monotonic()<deadline,
              'Confirm the current plan within five minutes.')
        choices=d.get('choices',{})
        check(isinstance(choices,dict),'Invalid choices.')
        if plan.get('intelligence'):
            team7.validate(plan,d)
        for stage in plan['stages']:
            if 'reuse' in stage:
                stage['sources']=[stage['reuse']['source']]
            if 'options' not in stage:
                continue
            indexes=choices.get(str(stage['id']))
            options=stage.pop('options')
            check(type(indexes) is list and 1<=len(indexes)<=2 and all(type(i) is int and 0<=i<len(options) for i in indexes)
                  and len(set(indexes))==len(indexes),'Select a source for every step.')
            check(len(indexes)==1 or stage['tool']=='research','Fallback requires a research step.')
            stage['sources']=[options[i] for i in indexes]
            if 'recovery12' in stage and indexes[0]!=0:
                stage.pop('recovery12')
                for src in stage['sources']:
                    src.pop('path13',None)
                    src.pop('method12',None)
                    src.pop('expected12',None)
            if 'memory11' in stage and indexes[0]!=0:
                stage['memory11'].update(changed=False,override=True)
        self.pending=None
        self.cancel.clear()
        plan.pop('token')
        for s in plan['stages']:
            s['status']='waiting'
        plan.update(id=secrets.token_hex(12),created=int(time.time()),status='running')
        self.save(plan)
        return plan

    def perform(self,stage,deps,location):
        tool=stage['tool']
        if 'sources' in stage:
            attempts=stage['attempts']=[]
            for source in stage['sources']:
                if self.cancel.is_set():
                    break
                if source['name']=='Crossref':
                    try:
                        raw=discovery.fetch(source['url'])
                        items=json.loads(raw).get('message',{}).get('items',[])
                        refs=[]
                        for item in items:
                            if not isinstance(item,dict):
                                continue
                            doi=item.get('DOI')
                            titles=item.get('title')
                            if (isinstance(doi,str) and doi.startswith('10.') and '/' in doi
                                    and isinstance(titles,list) and titles and isinstance(titles[0],str)
                                    and titles[0].strip()):
                                refs.append(dict(reference='https://doi.org/'+doi,
                                                 location='Crossref title',quote=titles[0].strip()))
                        check(refs,'Crossref returned no titles with a DOI. Try a shorter query.')
                        result=dict(name='Crossref',status='checked',sha256=sha256(raw).hexdigest(),output=adaptive.rank_references(refs,source['url']))
                    except Exception as exc:
                        result=dict(name='Crossref',status='failed',error=discovery.source_error(exc))
                else:
                    child=Agent(self.cfg,self.store)
                    job=dict(source,parent_workflow=stage['parent_workflow'])
                    digest=job.pop('digest')
                    child.pending['approved']=(job,digest,time.monotonic()+60)
                    result=child.execute('approved',location)
                if result.get('rejected14'):
                    stage.update(rejected14=True,sha256=result.get('sha256'))
                attempts.append({k:result.get(k) for k in ('name','status','events','error')})
                if result['status']=='checked':
                    if len(attempts)>1:
                        stage.pop('recovery12',None)
                    stage.update(name=result['name'],sha256=result.get('sha256'))
                    return result['output']
            raise ValueError(attempts[-1]['error'] if attempts else 'Cancelled')
        if tool=='train':
            return train(self.cfg,deps[0],stage['target'],stage['kind'],location)
        if tool in ('summary','test','report','audit'):
            return verify_output(stage,deps)
        if tool=='brief':
            msg=EmailMessage()
            msg['Subject']='Workflow results'
            msg['X-Unsent']='1'
            lines=['Hello,','Here are the checked outputs for review.']
            for dep in deps:
                lines.append(dep['domain']+' · step '+str(dep['id'])+'\n'+studio10.describe(dep))
            lines.append('Please review the findings before acting on them.')
            msg.set_content('\n\n'.join(lines))
            return dict(draft=msg.as_string(),sent=False,body=msg.get_content())
        raise ValueError('Unsupported action.')

    def run(self,plan,location,files=None):
        started=time.monotonic()
        deadline=started+900
        for stage in plan['stages']:
            tick=time.monotonic()
            deps=[plan['stages'][n-1] for n in stage['after']]
            if self.cancel.is_set() or time.monotonic()>deadline:
                stage['status']='cancelled'
            elif any(p['status']!='checked' for p in deps):
                stage.update(status='blocked',error='An earlier check did not pass.')
                if plan.get('enhanced'):
                    recovery12.blockers(stage,deps)
            else:
                stage['status']='running'
                self.save(plan)
                try:
                    stage['parent_workflow']=plan['id']
                    if 'reuse' in stage:
                        stage['output']=adaptive.prior_output(self.store,self.cfg,location,plan,stage)
                    else:
                        stage['output']=self.perform(stage,deps,location)
                    if plan.get('intelligence'):
                        team7.verify(stage)
                    json.dumps(stage['output'],allow_nan=False)
                    stage['status']='checked'
                except Exception as exc:
                    stage.pop('output',None)
                    stage.update(status='failed',error=str(exc)[:260] if isinstance(exc,ValueError) else type(exc).__name__)
                    stage['diagnosis']=learning11.diagnosis(stage)
                    stage['strategy']=stage['diagnosis']['action']
            stage['elapsed_ms']=round((time.monotonic()-tick)*1000)
            self.save(plan)
        states={s['status'] for s in plan['stages']}
        plan['status']='checked' if states=={'checked'} else 'cancelled' if 'cancelled' in states else 'partial' if 'checked' in states else 'failed'
        plan['elapsed_ms']=round((time.monotonic()-started)*1000)
        plan['report_text']=studio10.report(plan)
        prepare=bool(plan.get('intelligence') and plan['status'] in ('partial','failed') and files and not self.cancel.is_set())
        if prepare:
            plan['preparing']=True
        self.save(plan)
        if prepare:
            # Construct a complete, read-only revision without executing it. Never persist a grant.
            try:
                proposal=self.retry(dict(id=plan['id']),files(),location)
                plan['proposal']=dict(reused=proposal['reused'],steps=[
                    dict(id=t['id'],action='reuse' if t.get('reuse') else 'recheck',
                         label=t['label'],change=t.get('change'),
                         source=(t.get('options') or [{}])[0].get('name'),
                         message=t.get('advice',{}).get('message')) for t in proposal['stages']])
            except Exception as exc:
                plan['proposal']=dict(error=str(exc)[:220] if isinstance(exc,ValueError)
                                      else 'Review available inputs and build a fresh plan.')
            finally:
                self.pending=None
                plan.pop("preparing",None)
            self.save(plan)


def mail_settings():
    import os
    values={k:os.getenv('AUTOCURIX_SMTP_'+k,'') for k in ('HOST','USER','PASSWORD','FROM','TO')}
    if not all(values.values()):
        return None
    if any(not re.fullmatch(r'[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+',values[k]) for k in ('FROM','TO')):
        return None
    return values


def send_message(config,subject,body):
    import smtplib
    import ssl
    message=EmailMessage()
    message['From']=config['FROM']
    message['To']=config['TO']
    message['Subject']=subject
    message.set_content(body)
    with smtplib.SMTP_SSL(config['HOST'],465,timeout=20,context=ssl.create_default_context()) as server:
        server.login(config['USER'],config['PASSWORD'])
        if server.send_message(message):
            raise ValueError('Recipient refused.')


def review_mail(flow,data):
    config=mail_settings()
    check(config,'Configure the local SMTP environment first.')
    key=data.get('id')
    seq=data.get('stage')
    row=flow.store.query('SELECT record FROM workflows WHERE id=?',key)
    check(row and type(seq) is int and seq>0,'Unknown draft.')
    record=json.loads(row[0][0])
    check(record['status']=='checked' and seq<=len(record['stages']),'Only completed workflows can send.')
    step=record['stages'][seq-1]
    check(step['tool'] in ('invoice','email','brief') and step['status']=='checked','No checked draft.')
    out=step['output']
    delivery=key+'-'+str(seq)
    check(not flow.store.query('SELECT id FROM deliveries WHERE id=?',delivery),'Already attempted. Check your mailbox.')
    proposal=dict(recipient=config['TO'],sender=config['FROM'],subject=out.get('subject','Workflow results'),
                  body=out['body'],token=secrets.token_hex(24))
    check(proposal['body'].strip(),'Empty draft.')
    flow.mail=(delivery,config,deepcopy(proposal),time.monotonic()+120)
    return proposal


def deliver(flow,data):
    check(flow.mail,'Review the message first.')
    key,config,proposal,deadline=flow.mail
    check(data.get('approve') is True and data.get('token')==proposal['token'] and
          deadline>time.monotonic() and mail_settings()==config,'Review expired or settings changed.')
    flow.mail=None
    # Claim before dispatch. Never retry an ambiguous network outcome.
    flow.store.query("INSERT INTO deliveries(id,status) VALUES(?,'unknown')",key)
    try:
        send_message(config,proposal['subject'],proposal['body'])
    except Exception:
        raise ValueError('Delivery unconfirmed. Check the mailbox before taking further action.') from None
    flow.store.query("UPDATE deliveries SET status='accepted' WHERE id=?",key)
    return dict(status='accepted')
