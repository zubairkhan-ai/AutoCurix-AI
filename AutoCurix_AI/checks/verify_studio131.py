"""Seeded, offline evaluation. Test prompts, formulas and truth stay outside the solver."""
from __future__ import annotations

import argparse
from base64 import b64encode
from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from checks.verify_studio8 import run
from phoenix.studio import Studio, Config
from phoenix.discovery import inspect_code


@dataclass(frozen=True)
class Case:
    name: str
    goal: str
    raw: bytes
    truth: object
    examples: str = ''


@contextmanager
def offline():
    with TemporaryDirectory(ignore_cleanup_errors=True) as temp, \
         patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline')) as model, \
         patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected request')) as remote:
        app=Studio(Config(Path(temp)))
        try:
            yield app
            remote.assert_not_called()
        finally:
            app.close()


def upload(app,case):
    app.api('upload',dict(name=case.name,content=b64encode(case.raw).decode()))


def standalone(app,case):
    item=app.api('discover',dict(goal=case.goal,examples=case.examples))['options'][0]
    return app.api('execute',dict(token=item['token'],confirm_recovery=True))


def proposal(app,case):
    return app.api('planFlow',dict(goal=case.goal,examples=case.examples,
                                   intelligence='concepts',skills13=True,enhanced=True))


def generator(seed,rounds):
    rng=random.Random(seed)
    for i in range(rounds):
        tag=f'unit{i}x{rng.randint(100000,999999)}'
        symbol=['||','^^','::','~~',';;'][i%5]
        amount=rng.randrange(1050,8500)
        tax=rng.randrange(5,95)
        factor=rng.randrange(2,20)
        word,original=rng.choice([('cafe','Café'),('resume','Résumé'),('malaga','Málaga'),
                                   ('zurich','Zürich'),('creme','Crème'),('facade','Façade')])
        quote=f'{original} references require {tax} documents.'
        enc=('utf-8','utf-16','utf-32')[i%3]
        def payload(text):
            if i%2:
                text=json.dumps({rng.choice(['text','content']):text})
            if i%3==2:
                text='~~~\n'+text+'\n~~~'
            return text.encode(enc)

        csv=f'item{symbol}units\n"part{symbol}A"{symbol}{amount}\nB{symbol}'
        yield Case(tag+'.csv',f'Analyze {tag}.csv',payload(csv),amount)
        header='def measure(x,y)' + (':' if i%2 else '')
        expr='(x - y) + '+str(factor) if i%2 else f'{factor} + (x - y)'
        code=header+'\n    return '+expr
        tests=[[x,y,(x+y)*factor] for x,y in [(2,4),(8,3),(-4,2),(0,7),(11,-7)]]
        yield Case(tag+'.py',f'Debug {tag}.py',payload(code),factor,json.dumps(tests))
        doc='Miscellaneous facts.\n'+quote
        if i%2:
            doc='~~~md\n'+doc+'\n~~~'
        yield Case(tag+'.md',f'Research {word} in {tag}.md',doc.encode(enc),
                   (quote,'line 3' if i%2 else 'line 2'))
        def money(n,cents):
            return f'{n:,}'.replace(',','.')+','+cents
        inv=(f'Invoice No = R{amount}\nSub Total = {money(amount,"35")}\n'
             f'Sales Tax = {tax},20\nGrand Total = {money(amount+tax,"55")}')
        yield Case(tag+'.txt',f'Verify invoice {tag}.txt',payload(inv),f'{amount+tax}.55')


def oracle(case,out,audit):
    if case.name.endswith('.csv'):
        assert (audit['rows'],audit['features'],audit['missing'])==(2,2,1)
        assert out['columns'][1]['numeric_mean']==case.truth
    elif case.name.endswith('.py'):
        assert not out['executed'] and audit['examples_passed']==5
        # Held back from the planner, including cancellation and negative values.
        inspect_code(out['code'],[[x,y,(x+y)*case.truth] for x,y in
                                  [(19,-19),(0,0),(-9,-5),(-3,11),(12,27),(8,0)]])
    elif case.name.endswith('.md'):
        quote,location=case.truth
        assert out['references']==[dict(reference=case.name,location=location,quote=quote)]
        assert quote in audit['report']
    else:
        assert out['fields']['total']==case.truth and case.truth in out['body']
        assert not out['sent'] and audit['delivery']=='Not sent'


