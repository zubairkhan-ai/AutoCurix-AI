"""Reproducible offline evaluation using independent temporary workspaces.

Each challenge is compared with the Studio 12 route, then solved without history
and with one audited workflow from a different domain. The warm-up sees no
target files, examples or answers. No model, download or email delivery.
"""
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from random import Random
import argparse
import json
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio8 import run
from phoenix.studio import Studio, Config
from phoenix.discovery import inspect_code


@dataclass(frozen=True)
class Challenge:
    folder: str
    name: str
    goal: str
    body: str
    expected: object
    examples: str=''


def generate(seed, index):
    rng=Random(seed*1000+index)
    tag='case'+str(rng.randrange(100000,999999))
    amount=rng.randrange(1100,8000)
    tax=rng.randint(1,95)
    factor=rng.randint(2,12)
    sep=(';','|','\t',',')[index%4]
    term,synonym=rng.choice([('refunds','Reimbursement'),('shipping','Delivery'),
                             ('warranties','Guarantee'),('approval','Authorization')])
    quote=f'{synonym} within {rng.randint(2,50)} days.'
    code=('def adjust(left,right)\n    return (left-right)*'+str(factor)
          if index%2==0 else f'def adjust(left,right):\n    return {factor} * (left-right')
    tests=[[a,b,(a+b)*factor] for a,b in [(2,4),(1,1),(-2,3)]]
    yield Challenge('datasets',tag+'.csv',f'Analyze {tag}.csv',
                    f'sep={sep}\ncity{sep}cost\nA{sep}{amount}\nB{sep}',amount)
    yield Challenge('sources',tag+'.py',f'Debug {tag}.py',code,factor,json.dumps(tests))
    yield Challenge('documents',tag+'.md',f'Research {term} in {tag}.md',
                    'Office hours on weekdays.\n'+quote,quote)
    yield Challenge('documents',tag+'.txt',f'Verify invoice {tag}.txt',
                    f'Invoice No = R{amount}\nSub Total = {amount:,}.00\nSales Tax = {tax}\nGrand Total = {amount+tax:,}.00'
                    .replace(',',rng.choice([' ','\u00a0','\u202f']),1),f'{amount+tax}.00')


def wrap(text,index):
    if index%4!=3:
        fence=('~~~','```')[index%2]
        text=f'{fence}\n{text}\n{fence}'
    return text.encode(('utf-32','utf-16','utf-8','utf-8')[index%4])


def plan(app,case,index,skills=True):
    file=app.cfg.workspace/case.folder/case.name
    file.write_bytes(wrap(case.body,index))
    return app.api('planFlow',dict(goal=case.goal,examples=case.examples,enhanced=True,
                                   skills13=skills,intelligence='concepts'))


def seed_other(app,case,index):
    primer=(Challenge('documents','primer.md','Research olives in primer.md','Olives grow here.',None)
            if case.folder=='datasets' else
            Challenge('datasets','primer.csv','Analyze primer.csv','a,b\n7,8',None))
    record=run(app,plan(app,primer,index))
    assert record['status']=='checked'
    return record['stages'][0]['domain']


def oracle(case,record,index):
    first,last=record['stages']
    assert first['name']==case.name and first['status']==last['status']=='checked'
    out=first['output']
    if case.folder=='datasets':
        assert last['output']==dict(rows=2,features=2,missing=1)
        assert out['columns'][1]['numeric_mean']==case.expected
    elif case.folder=='sources':
        assert out['executed'] is False and last['output']['examples_passed']==3
        # The solver has never seen these inputs.
        inspect_code(out['code'],[[x,y,(x+y)*case.expected] for x,y in [(19,-7),(0,0),(-3,-6),(0,11)]])
    elif case.name.endswith('.md'):
        assert out['references']==[dict(reference=case.name,quote=case.expected,
                                        location='line 2' if index%4==3 else 'line 3')]
    else:
        assert out['sent'] is False and last['output']['delivery']=='Not sent'
        assert out['fields']['total']==case.expected and case.expected in out['body']


def trial(case,index,mode):
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        app=Studio(Config(Path(temp)))
        try:
            source=seed_other(app,case,index) if mode=='warm' else None
            p=plan(app,case,index,mode!='legacy')
            s=p['stages'][0]
            meta=s.get('recovery12',{})
            status='clarify'
            if s['advice']['confidence']!='clarify':
                result=run(app,p)
                status=result['status']
                if status=='checked':
                    oracle(case,result,index)
            assert (Path(temp)/case.folder/case.name).read_bytes()==wrap(case.body,index)
            if mode!='legacy':
                assert status=='checked' and p['needs_review'],(case.name,s['advice'],status)
                assert meta['version']==13
                assert meta['transfer']==([source] if source and index%4!=3 else [])
                assert source!=s['domain']
            return s['domain'],status,meta
        finally:
            app.close()


