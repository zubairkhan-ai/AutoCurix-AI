"""Offline demonstration and optional export to a NEW directory, no user workspace writes."""
import argparse
from dataclasses import replace
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio14 import (challenges, controls, lesson, comparison, pair, stopped,
                                    Case, offline, upload, standalone, check, proposal, run)


def rename(case, name):
    return replace(case,name=name,goal=case.goal.replace(case.name,name))


DEMO=[rename(c,n) for c,n in zip(list(challenges(918,2))[4:],
                                 ['stock14.csv','estimate14.py','guide14.md','bill14.txt'])]
BAD=[rename(c,n) for c,n in zip(controls(144,1),['ragged14.csv','conflict14.py','absent14.md','mixed14.txt'])]
SCOPE=Case('scope14.py','Debug scope14.py',b'def threshold(x):\n    if x>=10: return 1\n    return 0\n',None)
GOAL='\n'.join(c.goal for c in DEMO)+'\nThen prepare a summary email from all checked results'


def export(root):
    root.mkdir(exist_ok=False)
    for folder,cases in [('01_Domains',DEMO),('02_Controls',BAD),('03_Scope',[SCOPE])]:
        target=root/folder
        target.mkdir()
        guide=[]
        for c in cases:
            (target/c.name).write_bytes(c.raw)
            guide.append(c.goal)
            if c.examples:
                guide.append('Arithmetic examples field\n'+c.examples)
            if folder=='01_Domains':
                if c.name.endswith('.py'):
                    a,b,offset=c.truth
                    guide.append(f'Expect {a}*x {b:+d}*y {offset:+d} and six passing examples. Static checks only.')
                elif c.name.endswith('.md'):
                    guide.append(f'Expect line {c.truth[1]} with the exact quote below.\n{c.truth[0]}')
                elif c.name.endswith('.csv'):
                    guide.append(f'Expect 3 data rows, 2 columns, 1 missing cell and mean units {c.truth}.')
                else:
                    guide.append(f"Expect {c.truth['invoice']} with {c.truth['currency']} {c.truth['total']}. Draft only.")
            elif folder=='02_Controls':
                guide.append('Expected clarification. No approved output.')
            else:
                guide.append('First try without examples. Expect syntax only. Then enter [[9,0],[10,1],[12,1]] to cover both branches.')
        if folder=='01_Domains':
            guide.extend(['For Workflows use the following single goal and the same Python examples',GOAL])
        (target/'GOALS.txt').write_text('\n\n'.join(guide)+'\n',encoding='utf-8-sig')
    for group in ('separator','python','research','invoice'):
        folder=root/('Learn_'+group)
        folder.mkdir()
        notes=['Use a fresh lab. Run one file at a time in Agent workspace. The final file is the prediction test.']
        for i in [*range(8),58]:
            c=lesson(group,i,i>=5)
            (folder/c.name).write_bytes(c.raw)
            notes.append(c.goal+('\nArithmetic examples field\n'+c.examples if c.examples else ''))
        (folder/'GOALS.txt').write_text('\n\n'.join(notes)+'\n',encoding='utf-8-sig')


def verify():
    with offline() as app:
        for c in DEMO:
            upload(app,c)
        p=app.api('planFlow',dict(goal=GOAL,intelligence='concepts',skills13=True,
                                  enhanced=True,examples=DEMO[1].examples))
        r=run(app,p)
        assert r['status']=='checked' and len(r['stages'])==9
        for i,c in enumerate(DEMO):
            stage,audit=r['stages'][2*i:2*i+2]
            check(c,stage['output'],audit['output'])
            print('PASS |',c.name,'|',' -> '.join(stage['recovery12']['path']))
        assert r['stages'][-1]['output']['sent'] is False
        print('PASS | combined workflow 9/9, unsent draft')
    for c in BAD:
        stopped(c)
    print('PASS | 4 controls stopped on both routes')
    for group in ('separator','python','research','invoice'):
        result=comparison(group)
        assert result['changed']
        print('PASS |',group,'| first choice',result['before'],'->',result['after'])


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Use normal Python without -O.')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=Path)
    args=parser.parse_args()
    verify()
    if args.samples:
        if args.samples.exists():
            raise SystemExit('Choose a new folder. Existing samples were left untouched.')
        export(args.samples)
        print('Samples saved',args.samples)