def paired(case):
    results=[]
    for path in ['Agent','Workflow']:
        with offline() as app:
            upload(app,case)
            if path=='Agent':
                s=standalone(app,case)
                assert s['status']=='checked', (case.name,s.get('error'))
                audit=s['audit13']
            else:
                plan=proposal(app,case)
                assert plan['needs_review'],(case.name,plan['stages'][0]['advice']['message'])
                s,audit=run(app,plan)['stages']
            assert audit['status']==s['status']=='checked'
            oracle(case,s['output'],audit['output'])
            assert next(app.cfg.workspace.rglob(case.name)).read_bytes()==case.raw
            plan=s['recovery12']
            results.append((plan['digest'],plan['path']))
    assert results[0]==results[1]


def model_comparison(seed):
    """Hold history and input fixed. Toggle ranking only, then audit the selected path."""
    checks={'rules':0,'neural':0,'cases':0,'first_choice_changed':0}
    for case in generator(seed,2):
        with offline() as app:
            for i in range(8):
                enc='utf-16' if i<5 else 'utf-32'
                primer=Case(f'prior{i}.csv',f'Analyze prior{i}.csv',
                            f'category,qty\nA,{i+7}'.encode(enc),None)
                upload(app,primer)
                assert standalone(app,primer)['status']=='checked'
            # New target includes a different encoding mix from the preceding generator.
            raw=case.raw.decode('utf-16' if case.raw.startswith(b'\xff\xfe') else 'utf-8')
            enc='utf-32' if checks['cases']<4 else 'utf-16'
            target=Case(case.name,case.goal,raw.encode(enc),case.truth,case.examples)
            upload(app,target)
            with patch.dict(os.environ,AUTOCURIX_NEURAL='0'):
                before=proposal(app,target)['stages'][0]['recovery12']
            with patch.dict(os.environ,AUTOCURIX_NEURAL='1'):
                p=proposal(app,target)
                after=p['stages'][0]['recovery12']
                assert before['path']==after['path'] and before['digest']==after['digest']
                assert after['trace'][0]['neural']['trained']==6
                stage,audit=run(app,p)['stages']
                assert stage['status']==audit['status']=='checked'
                oracle(target,stage['output'],audit['output'])
            checks['rules']+=before['probes']
            checks['neural']+=after['probes']
            checks['first_choice_changed']+=before['trace'][0]['method']!=after['trace'][0]['method']
            checks['cases']+=1
    assert checks['neural']<checks['rules'] and checks['first_choice_changed']>0
    return checks


def controls():
    cases=[
        Case('corrupt.csv','Analyze corrupt.csv',b'a||b\n1||2||3',None),
        Case('collision.csv','Analyze collision.csv',b'a||b::c\n1||2::3',None),
        Case('double.py','Debug double.py',b'{"text":"x","text":"y"}',None),
        Case('unsafe.py','Debug unsafe.py',b'~~~\ndef f(x): return unknown(x)\n~~~',None,'[[1,2],[2,4]]'),
        Case('missing.md','Research cafe in missing.md',b'~~~\nNo matching facts here.\n~~~',None),
        Case('none.md','Research delivery in none.md',b'~~~\nNo estimate.\n~~~',None),
        Case('conflict.txt','Verify invoice conflict.txt',b'Invoice: E4\nSubtotal: 10,01\nTax: 2,00\nTotal: 13,01',None),
        Case('mixed.txt','Verify invoice mixed.txt',b'Invoice: E5\nSubtotal: 10,01\nTax: 2.00\nTotal: 12,01',None)]
    with offline() as app:
        for c in cases:
            upload(app,c)
            assert proposal(app,c)['stages'][0]['advice']['confidence']=='clarify',c.name
            o=app.api('discover',dict(goal=c.goal,examples=c.examples))['options'][0]
            assert o.get('blocked13'),c.name
            assert app.api('execute',dict(token=o['token'],confirm_recovery=True))['status']=='failed'
        assert not app.api('learning11',{})['skills13']
    return len(cases)


def main():
    if not __debug__:
        raise SystemExit('Enable Python assertions for the checks.')
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=73337)
    parser.add_argument('--rounds',type=int,choices=range(1,21),default=5)
    args=parser.parse_args()
    print('Offline synthetic variations of supported families. Seed',args.seed,flush=True)
    counts={}
    for case in generator(args.seed,args.rounds):
        paired(case)
        k=Path(case.name).suffix
        counts[k]=counts.get(k,0)+1
    print('Paired Agent + Workflow checks with matching paths and independent output checks',counts)
    print('Controls stopped on both routes',controls())
    print('Fixed-history comparison. Counts are method checks on targets, excluding warm-ups and inner AST trials.')
    print(json.dumps(model_comparison(args.seed+1),indent=2))
    print('No inference about arbitrary faults, elapsed time or improvements to Ollama.')


if __name__=='__main__':
    main()
