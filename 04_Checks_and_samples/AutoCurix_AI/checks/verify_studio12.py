"""Paired offline comparison. Real plan, approval, execution and downstream checks."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio8 import run
from phoenix.studio import Studio, Config, RequestError

CASES = [
 ('datasets','orders.csv','Analyze orders.csv','item;units\nPen;2\nBook;\n',''),
 ('sources','maths.py','Debug maths.py','def f(a,b): return a-b','[[2,4,6],[1,1,2]]'),
 ('documents','guide.md','Research refunds in guide.md','Shipping today.\nRefund within 15 days.',''),
 ('documents','order.txt','Check invoice order.txt','Invoice: T10\nSubtotal: 1,000.00\nTax: 25\nTotal: 1,025.00',''),
 ('datasets','stock.csv','Analyze stock.csv','code\tunits\n23\t4\n',''),
 ('sources','product.py','Debug product.py','def area(x,y): return x+y','[[5,3,15],[4,6,24]]'),
 ('documents','terms.txt','Research receipt in terms.txt','Receipts required.',''),
 ('documents','bill.txt','Verify invoice bill.txt','Invoice: B7\nSubtotal: 2,500\nTax: 10\nTotal: 2,510',''),
]


def trial(case, enhanced):
    folder,name,goal,body,tests=case
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        app=Studio(Config(Path(temp)))
        try:
            file=Path(temp)/folder/name
            original=body.encode()
            file.write_bytes(original)
            p=app.api('planFlow',dict(goal=goal,intelligence='concepts',examples=tests,enhanced=enhanced))
            stage=p['stages'][0]
            if stage['advice']['confidence']=='clarify':
                return stage['domain'],'clarify'
            with patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline benchmark')), \
                 patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected network')):
                result=run(app,p)
            assert file.read_bytes()==original
            if result['status']=='checked':
                first,last=result['stages']
                out=first['output']
                if enhanced:
                    assert first.get('recovery12') and first['name']==name
                if folder=='datasets':
                    assert last['output']['rows']==len(body.splitlines())-1 and last['output']['features']==2
                elif folder=='sources':
                    assert last['output']['examples_passed']==len(json.loads(tests))
                elif goal.startswith('Research'):
                    ref=out['references'][0]
                    assert ref['quote']==body.splitlines()[-1] and ref['reference']==name
                else:
                    assert not out['sent'] and out['fields']['total']==body.split()[-1].replace(',','')
            return stage['domain'],result['status']
        finally:
            app.close()


def benchmark():
    scores={}
    for case in CASES:
        domain,before=trial(case,False)
        _,after=trial(case,True)
        counts=scores.setdefault(domain,dict(pairs=0,baseline_checked=0,reviewed_checked=0,baseline_clarifications=0))
        counts['pairs']+=1
        counts['baseline_checked']+=int(before=='checked')
        counts['reviewed_checked']+=int(after=='checked')
        counts['baseline_clarifications']+=int(before=='clarify')
    return scores


if __name__=='__main__':
    print('Eight targeted cases in fresh workspaces. Local model stubbed offline. A clarification is not a completed run.')
    scores=benchmark()
    print(json.dumps(scores,indent=2))
    assert len(scores)==4 and all(x['pairs']==x['reviewed_checked']==2 for x in scores.values())
