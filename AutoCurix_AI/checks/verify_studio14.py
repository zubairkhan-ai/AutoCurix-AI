"""Independent, seeded black-box cases and negative controls for both Studio entry points."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import sys
from unittest.mock import patch
import os

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio131 import Case, offline, upload, standalone, proposal, run
from phoenix.discovery import inspect_code


def challenges(seed, rounds):
    rng=random.Random(seed)
    for i in range(rounds):
        mark=f'pack{rng.randrange(10**8)}'
        suffix=mark[-6:]
        enc=['utf-8','utf-16','utf-32'][i%3]
        def frame(text):
            if i%2:
                text='~~~\n'+text+'\n~~~'
            return f'--- BEGIN {mark} ---\n{text}\n--- END {mark} ---'.encode(enc)
        number=rng.randint(1000,9000)
        symbol=rng.choice(['=>','<>','@#','!%','^=','~>','&:','#:','!@','+='])
        name=f'stock{suffix}.csv'
        body=f'item{symbol}units\n"lot{symbol}A"{symbol}{number}\nB{symbol}\nC{symbol}{number+4}'
        yield Case(name,'Analyze '+name,frame(body),number+2)
        a,b,c=rng.randint(3,17),rng.randint(-19,-2),rng.randint(10,80)
        name=f'cost{suffix}.py'
        cases=[[x,y,a*x+b*y+c] for x,y in [(2,3),(-1,0),(0,1),(4,0),(1,-3),(8,6)]]
        code='def estimate(x,y)'+(':' if i%3 else '')+'\n    return x-y'
        yield Case(name,'Debug '+name,frame(code),(a,b,c),json.dumps(cases))
        word=rng.choice(['reimbursement','classification','interoperability','authorization','maintenance'])
        cut=rng.randint(3,len(word)-3)
        hyphen=rng.choice(['-','\u2010','\u2011','\u00ad'])
        line=f'The {word[:cut]}{hyphen}{word[cut:]} window is {number} hours.'
        name=f'evidence{suffix}.md'
        yield Case(name,'Research '+word+' in '+name,frame('Local guide.\n'+line),(line,3+i%2))
        tax=rng.randint(7,70)
        code=rng.choice(['USD','PKR','EUR'])
        def price(n,cents):
            amount=f'{n:,}.{cents}'
            if i%2:
                amount=amount.translate(str.maketrans('.,',',.'))
            return code+' '+amount if i%4<2 else amount+' '+code
        fields=[('Invoice No','Z'+suffix),('Sub Total',price(number,'10')),
                ('Sales Tax',price(tax,'25')),('Grand Total',price(number+tax,'35'))]
        rng.shuffle(fields)
        sep=rng.choice([';','|','\t'])
        body='\n'.join(sep.join(group) for group in zip(*fields))
        name=f'bill{suffix}.txt'
        yield Case(name,'Verify invoice '+name,frame(body),
                   dict(invoice='Z'+suffix,subtotal=f'{number}.10',tax=f'{tax}.25',
                        total=f'{number+tax}.35',currency=code))


def check(case, out, audit):
    if case.name.endswith('.csv'):
        assert (audit['rows'],audit['features'],audit['missing'])==(3,2,1)
        assert out['columns'][1]==dict(column='units',numeric=2,missing=1,numeric_mean=case.truth)
    elif case.name.endswith('.py'):
        assert out['executed'] is False and audit['examples_passed']==6
        a,b,c=case.truth
        # Fresh values withheld from discovery, synthesis and approval.
        points=[(0,0),(14,-2),(-7,-7),(31,31),(2,-25),(-8,10),(12,0),(0,-13)]
        inspect_code(out['code'],[[x,y,a*x+b*y+c] for x,y in points])
    elif case.name.endswith('.md'):
        line,n=case.truth
        assert out['references']==[dict(quote=line,location=f'line {n}',reference=case.name)]
        assert line in audit['report']
    else:
        assert out['fields']==case.truth and audit['delivery']=='Not sent' and out['sent'] is False
        assert case.truth['currency']+' '+case.truth['total'] in out['body']


def pair(case):
    results=[]
    for route in ('agent','workflow'):
        with offline() as app:
            upload(app,case)
            if route=='agent':
                result=standalone(app,case)
                assert result['status']=='checked',(case.name,result.get('error'))
                audit=result['audit13']
            else:
                p=proposal(app,case)
                assert p['needs_review'],p['stages'][0]['advice']
                result,audit=run(app,p)['stages']
            assert result['status']==audit['status']=='checked',result.get('error')
            check(case,result['output'],audit['output'])
            assert next(app.cfg.workspace.rglob(case.name)).read_bytes()==case.raw
            results.append((result['recovery12']['path'],result['recovery12']['digest']))
    assert results[0]==results[1]


def controls(seed, rounds):
    rng=random.Random(seed+97)
    for i in range(rounds):
        n=rng.randint(3,500000)
        def wrap(body):
            return f'--- BEGIN sample{n} ---\n{body}\n--- END sample{n} ---'.encode('utf-16')
        yield Case('bad.csv','Analyze bad.csv',wrap(f'x=>y\nA=>{n}=>B'),None)
        yield Case('bad.py','Debug bad.py',wrap('def f(x,y): return x*y'),None,
                   json.dumps([[1,2,n],[1,2,n+1],[3,6,3]]))
        yield Case('bad.md','Research handbook in bad.md',wrap(f'Hand delivery.\nBook {n}.'),None)
        invoice=f'Invoice: T{n}\nSubtotal: USD {n}.00\nTax: USD 2.00\nTotal: '
        invoice+=f'EUR {n+2}.00' if i%2 else f'USD {n+3}.00'
        yield Case('bad.txt','Verify invoice bad.txt',wrap(invoice),None)


def stopped(case):
    with offline() as app:
        upload(app,case)
        stage=proposal(app,case)['stages'][0]
        assert stage['advice']['confidence']=='clarify',(case.name,stage['advice'])
        o=app.api('discover',dict(goal=case.goal,examples=case.examples))['options'][0]
        assert o.get('blocked13'),case.name
        assert app.api('execute',dict(token=o['token'],confirm_recovery=True))['status']=='failed'
        assert not app.api('learning11',{})['skills13']


def lesson(group,i,second):
    stem=f'learn{i}'
    if group=='python':
        name=stem+'.py'
        expr=f'(x-y)+{i+3}' if second else 'x-y'
        mul=i+3 if second else 1
        tests=[[x,y,(x+y)*mul] for x,y in [(2,3),(1,1),(-2,7),(0,5),(7,-3)]]
        return Case(name,'Debug '+name,f'def f{i}(x,y): return {expr}'.encode(),None,json.dumps(tests))
    if group=='research':
        name=stem+'.md'
        word,line=('cafe','Café') if second else ('handbook','Hand-book')
        return Case(name,'Research '+word+' in '+name,f'{line} volume {i}.'.encode(),None)
    if group=='invoice':
        name=stem+'.txt'
        raw=f'Invoice: I{i}\nSubtotal: 2,300.10\nTax: 3.25\nTotal: 2,303.35'
        return Case(name,'Verify invoice '+name,(raw.translate(str.maketrans('.,',',.')) if second else raw).encode(),None)
    name=stem+'.csv'
    return Case(name,'Analyze '+name,f'a,b\n{i},2'.replace(',','|' if second else ';').encode(),None)


def comparison(group):
    with offline() as app:
        for i in range(8):
            c=lesson(group,i,i>=5)
            upload(app,c)
            r=standalone(app,c)
            assert r['status']=='checked',(c.name,r.get('error'))
        target=lesson(group,58,True)
        upload(app,target)
        branches=[]
        for mode in ['0','1']:
            with patch.dict(os.environ,AUTOCURIX_NEURAL=mode):
                o=app.api('discover',dict(goal=target.goal,examples=target.examples))['options'][0]
                branches.append(o['recovery12'])
        before,after=branches
        assert before['digest']==after['digest'] and before['path']==after['path']
        first=after['trace'][0]
        assert first['neural']['method']==first['method']==after['path'][-1]
        assert first['neural']['previous_first']==before['trace'][0]['method']
        assert app.api('execute',dict(token=o['token'],confirm_recovery=True))['status']=='checked'
        return dict(before=first['neural']['previous_first'],after=first['method'],
                    changed=first['neural']['previous_first']!=first['method'],
                    validation=first['neural']['validation'],correct=first['neural']['correct'])


def main():
    if not __debug__:
        raise SystemExit('Use normal Python without -O.')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds',type=int,default=8,choices=range(1,201))
    parser.add_argument('--seed',type=int,default=14521)
    args=parser.parse_args()
    print('Offline synthetic evaluation. Fresh workspaces. No live Ollama.',args,flush=True)
    totals=Counter()
    inputs=set()
    for index,case in enumerate(challenges(args.seed,args.rounds),1):
        digest=sha256(case.raw).digest()
        assert digest not in inputs
        inputs.add(digest)
        pair(case)
        totals[Path(case.name).suffix]+=1
        if index%32==0:
            print('Checked pairs',index,flush=True)
    print('Positive cases on both routes',dict(totals))
    count=0
    for case in controls(args.seed,max(2,args.rounds//4)):
        stopped(case)
        count+=1
    print('Negative controls stopped on both routes',count)
    for group in ('separator','python','research','invoice'):
        print(group,comparison(group))
    print('PASS. Fixed history comparisons exclude warm-ups. No claim about arbitrary failures or speed.')


if __name__=='__main__':
    main()
