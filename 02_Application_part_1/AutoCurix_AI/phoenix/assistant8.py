"""Single entry point for chat, approved tool plans and workflow conversations."""
import json
import re
import secrets

from . import guide9
from .workflows import FILE, SPLIT, intent

TASK = re.compile(r'^(?:check python syntax|inspect (?:python |a )?module|route (?:a )?ticket|'
                  r'list (?:available )?datasets?|search document|run automl|preprocess|generate (?:a )?report)', re.I)
COMMAND = re.compile(r'^(?:analy[sz]e|profile|train|build a classifier|debug|fix python|generate python|'
                     r'write python|research|investigate|look up|find papers on|check invoice|verify invoice|'
                     r'validate invoice|draft|compose|prepare|summari[sz]e|search|create (?:a )?function)\b', re.I)
FOLLOW = re.compile(r'\b(?:the same (?:file|dataset|document|module|invoice)|that (?:file|dataset|document|module|invoice)|it)\b',re.I)
RECAP = guide9.RECAP

def latest(store,thread):
    rows=store.query("""SELECT w.record FROM turns t JOIN workflows w ON t.id='flow-'||w.id
                        WHERE t.thread=? ORDER BY t.seq DESC LIMIT 1""",thread)
    return json.loads(rows[0][0]) if rows else None


def summary(r):
    steps=r['stages']
    done=sum(s['status']=='checked' for s in steps)
    lines=[f"{done} of {len(steps)} steps checked · {r['status']}."]
    for s in steps:
        out=s.get('output') or {}
        tool=s['tool']
        if s['status']=='failed':
            lines.append(s['label']+' failed. '+s.get('error','Review the evidence.'))
        if s['status']!='checked':
            continue
        if tool in ('email','invoice') and any(x['tool']=='brief' and x['status']=='checked' for x in steps):
            continue
        if tool=='summary' and out.get('report'):
            lines.append(out['report'][:1600])
        elif tool=='summary':
            lines.append(f"Profiled {out['rows']} rows and {out['features']} columns. Missing cells: {out['missing']}.")
        elif tool=='train':
            lines.append('Verified training with target '+s['target']+'.')
        elif tool in ('debug','generate') and out.get('code'):
            method=out.get('repair_method','Original source')
            lines.append(method+' · workspace unchanged\n'+out['code'][:700])
        elif tool=='test':
            if not out['examples_passed']:
                lines.append('Syntax only. Behavior was not tested. Describe the expected operation or add examples in Tools.')
                continue
            lines.append(f"Python syntax checked. Arithmetic examples passed: {out['examples_passed']}.")
        elif tool=='report':
            lines.append(out['report'][:1200])
        elif tool in ('invoice','email','brief'):
            lines.append('Unsent draft · '+out.get('subject','Workflow results')+'\n'+out.get('body','')[:600])
        if tool=='audit' and out.get('warning') and any(
                x['id'] in s.get('after',[]) and x.get('output',{}).get('warning')==out['warning']
                for x in steps):
            continue
        if out.get('warning') or out.get('relevance'):
            lines.append(str(out.get('warning') or out['relevance']))
    if any(s['status']=='blocked' for s in steps):
        lines.append('Later steps waited because a required check failed.')
    if r.get('proposal'):
        lines.append('Review the proposed recovery before retrying.')
    return '\n'.join(lines)[:3500]


def resolve(text,prior):
    """Only bind references to unambiguous checked local inputs in the same thread."""
    goal=re.sub(r'^(?:(?:please|now|can you|could you|then)\s+)+','',text,flags=re.I)
    if not COMMAND.match(goal) or FILE.search(goal):
        return goal
    tool=intent(goal)
    if tool=='analysis' and re.match(r'(?i)^(train|build a classifier)',goal) and not FOLLOW.search(goal) and (not prior or re.search(r'(?i)\b(?:on|from|using)\b',goal)):
        return goal
    if not FOLLOW.search(goal) and tool!='analysis':
        return goal
    if not FOLLOW.search(goal) and not re.match(r'(?i)^(train|build a classifier)',goal):
        return goal
    if tool=='research' and not re.search(r'(?i)\b(?:same|that) (?:file|document)\b',goal):
        return goal
    if tool in ('generate','brief') or not tool:
        return goal
    eligible={'analysis':('analysis',),'debug':('debug',),'research':('research',),
              'invoice':('invoice',),'email':('invoice','email','research')}.get(tool,())
    names={s['name'] for s in (prior or {}).get('stages',[]) if s['tool'] in eligible
           and s['status']=='checked' and s.get('name') and FILE.fullmatch(s['name'])
           and all(not src.get('url') for src in s.get('sources',[]))}
    if len(names)!=1:
        if FOLLOW.search(goal) or prior:
            raise ValueError('Name the file explicitly. This thread has no unique matching local input.')
        return goal
    name=names.pop()
    return FOLLOW.sub(name,goal,count=1) if FOLLOW.search(goal) else goal+' on '+name