def benchmark(seed=23741,rounds=4):
    results={}
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline')), \
         patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected download')):
        for i in range(rounds):
            for case in generate(seed,i):
                domain,status,_=trial(case,i,'legacy')
                _,_,cold=trial(case,i,'cold')
                _,_,warm=trial(case,i,'warm')
                assert cold['path']==warm['path'] and cold['digest']==warm['digest']
                counts=results.setdefault(domain,dict(cases=0,studio12_checked=0,cold_checked=0,
                     warm_checked=0,shared_evidence=0,cold_method_checks=0,warm_method_checks=0))
                counts['cases']+=1
                counts['studio12_checked']+=int(status=='checked')
                counts['cold_checked']+=1
                counts['warm_checked']+=1
                counts['shared_evidence']+=int(bool(warm['transfer']))
                counts['cold_method_checks']+=cold['probes']
                counts['warm_method_checks']+=warm['probes']
    assert len(results)==4
    return results



def new_separators(seed):
    """Draw symbol parameters from a Unicode range absent from the warm-up templates."""
    from unicodedata import category
    pool=[chr(n) for n in range(0x2200,0x2300) if category(chr(n))=='Sm']
    symbols=Random(seed).sample(pool,4)
    transfers=0
    for symbol in symbols:
        table=Challenge('datasets','export.csv','Analyze export.csv',f'city{symbol}cost\nA{symbol}25\nB{symbol}',25)
        invoice=Challenge('documents','manifest.txt','Check invoice manifest.txt',
                 f'Invoice{symbol}FC89\nSubtotal{symbol}22\nTax{symbol}3\nTotal{symbol}25','25')
        for source,target in [(table,invoice),(invoice,table)]:
            with TemporaryDirectory(ignore_cleanup_errors=True) as temp, \
                 patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline')):
                app=Studio(Config(Path(temp)))
                try:
                    trained=run(app,plan(app,source,3))
                    oracle(source,trained,3)
                    stage=trained['stages'][0]
                    proposal=plan(app,target,3)
                    target_stage=proposal['stages'][0]
                    meta=target_stage['recovery12']
                    assert meta['transfer']==[stage['domain']]
                    assert meta['path']==stage['recovery12']['path']
                    assert meta['trace'][0]['method']==meta['path'][0]
                    assert meta['trace'][0]['prior_context']==[stage['domain']]
                    assert proposal['needs_review']
                    oracle(target,run(app,proposal),3)
                    assert (Path(temp)/target.folder/target.name).read_bytes()==target.body.encode()
                    transfers+=1
                finally:
                    app.close()
    return transfers


NEGATIVE=[
    ('datasets','bad.csv','Analyze bad.csv','sep=;\na;a\n1;2',''),
    ('datasets','bad.csv','Analyze bad.csv','a;b|c\n1;2|3',''),
    ('sources','bad.py','Debug bad.py','def f(x,y): return x-y','[[2,2,4],[0,0,0]]'),
    ('sources','bad.py','Debug bad.py','def f(x,y): return unknown(x,y)','[[2,2,4],[3,3,6]]'),
    ('documents','bad.md','Research refunds in bad.md','No relevant passages.',''),
    ('documents','bad.md','Research delivery in bad.md','The orders are archived.',''),
    ('documents','bad.txt','Verify invoice bad.txt','Invoice No = F9\nSubtotal = 2 000\nTax = 10\nTotal = 2,020',''),
    ('documents','bad.txt','Verify invoice bad.txt','Invoice: F9\nSubtotal: 20\nTax: 1\nTotal: 21\nGrand Total = 14',''),
]


def controls():
    stopped=0
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp, \
         patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline')):
        app=Studio(Config(Path(temp)))
        try:
            for folder,name,goal,text,examples in NEGATIVE:
                case=Challenge(folder,name,goal,text,None,examples)
                p=plan(app,case,0)
                assert p['stages'][0]['advice']['confidence']=='clarify',goal
                assert (Path(temp)/folder/name).read_bytes()==wrap(text,0)
                stopped+=1
            assert not app.flow.recent()
        finally:
            app.close()
    return stopped


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=23741)
    parser.add_argument('--rounds',type=int,default=4,choices=range(1,33))
    args=parser.parse_args()
    if not __debug__:
        raise SystemExit('Run without -O so verification assertions are enabled.')
    print('Offline targeted combinations of supported faults. Seed',args.seed)
    print('Method checks count attempted transformations only. They exclude inner AST search and are not timings.')
    print(json.dumps(benchmark(args.seed,args.rounds),indent=2))
    print('Cross-domain Unicode separator transfers verified',new_separators(args.seed),'/ 8')
    print('Negative cases stopped for review',controls(),'/ 8')
