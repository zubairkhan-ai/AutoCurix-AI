"""Independent generator. Test labels, hidden examples and expected values never reach the solver."""
from dataclasses import dataclass
from hashlib import sha256
import json
import random
from checks.verify_studio131 import Case
from phoenix.discovery import inspect_code

TOOLS = ('analysis','debug','research','invoice')
POINTS = [(0,0),(1,0),(0,1),(1,1),(2,3),(-4,2),(5,-3),(8,9)]
HIDDEN = [(9,-12),(-3,0),(6,6),(-1,-1),(17,4),(-8,19),(23,0),(0,-11)]


@dataclass(frozen=True)
class Task:
    case: Case
    tool: str
    variant: int
    causes: tuple

    @property
    def uid(self):
        return sha256(self.case.raw).hexdigest()


def suite(seed, rounds=3, development=False):
    rng = random.Random(seed)
    for rep in range(rounds):
        for j in range(10):
            # Training uses separate source bytes and single faults. Nested layouts are held back.
            if development and j>=8:
                continue
            for tool in TOOLS:
                key = f'u{rng.randrange(10**10,10**11)}'
                n = rng.randint(1050,9800)
                tax = rng.randint(2,99)
                ext = dict(zip(TOOLS,('.csv','.py','.md','.txt')))[tool]
                name = key+ext
                examples = ''
                if tool=='analysis':
                    goal = 'Analyze '+name
                    sep = [';', '|','\t','=>','||',';','|','|','|',';'][j]
                    cause = ['delimiter','delimiter','delimiter','compound delimiter','repeated delimiter',
                             'declaration','alignment row','alignment row','alignment row','delimiter'][j]
                    body = f'item{sep}units\n{key}{sep}{n}\nB{sep}\nC{sep}{n+4}'
                    if j==5:
                        body='sep=;\n'+body
                    if j in (6,7,8):
                        body=f'| item | units |\n| :--- | ---: |\n| {key} | {n} |\n| B | |\n| C | {n+4} |'
                    if j==8:
                        body+='\n| truncated |'
                    if j==9:
                        body=f'item;units|price\n{key};{n}|4'
                    truth=n+2
                elif tool=='debug':
                    goal = 'Debug '+name
                    a,b,k = rng.randint(3,18),-rng.randint(2,16),rng.randint(4,87)
                    coeff = [(0,1,1,0),(0,1,1,k),(0,a,b,k),(a,b,1,k),(0,1,1,0),
                             (0,a,b,k),(a,b,-2,k),(a,0,0,k),(a,b,1,k),(a,b,1,k)][j]
                    aa,bb,cc,dd=coeff
                    tests=[[x,y,aa*x*y+bb*x+cc*y+dd] for x,y in POINTS]
                    if j==8:
                        tests.append([0,0,dd+1])
                    if j==9:
                        tests[-1][-1]+=1
                    expr = f'(x-y)+{k}' if j==1 else 'x-y'
                    body = f'def {key}(x,y)'+('' if j in (4,5) else ':')+f'\n    return {expr}'
                    examples=json.dumps(tests)
                    truth=coeff
                    cause='syntax' if j in (4,5) else 'example mismatch'
                elif tool=='research':
                    term,phrase = [('refund','Reimbursement'),('cafe','Café'),('statute','Statutes'),
                        ('handbook','hand-book'),('resume','Ré_su_mé'),('contract','con_tract'),
                        ('cooperate','co-öperate'),('handbooks','hand_book'),('handbook','hand\nbook'),
                        ('archive','Unrelated')][j]
                    goal=f'Research {term} in {name}'
                    line=f'{phrase} reference {key} is valid for {tax} days.'
                    body='Local guidance.\n'+line
                    truth=(line,2)
                    cause='term mismatch'
                else:
                    goal = 'Verify invoice '+name
                    code = rng.choice(['PKR','USD','EUR'])
                    truth=dict(invoice=key,subtotal=f'{n}.00',tax=f'{tax}.00',total=f'{n+tax}.00')
                    fields = dict(zip(('Invoice','Subtotal','Tax','Total'),truth.values()))
                    for label in ('Subtotal','Tax','Total'):
                        val=int(fields[label].split('.')[0])
                        if j==0:
                            fields[label]=f'{val},00'
                        elif j in (1,2):
                            fields[label]=f'{val:,}.00'.replace(',', ' ' if j==1 else ',')
                        elif j in (6,7):
                            fields[label]=code+' '+fields[label]
                    if j in (6,7):
                        truth['currency']=code
                    items = list(fields.items())
                    rng.shuffle(items)
                    if j<3:
                        body='\n'.join(k+': '+v for k,v in items)
                        cause='amount format'
                    elif j==3:
                        body='\n'.join('|'.join(group) for group in zip(*items))
                        cause='horizontal invoice'
                    elif j==4:
                        body='\n'.join(k+' = '+v for k,v in items)
                        cause='invoice labels'
                    else:
                        if j==8:
                            fields['Total']=f'{n+tax+1}.00'
                        body=json.dumps(dict(items) if j!=8 else fields,indent=2 if j==7 else None)
                        if j==9:
                            body=body[:-1]+', "Grand Total":"1.00"}'
                        cause='invoice object'
                causes=[cause]
                if j in (4,5):
                    causes.append('example mismatch') if tool=='debug' else None
                if j in (6,7) and tool=='invoice':
                    causes.append('currency')
                if not development:
                    if j==7 and tool!='research':
                        body='\n'.join(f'L{i}: {v}' for i,v in enumerate(body.splitlines(),1))
                        causes.insert(0,'line numbers')
                    if j in (1,3,5,7,9):
                        body='~~~\n'+body+'\n~~~'
                        causes.insert(0,'fence')
                    if j in (2,5,6,7):
                        body=f'--- BEGIN {key} ---\n{body}\n--- END {key} ---'
                        causes.insert(0,'export frame')
                    if tool=='research':
                        truth=(truth[0],truth[1]+len(causes)-1)
                enc = ('utf-8','utf-16','utf-32')[(rep+j)%3] if not development else ('utf-8','utf-16','utf-32')[rep%3]
                if enc!='utf-8':
                    causes.insert(0,enc.replace('-',''))
                case=Case(name,goal,body.encode(enc),truth if j<8 else None,examples)
                yield Task(case,tool,j,tuple(causes))


def oracle(task,out):
    truth=task.case.truth
    if truth is None:
        return False
    if task.tool=='analysis':
        return out==dict(rows=3,columns=[dict(column='item',missing=0,numeric=0),
                          dict(column='units',missing=1,numeric=2,numeric_mean=truth)])
    if task.tool=='debug':
        a,b,c,k=truth
        try:
            inspect_code(out['code'],[[x,y,a*x*y+b*x+c*y+k] for x,y in HIDDEN])
        except (SyntaxError,ArithmeticError,ValueError):
            return False
        return out['executed'] is False and out['examples_passed']==len(POINTS)
    if task.tool=='research':
        line,n=truth
        return out['references']==[dict(reference=task.case.name,location=f'line {n}',quote=line)]
    return (out['fields']==truth and out['sent'] is False and 'X-Unsent: 1' in out['draft']
            and truth['total'] in out['body'] and truth['invoice'] in out['subject']
            and truth.get('currency','') in out['body'])
