"""Bridge between standalone Studio jobs and the shared local planner and audits."""
from . import skills13, learning11, team7
from .workflows import DOMAINS, verify_output

NEXT = {'analysis':'summary','research':'report','debug':'test','invoice':'audit'}


def history(store, workflows=None, *, negatives=False):
    """Supply real, completed standalone audits without inventing workflow runs."""
    rows = list(learning11.history(store)) if workflows is None else list(workflows)
    for job in store.jobs():
        if job.get('parent_workflow') or not job.get('standalone13') or not job.get('recovery12'):
            continue
        if negatives and job.get('rejected14') and job.get('sha256') and job.get('status')=='failed':
            rows.append(dict(negative14=True,stages=[job]))
            continue
        if job.get('status')!='checked' or job.get('audit13',{}).get('status')!='checked':
            continue
        rows.append(dict(stages=[job,job['audit13']]))
    return rows


def prepare(store, job, raw, rows):
    domain = DOMAINS[job['tool']]
    role = team7.ROLES[domain]()
    role.store = store
    stage = dict(tool=job['tool'],domain=domain,goal=job['goal'],examples=job['examples'],options=[job])
    try:
        view = skills13.prepare(stage,raw,rows,False)
        if stage.get('clarify12'):
            if 'diagnostic15' in stage:
                job['diagnostic15']=stage['diagnostic15']
            raise ValueError(stage['clarify12'])
        message,review = role.review(stage,None,view,[])
        if stage.get('recovery12'):
            job['recovery12'] = stage['recovery12']
        job.update(standalone13=True,domain=domain,id=1,agent=type(role).__name__,
                   preflight13=message,review13=bool(stage.get('recovery12') or (review and job['tool']=='invoice')))
    except UnicodeError:
        job['blocked13'] = 'Unreadable text encoding. Export as UTF-8 or check the byte order mark.'
    except skills13.EXPECTED as exc:
        job['blocked13'] = str(exc)[:240] or 'Review this source and rebuild.'


def audit(record, output):
    role = record['agent']
    main = dict(record,output=output)
    team7.verify(main)
    step = dict(id=2,after=[1],tool=NEXT[record['tool']],domain=record['domain'],
                agent=role,examples=record['examples'])
    step['output'] = verify_output(step,[main])
    team7.verify(step)
    step['status'] = 'checked'
    record.update(verified_by=main['verified_by'],audit13=step)
    if step['tool']=='test' and not step['examples']:
        record['events'].append('Syntax only · behavior untested')
    else:
        record['events'].append('Standalone audit checked · '+step['tool'])
