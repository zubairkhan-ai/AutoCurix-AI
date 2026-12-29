"""Run from the Studio 15 project root using its activated Python environment.
Uses the installed sample generator. Never imports a user-supplied Python sample.
Leaves any existing Studio workspace untouched. Add --show to keep a new demo
workspace and open it. Add --live to also run five local Ollama integration tests.
"""
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from unittest.mock import patch
import argparse
import os
import subprocess
import sys

ROOT = Path.cwd()
if not (ROOT/'phoenix/evidence15.py').is_file() or not (ROOT/'checks/verify_studio14.py').is_file():
    raise SystemExit('Open PowerShell in the Studio 15 project folder containing autocurix.py, phoenix and checks.')
if not __debug__:
    raise SystemExit('Please run Python without -O.')
sys.path.insert(0,str(ROOT))
from checks.verify_studio14 import lesson, upload, standalone
from phoenix.studio import Studio, Config
from phoenix.discovery import inspect_code
from phoenix.local_ranker import fit

FAMILIES = ('separator','python','research','invoice')


def verify_output(family,i,case,result):
    assert result['status']=='checked', (case.name,result.get('error'))
    assert result['audit13']['status']=='checked',case.name
    out=result['output']
    if family=='separator':
        assert out['rows']==1 and [(c['column'],c['numeric_mean']) for c in out['columns']]==[('a',i),('b',2)]
    elif family=='python':
        factor=i+3 if i>=26 else 1
        assert out['examples_passed']==5 and out['executed'] is False
        inspect_code(out['code'],[[9,4,13*factor],[1,-6,-5*factor],[0,0,0]])
    elif family=='research':
        assert out['references']==[dict(reference=case.name,location='line 1',quote=case.raw.decode())]
    else:
        assert out['fields']['invoice']=='I'+str(i) and out['fields']['total']=='2303.35'
        assert out['sent'] is False and 'X-Unsent: 1' in out['draft']


def check(folder):
    cfg=Config(folder)
    app=Studio(cfg)
    try:
        for group in FAMILIES:
            for i in range(21,29):
                case=lesson(group,i,i>=26)
                upload(app,case)
                verify_output(group,i,case,standalone(app,case))
            status=app.api('learning11',{})['neural13'][group]
            assert status['status']=='active' and status['unique']==8,(group,status)
            case=lesson(group,91,True)
            upload(app,case)
            decisions=[]
            for mode in ('0','1'):
                with patch.dict(os.environ,AUTOCURIX_NEURAL=mode):
                    entry=app.api('discover',dict(goal=case.goal,examples=case.examples))['options'][0]
                    decisions.append(entry['recovery12'])
            off,on=decisions
            assert off['digest']==on['digest'] and off['path']==on['path'],group
            before=off['trace'][0]['method']
            step=on['trace'][0]
            neural=step.get('neural',{})
            assert before==neural.get('previous_first') and before!=step['method'],(group,step)
            assert neural['method']==step['method']==on['path'][-1]
            assert neural['trained']==6 and neural['correct']==neural['validation']==2
            result=app.api('execute',dict(token=entry['token'],confirm_recovery=True))
            verify_output(group,91,case,result)
            print(f'PASS | {group} | 9/9 audited | {before} -> {step["method"]} | validation 2/2',flush=True)
    finally:
        app.close()
    fit.cache_clear()
    app=Studio(cfg)
    try:
        states=app.api('learning11',{})['neural13']
        for group in FAMILIES:
            state=states[group]
            assert state['unique']==9 and state['status']=='active' and state['trained']==7,(group,state)
            assert state['correct']==state['validation']==2 and state['baseline']==1,(group,state)
        print('PASS | Reopened workspace after clearing the ranker cache. All four families active.')
    finally:
        app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show',action='store_true',help='Keep a separate demo folder and start its Studio server')
    parser.add_argument('--live',action='store_true',help='Also run the project live Qwen tests')
    args=parser.parse_args()
    os.environ['AUTOCURIX_NEURAL']='1'
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        lab=Path(mkdtemp(prefix='Studio15_Learning_',dir=Path.home())) if args.show else Path(tmp)
        if args.show:
            print('Separate demo workspace:',lab,flush=True)
        with patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected web call')), \
             patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError('Unexpected model call')):
            check(lab)
        print('PASS | 36/36 local inputs. All 4 first choices changed with neural ranking.',flush=True)
        if args.live:
            env=dict(os.environ,PHOENIX_MODEL='qwen2.5:3b',PHOENIX_LIVE_TEST='1',PHOENIX_WORKSPACE=tmp)
            rc=subprocess.call([sys.executable,'-m','pytest','tests/test_llm_integration.py','checks/studio_live.py','-v'],cwd=ROOT,env=env)
            if rc:
                raise SystemExit(rc)
        if args.show:
            print('Open Learning insights in the new Studio instance. Stop with Ctrl+C.',flush=True)
            try:
                raise SystemExit(subprocess.call([sys.executable,'-m','autocurix'],cwd=ROOT,
                                           env=dict(os.environ,PHOENIX_WORKSPACE=str(lab))))
            except KeyboardInterrupt:
                pass
