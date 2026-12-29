"""Create the four sample files or verify them in an isolated temporary workspace."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from base64 import b64encode
import argparse
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phoenix.studio import Studio, Config
from checks.verify_studio8 import run

GOAL="""Analyze atlas13.csv
Debug score13.py
Research refunds in handbook13.md
Verify invoice invoice13.txt
Then prepare a summary email from all checked results"""
EXAMPLES='[[2,4,18],[1,1,6],[-2,3,3]]'
SAMPLES={
    'atlas13.csv':'~~~csv\nsep=;\ncity;cost\nLahore;700\nKarachi;\n~~~'.encode('utf-32'),
    'score13.py':b'def adjust(x, y)\n    return (x - y) * 3\n',
    'handbook13.md':b'~~~text\nHow to submit a request\nReimbursement requires a receipt within 21 days.\n~~~',
    'invoice13.txt':('Invoice No = AC13X47\nSub Total = 2 400.00\nSales Tax = 56.25\n'
                     'Grand Total = 2,456.25').encode('utf-16'),
}


def demo():
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp, \
         patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline demo')), \
         patch('phoenix.discovery.fetch',side_effect=AssertionError('No download')):
        config=Config(Path(tmp))
        app=Studio(config)
        try:
            for name,raw in SAMPLES.items():
                app.api('upload',dict(name=name,content=b64encode(raw).decode()))
            p=app.api('planFlow',dict(goal=GOAL,intelligence='concepts',enhanced=True,
                                       skills13=True,examples=EXAMPLES))
            assert p['needs_review']
            record=run(app,p)
            stages=record['stages']
            assert len(stages)==9 and all(s['status']=='checked' for s in stages)
            for s in stages[::2][:-1]:
                print(s['domain'],'|',' -> '.join(s['recovery12']['path']))
            assert stages[1]['output']==dict(rows=2,features=2,missing=1)
            assert '(x + y) * 3' in stages[2]['output']['code']
            assert not stages[2]['output']['executed'] and stages[3]['output']['examples_passed']==3
            ref=stages[4]['output']['references'][0]
            assert ref['location']=='line 3' and ref['quote']==SAMPLES['handbook13.md'].decode().splitlines()[2]
            assert stages[6]['output']['fields']['total']=='2456.25' and stages[6]['output']['sent'] is False
            assert stages[-1]['after']==[2,4,6,8] and stages[-1]['output']['sent'] is False
            for name,raw in SAMPLES.items():
                assert next(config.workspace.rglob(name)).read_bytes()==raw
            print('PASS | 9/9 checked, source bytes preserved, combined draft unsent')
        finally:
            app.close()
        app=Studio(config)
        try:
            assert app.flow.recent()[0]['id']==record['id']
            stats=app.api('learning11',{})['skills13']
            assert len({s['domain'] for s in stats if s['verified']})==4
            print('PASS | SQLite skill evidence in four domains after restart')
        finally:
            app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples',type=Path,help='Create a new folder outside the active workspace')
    opts=parser.parse_args()
    if not __debug__:
        raise SystemExit('Run without -O to enable the assertions.')
    if opts.samples:
        opts.samples.mkdir(exist_ok=False)
        for name,raw in SAMPLES.items():
            (opts.samples/name).write_bytes(raw)
        print(GOAL,'\n\nArithmetic examples',EXAMPLES)
    else:
        demo()
