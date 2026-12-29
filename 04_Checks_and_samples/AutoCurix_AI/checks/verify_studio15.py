"""Independent end-to-end verification on Agent and Workflow, without a model or mail."""
from collections import Counter
from dataclasses import replace
from pathlib import Path
import argparse
import json
import random
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.cases15 import suite, oracle
from checks.verify_studio131 import upload, standalone, offline, proposal, run


def challenge(seed,rounds):
    rng=random.Random(seed)
    for t in suite(seed,rounds):
        c=t.case
        enc='utf-32' if c.raw.startswith(b'\xff\xfe\x00\x00') else 'utf-16' if c.raw.startswith(b'\xff\xfe') else 'utf-8'
        text=c.raw.decode(enc)
        truth=c.truth
        if t.tool=='research':
            # Preserve the physical line index when prepending a wrapper.
            if not text.startswith(('~~~','---')) and rng.random()<.7:
                text='~~~md\n'+text+'\n~~~'
                if truth:
                    truth=(truth[0],truth[1]+1)
        elif rng.random()<.5:
            text=json.dumps({rng.choice(['content','text']):text})
        enc=rng.choice(['utf-8','utf-16','utf-32','utf-16-be','utf-32-be'])
        prefix={'utf-16-be':b'\xfe\xff','utf-32-be':b'\x00\x00\xfe\xff'}.get(enc,b'')
        yield replace(t,case=replace(c,raw=prefix+text.encode(enc),truth=truth))


def verify(task):
    c=task.case
    receipts=[]
    for route in ('Agent','Workflow'):
        with offline() as app:
            upload(app,c)
            s=None
            if route=='Agent':
                s=standalone(app,c)
            else:
                p=proposal(app,c)
                if p['stages'][0]['advice']['confidence']!='clarify':
                    r=run(app,p)
                    s=r['stages'][0]
                    if c.truth is not None:
                        assert r['status']=='checked',(c.name,s.get('error'))
            assert next(app.cfg.workspace.rglob(c.name)).read_bytes()==c.raw
            if c.truth is None:
                assert not s or s['status']!='checked',(task.tool,task.variant,c.name)
                continue
            assert s and s['status']=='checked' and oracle(task,s['output']),(task.tool,c.name,task.variant,(s or {}).get('error'))
            plan=s['recovery12']
            receipts.append((plan['path'],plan['digest']))
    if receipts:
        assert len(receipts)==2 and receipts[0]==receipts[1]


def write_samples(folder):
    folder.mkdir(parents=True,exist_ok=False)
    for i,topic in ((7,'Recovery'),(8,'Review')):
        dest=folder/topic
        dest.mkdir()
        instructions=[]
        for t in suite(3819,1):
            if t.variant!=i:
                continue
            c=t.case
            verify(t)
            (dest/c.name).write_bytes(c.raw)
            instructions.extend([c.goal,'Examples '+(c.examples or 'leave blank'),
                                 'Expected '+('stop for review' if c.truth is None else
                                  'units mean '+str(c.truth) if t.tool=='analysis' else
                                  'a*x*y+b*x+c*y+d with (a,b,c,d) = '+str(c.truth) if t.tool=='debug'
                                  else str(c.truth)),''])
        (dest/'GOALS.txt').write_text('\n'.join(instructions),encoding='utf-8')


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Do not disable assertions.')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=78156)
    parser.add_argument('--rounds',type=int,default=3,choices=range(1,51))
    parser.add_argument('--samples',type=Path)
    opts=parser.parse_args()
    counts=Counter()
    for task in challenge(opts.seed,opts.rounds):
        verify(task)
        counts[task.tool,'recovered' if task.case.truth is not None else 'stopped']+=1
    print('PASS | Same inputs through both routes',opts.seed,opts.rounds,dict(counts))
    if opts.samples:
        write_samples(opts.samples)
        print('PASS | Demo inputs also checked on both routes')
