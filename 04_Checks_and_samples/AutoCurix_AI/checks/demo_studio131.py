"""Isolated Studio 13.1 checks and optional sample export. No changes to your workspace."""
import argparse
import codecs
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio131 import Case, offline, upload, standalone, proposal
from checks.verify_studio8 import run
from phoenix.discovery import inspect_code

PRIME=Case('prime13.csv','Analyze prime13.csv',
           '~~~\nitem,units\nPencil,6\nBook,4\n~~~'.encode('utf-32'),None)
MANUAL=[
    Case('ledger131.csv','Analyze ledger131.csv',
         json.dumps({'content':'region:::units:::discount\r\n"East:::A":::123:::7\r\nWest:::6:::0'}).encode(),None),
    Case('check131.py','Debug check131.py',
         b'def settle(x,y):\n    if x > 10:\n        return x-y\n    return 0\n',None,
         '[[9,4,0],[10,3,13],[11,5,16],[15,2,17],[0,1,0]]'),
    Case('notice131.md','Research office in notice131.md',
         codecs.BOM_UTF16_BE+'Updates\nOﬃce hours start at nine.'.encode('utf-16-be'),None),
    Case('order131.txt','Verify invoice order131.txt',
         ('Invoice ID: AC131\r\nSubtotal: 2.001,90\r\nTax: 0,12\r\nTotal: 2.002,02').encode(),None)
]
TRAIN=[Case(f'layout{i}.csv',f'Analyze layout{i}.csv',f'category,qty\nA,{i+7}'.encode(
       'utf-16' if i<5 else 'utf-32'),None) for i in range(8)]
TARGET=Case('rank131.md','Research policy in rank131.md',
            'Policy details are in the handbook.'.encode('utf-32'),None)


def export(folder):
    folder.mkdir(exist_ok=False)
    for name,items in [('Agent',[PRIME]+MANUAL),('Learn',TRAIN+[TARGET])]:
        sub=folder/name
        sub.mkdir()
        for case in items:
            (sub/case.name).write_bytes(case.raw)
        (sub/'GOALS.txt').write_text('\n\n'.join(c.goal+('\nPython tests '+c.examples if c.examples else '')
                                       for c in items)+'\n',encoding='utf-8')


def verify():
    for case in [PRIME]+MANUAL:
        with offline() as app:
            upload(app,case)
            agent=standalone(app,case)
            assert agent['status']=='checked',(case.name,agent.get('error'))
            w,audit=run(app,proposal(app,case))['stages']
            assert audit['status']==w['status']=='checked'
            assert w['recovery12']['digest']==agent['recovery12']['digest']
            assert agent['audit13']['status']=='checked'
            for stage in (agent,w):
                out=stage['output']
                if case==PRIME:
                    assert out['rows']==2 and len(out['columns'])==2
                elif case.name.endswith('.csv'):
                    assert len(out['columns'])==3 and out['columns'][1]['numeric_mean']==64.5
                elif case.name.endswith('.py'):
                    assert out['executed'] is False
                    inspect_code(out['code'],[[6,4,0],[19,-1,18],[10,0,10],[0,99,0]])
                elif case.name.endswith('.md'):
                    assert out['references']==[dict(reference=case.name,location='line 2',
                                                    quote='Oﬃce hours start at nine.')]
                else:
                    assert out['sent'] is False and out['fields']['total']=='2002.02'
            assert next(app.cfg.workspace.rglob(case.name)).read_bytes()==case.raw
            print('PASS | Agent and Workflows |',case.name,'|',' -> '.join(w['recovery12']['path']))
    with offline() as app:
        for case in TRAIN:
            upload(app,case)
            assert standalone(app,case)['status']=='checked'
        upload(app,TARGET)
        result=standalone(app,TARGET)
        assert result['status']=='checked'
        trace=result['recovery12']['trace'][0]
        if 'neural' in trace:
            print('Encoding neural ranker | previous first',trace['neural']['previous_first'],
                  '| selected',trace['method'])
        else:
            print('No neural recommendation. See the validation state or AUTOCURIX_NEURAL setting.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=Path,help='Create a new sample directory and exit')
    args=parser.parse_args()
    if args.samples:
        export(args.samples)
        print('Created Agent and Learn samples.')
    elif not __debug__:
        raise SystemExit('Run without -O for verification.')
    else:
        verify()