def prepare(app,data,location,event=lambda _:None):
    text=data.get('text','')
    thread=data.get('thread','')
    if not isinstance(text,str) or not text.strip() or len(text)>12000:
        raise ValueError('Enter a goal or message of up to 12,000 characters.')
    if not isinstance(thread,str) or (thread and (not re.fullmatch('[a-f0-9]{24}',thread) or
            not app.store.query('SELECT 1 FROM turns WHERE thread=? LIMIT 1',thread))):
        raise ValueError('Open an existing conversation or start a new one.')
    text=text.strip()
    prior=latest(app.store,thread) if thread else None
    if thread and RECAP.fullmatch(text) and not data.get('retry'):
        recent=app.store.query("SELECT prompt,reply,status FROM turns WHERE thread=? AND status IN ('workflow','task') ORDER BY seq DESC LIMIT 1",thread)
        if recent and recent[0][2]=='task':
            prompt,reply,_=recent[0]
            app.store.query("INSERT INTO turns(thread,id,prompt,reply,status) VALUES(?,?,?,?,?)",
                            thread,secrets.token_hex(12),text,prompt+'\n'+reply,'recap')
            return dict(route='recap',thread=thread)
    key=thread or secrets.token_hex(12)
    event('Loaded conversation')
    retry=data.get('retry')
    if not retry and (RECAP.fullmatch(text) or guide9.RETRY.fullmatch(text) or guide9.REPEAT.fullmatch(text)):
        if not prior:
            raise ValueError('Open the chat containing the workflow, or start a task here first.')
        if RECAP.fullmatch(text):
            reply=summary(prior)
            if prior['status']=='checked' and re.search('fail',text,re.I):
                reply='The latest workflow completed without a failed step.\n'+reply
            app.store.query('INSERT INTO turns(thread,id,prompt,reply,status) VALUES(?,?,?,?,?)',
                            key,secrets.token_hex(12),text,reply,'recap')
            return dict(route='recap',thread=key)
        if guide9.RETRY.fullmatch(text):
            if prior['status']=='checked':
                raise ValueError('No failed step to retry. Describe the change you want or ask to use the same file again.')
            retry=prior['id']
        else:
            names={s['name'] for s in prior['stages'] if s.get('name') and s['status']=='checked'
                   and FILE.fullmatch(s['name']) and not any(x.get('url') for x in s.get('sources',[]))}
            if len(names)!=1:
                raise ValueError('Name one previously checked local file to reuse.')
            text=prior['goal']
            if not FILE.search(text):
                text+=' '+next(iter(names))
            data=dict(data,examples=prior.get('examples',''))
    if text.startswith('[[') and not retry:
        raise ValueError('Those look like test cases. Paste them under Tools → Arithmetic examples, or describe a function such as Debug calc.py to add two numbers.')
    app.flow.pending=None
    if retry:
        if not thread or not app.store.query("SELECT 1 FROM turns WHERE thread=? AND id=?",thread,'flow-'+str(retry)):
            raise ValueError('Recovery belongs to another conversation.')
        plan=app.flow.retry(dict(id=retry,skills13=data.get('skills13') is True,**({'enhanced':True} if data.get('enhanced') is True else {})),app.api('files',{}),location)
    else:
        files=app.api('files',{})
        event('Workspace indexed · '+str(len(files))+' files')
        parts=[]
        for t in text.splitlines():
            if not t.strip():
                continue
            translated=guide9.translate(t.strip(),files,prior,data.get('selected'))
            if parts and re.match(r'(?i)^\s*then\s+',t):
                parts[-1]+=' then '+translated
            else:
                parts.append(translated)
        normalized='\n'.join(parts)
        goal=resolve(normalized,prior)
        event('Request classified')
        if TASK.match(goal) and len(SPLIT.split(goal))>1:
            raise ValueError('Submit Task commands separately.')
        if TASK.match(goal):
            return dict(route='task',thread=key,goal=goal)
        if not COMMAND.match(goal):
            if re.match(r'(?i)^(?:send|delete|publish|transfer|pay|execute|install)\b',goal):
                raise ValueError('This action cannot run from chat. Request a supported draft or inspection.')
            return dict(route='chat')
        if any(TASK.match(x.strip()) for x in SPLIT.split(goal)[::2]):
            raise ValueError('Submit ticket, syntax or other Task commands separately from a workflow.')
        if re.search(r'(?i)\b(?:send|publish|delete|pay)\b',goal):
            raise ValueError('Separate outgoing actions from preparation. Ask for a draft first.')
        for span in SPLIT.split(goal)[::2]:
            if len(set(FILE.findall(span)))>1:
                raise ValueError('Use one named input per goal. Put independent goals on separate lines.')
        event('Checking resources and dependencies')
        opts=dict(goal=goal,skills13=data.get('skills13') is True,enhanced=data.get("enhanced") is True,auto_cases=True,examples=data.get('examples',''),intelligence='vectors' if data.get('vectors') is True else 'concepts',
                  repair_once=data.get('repair_once') is True,model=data.get('model') is True)
        if not isinstance(opts['examples'],str):
            raise ValueError('Enter examples as JSON.')
        plan=app.flow.plan(opts,files,location)
    # Bind the pending, server-held proposal to its originating conversation.
    event('Plan ready for approval')
    pending=app.flow.pending[0]
    pending['conversation']=key
    pending['user_text']=text if not retry else 'Review recovery · '+plan['goal']
    return dict(route='workflow',thread=key,plan=plan)


def transcript(store,key):
    messages=store.messages(key)
    for m in messages:
        if m['id'].startswith('flow-'):
            row=store.query('SELECT record FROM workflows WHERE id=?',m['id'][5:])
            if row:
                r=json.loads(row[0][0])
                m.update(reply=summary(r),report_text=r.get('report_text'),workflow=r['id'],state=r['status'],
                         active=r['status']=='running' or bool(r.get('preparing')),
                         preparing=bool(r.get('preparing')),retry=bool(r.get('proposal')),steps=[dict(label=s['label'],status=s['status'],
                         agent=s.get('agent',''),output=s.get('output'),error=s.get('error')) for s in r['stages']])
    return messages
