"""Run the collaboration example in a disposable workspace without email delivery."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from checks.verify_studio8 import run
from phoenix.studio import Studio, Config

GOAL="""Analyze recovery6.csv
Debug calc.py to add two numbers
Research refund policy in policy.pdf
Verify invoice bill.txt and draft an email
Then prepare a summary email from all checked results"""


def main(samples):
    with TemporaryDirectory() as temp:
        root=Path(temp)
        app=Studio(Config(root))
        try:
            for directory,name in [('datasets','recovery6.csv'),('sources','calc.py'),
                                   ('documents','policy.pdf'),('documents','bill.txt')]:
                (root/directory/name).write_bytes((samples/name).read_bytes())
            p=app.api('assist',dict(text=GOAL))['plan']
            assert len(p['stages'])==9 and p['stages'][-1]['after']==[2,4,6,8]
            r=run(app,p)
            print(r['report_text'])
            assert r['status']=='checked'
            briefs=[s for s in r['stages'] if s['tool']=='brief']
            assert len(briefs)==1 and briefs[0]['output']['sent'] is False
            assert all(word in briefs[0]['output']['body'] for word in
                       ('60 rows','5 examples','15 days','AC-50'))
            assert (root/'sources/calc.py').read_bytes()==(samples/'calc.py').read_bytes()
            print('PASS | 9 steps, one combined draft, four evidence inputs, original unchanged')
        finally:
            app.close()
        app=Studio(Config(root))
        try:
            assert len(app.api('evaluation7',{}))==4
            assert app.flow.recent()[0]['report_text']==r['report_text']
            print('PASS | SQLite report and four-domain metrics after restart')
        finally:
            app.close()


if __name__=='__main__':
    main(Path(sys.argv[1]) if len(sys.argv)>1 else ROOT.parent/'verification/samples')
