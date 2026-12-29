"""Exercise guided requests in disposable storage. Never deliver email."""
import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from phoenix.studio import Studio, Config, RequestError
from checks.verify_studio8 import run, check


def guided(root,live):
    app=Studio(Config(root))
    try:
        (root/'datasets/table.csv').write_text('a,b\n2,1\n3,2\n,3\n')
        (root/'documents/policy.md').write_text('Refund policy requires a receipt.')
        (root/'documents/bill.txt').write_text('Invoice: Z99\nSubtotal: 10\nTax: 1\nTotal: 11')
        (root/'sources/math.py').write_text('def add(a,b): return a-b' if live else 'def add(a,b): return a+b')
        def request(text,**options):
            return app.api('assist',dict(text=text,**options))
        try:
            app.api('discover',dict(goal='Research refunds in missing.pdf'))
        except RequestError as exc:
            assert 'missing.pdf' in str(exc)
        else:
            raise AssertionError('An unrelated source was proposed')
        print('PASS | Missing document did not use the invoice')
        assert app.api('columns',dict(name='table.csv'))['columns']==['a','b']
        goal=('Meri dataset ko analyze karo\nFix the bug in my calculator.\n'
              'Research refund policy in policy.md\nIs invoice ko check karo aur email banao\n'
              'Draft a summary email')
        choice=request(goal,selected='bill.txt',repair_once=True)
        plan=choice['plan']
        assert len(plan['stages'])==9
        assert len(plan['stages'][2]['examples'])==5
        assert not app.flow.recent()
        record=run(app,plan)
        for s in record['stages']:
            print(s['status'],s['label'],s.get('error',''))
        assert record['status']=='checked'
        assert record['stages'][3]['output']['examples_passed']==5
        assert record['stages'][-1]['output']['sent'] is False
        print('PASS | Four agents and five generated arithmetic checks')
        if live:
            print('PASS | Repair method',record['stages'][2]['output'].get('repair_method'))
        else:
            print('Offline mode used a correct function, without calling a model.')
        key=choice['thread']
        assert request('Kya hua?',thread=key)['route']=='recap'
        assert 'receipt' in app.api('chats',dict(thread=key))['messages'][-1]['reply']
        print('PASS | Conversation recap includes local evidence')
    finally:
        app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Require local Ollama chat and repair')
    parser.add_argument('--vectors',action='store_true',help='Require nomic-embed-text')
    parser.add_argument('--online',action='store_true',help='Allow a fixed public search query about education')
    parser.add_argument('--browser',action='store_true',help='Check Studio in Chrome or Edge')
    args=parser.parse_args()
    with TemporaryDirectory() as d:
        guided(Path(d),args.live)
    with TemporaryDirectory() as d:
        check(Path(d),args.vectors,args.live,args.online)
    if args.browser:
        subprocess.run([sys.executable,'checks/studio_browser.py'],cwd=ROOT,check=True)
