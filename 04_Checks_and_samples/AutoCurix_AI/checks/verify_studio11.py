"""Paired, seeded holdout for tied local resource selection. No network or mail."""
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio8 import run
from phoenix.studio import Studio, Config

CASES=[
    ('datasets','csv','Analyze {key} dataset {file}','Profile {key} dataset',
     'x,y\n3,4\n','x,y\n1,2,3\n'),
    ('sources','py','Debug {key} Python {file}','Debug Python {key}',
     'def f(a,b): return a+b','def f(a,b): return a-b'),
    ('documents','md','Research {key} refund in {file}','Research refunds {key}',
     'Refunds require a receipt. Refund applies.','Shipping schedule only.'),
    ('documents','txt','Check invoice {key} {file}','Verify invoice {key}',
     'Invoice: Z99\nSubtotal: 10\nTax: 1\nTotal: 11','Invoice: Z88\nSubtotal: 8\nTax: 1\nTotal: 4')
]


def trial(case,key,slot,warm):
    folder,ext,seed,holdout,good,bad=case
    with TemporaryDirectory() as temp:
        root=Path(temp)
        app=Studio(Config(root))
        try:
            names=[key+'_'+suffix+'.'+ext for suffix in ('a','b')]
            for i,name in enumerate(names):
                (root/folder/name).write_text(good if i==slot else bad)
            def plan(goal):
                return app.api('planFlow',dict(goal=goal,intelligence='concepts',
                    examples='[[2,4,6],[1,1,2]]' if ext=='py' else ''))
            if warm:
                history=run(app,plan(seed.format(key=key,file=names[slot])))
                assert history['status']=='checked',history
            p=plan(holdout.format(key=key))
            first=p['stages'][0]
            assert not first['options'][0]['url']
            return first['domain'],first['options'][0]['name']==names[slot]
        finally:
            app.close()


def benchmark(seed=117):
    rng=Random(seed)
    results={}
    for case in CASES:
        slots=[0,1,0,1]
        rng.shuffle(slots)
        scores=[0,0]
        for slot in slots:
            key='trial'+str(rng.randrange(100000,999999))
            for warm in (False,True):
                domain,correct=trial(case,key,slot,warm)
                scores[warm]+=int(correct)
        results[domain]=dict(pairs=len(slots),cold=scores[0],warm=scores[1])
    return results


if __name__=='__main__':
    scores=benchmark(int(sys.argv[1]) if len(sys.argv)>1 else 117)
    print('Top selection only. Same files, new wording, balanced target order.')
    print(json.dumps(scores,indent=2))
    assert len(scores)==4 and all(r['warm']==r['pairs'] for r in scores.values())
