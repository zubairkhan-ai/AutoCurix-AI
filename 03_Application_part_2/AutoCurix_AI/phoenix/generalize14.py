"""Construct bounded repair parameters from this input only. No model-generated code."""
import ast
import csv
import io
import re
from itertools import combinations

from . import discovery as d, recovery12 as old

FRAME = 'Remove matching export boundaries'
TOKEN = 'Infer a compound table separator'
AFFINE = 'Infer integer coefficients from independent examples'
JOIN = 'Match compound spellings in the source'
CURRENCY = 'Separate a consistent currency code'
PIVOT = 'Map an invoice row by its header'
BOUNDARY = re.compile(r'--- (BEGIN|END) ([A-Za-z][A-Za-z0-9_.-]{0,47}) ---')
SYMBOLS = re.compile(r'[|:;~^@!%+=<>#&]{2,}')


def boundary(text, research=False):
    from .adapters13 import Review
    lines = text.splitlines(keepends=True)
    if not lines:
        return
    first = BOUNDARY.fullmatch(lines[0].strip())
    if not first or first[1] != 'BEGIN':
        return
    if (len(lines)<3 or lines[-1].strip()!=f'--- END {first[2]} ---' or
            any(BOUNDARY.fullmatch(s.strip()) for s in lines[1:-1])):
        raise Review('Unmatched or multiple export boundaries. Supply a single document.')
    body = ''.join(lines[1:-1])
    if not body.strip():
        raise Review('Empty export block.')
    # Keep physical citation numbers stable.
    return (('\n' if research else '') + body).encode()


def compound(text):
    """Infer a literal token from unquoted header spans. Withhold uncertain parses."""
    from .adapters13 import Review
    header = text.partition('\n')[0]
    tokens = {s for part in header.split('"')[::2] for s in SYMBOLS.findall(part)
              if len(set(s))>1}
    if not tokens:
        return
    if len(tokens)!=1 or len(next(iter(tokens)))>6 or '\x1f' in text:
        raise Review('Ambiguous compound separators. Supply one consistent table.')
    token = next(iter(tokens))
    for char in set(token) | set(old.DELIMITERS.values()):
        try:
            rows=old.table(text,char)
        except (ValueError,csv.Error):
            continue
        # Splitting a multi-character token leaves punctuation stuck to cells.
        if char not in token or not any(any(sym in value for sym in token if sym!=char)
                                        for value in rows[0]):
            raise Review('Ambiguous column boundary. Use a declared separator.')
    parts = text.split('"')
    if len(parts)%2==0:
        raise Review('Incomplete quoted field.')
    for i in range(0,len(parts),2):
        value = parts[i].replace(token,'\x1f')
        if any(ch in value for ch in set(token)) or '\x1f\x1f' in value:
            raise Review('Mixed separators. Quote ambiguous cell values.')
        parts[i] = value
    rows = old.table('"'.join(parts),'\x1f')
    buf=io.StringIO(newline='')
    csv.writer(buf).writerows(rows)
    d.check(old.table(buf.getvalue(),',')==rows,'Compound CSV round trip failed.')
    result = buf.getvalue().encode()
    d.profile(result)
    return result


def affine(text, cases):
    """Fit a*x+b*y+c with an independent basis and at least three spare points."""
    if len(text)>3000 or not 6<=len(cases)<=30 or any(
            len(row)!=3 or any(type(n) is not int or abs(n)>10**8 for n in row) for row in cases):
        return
    points = {tuple(row[:2]):row[-1] for row in cases}
    if len(points)<6 or any(points[x,y]!=z for x,y,z in cases):
        return
    tree = ast.parse(text)
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return
    fn = tree.body[0]
    if (len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return) or fn.decorator_list or
            fn.returns or len(fn.args.args)!=2 or any(a.annotation for a in fn.args.args)
            or fn.args.defaults or fn.args.posonlyargs or fn.args.kwonlyargs
            or fn.args.vararg or fn.args.kwarg):
        return
    names = [arg.arg for arg in fn.args.args]
    nodes=list(ast.walk(fn.body[0].value))
    if (len(nodes)>36 or any(not isinstance(n,(ast.Name,ast.Load,ast.Constant,ast.BinOp,
            ast.UnaryOp,ast.USub,ast.Add,ast.Sub,ast.Mult)) for n in nodes) or
            {n.id for n in nodes if isinstance(n,ast.Name)}!=set(names) or
            any(type(n.value) is not int for n in nodes if isinstance(n,ast.Constant))):
        return
    x,y,z = cases[0]
    for p,q in combinations(cases[1:],2):
        dx,dy,dz = (p[0]-x,p[1]-y,p[2]-z)
        ex,ey,ez = (q[0]-x,q[1]-y,q[2]-z)
        det=dx*ey-dy*ex
        if not det:
            continue
        a,r=divmod(dz*ey-dy*ez,det)
        b,s=divmod(dx*ez-dz*ex,det)
        c=z-a*x-b*y
        if r or s or not a or not b or max(abs(a),abs(b),abs(c))>10000:
            return
        if any(a*u+b*v+c!=w for (u,v),w in points.items()):
            return
        # Arguments originate only from a parsed, plain signature. Never execute a draft.
        fn.body[0].value=ast.parse(f'{a} * {names[0]} + {b} * {names[1]} + {c}',mode='eval').body
        candidate=ast.unparse(tree)
        d.inspect_code(candidate,cases)
        return candidate.encode()


def joined_refs(job,raw):
    """Allow internal hyphens only. Never join evidence from different lines."""
    from .adapters13 import FILLER
    wanted=old.research_words(job['goal'],job['name'])-FILLER
    if not wanted:
        return []
    refs=[]
    for i,line in enumerate(raw.decode('utf-8-sig').splitlines(),1):
        quote=line[:600]
        terms=set(re.findall(r'\w+',quote.casefold()))
        if wanted<=terms:
            return []
        normalized=re.sub(r'(?<=\w)[\u00ad\u2010\u2011-](?=\w)','',quote.casefold())
        if normalized!=quote.casefold() and wanted<=set(re.findall(r'\w+',normalized)) and len(refs)<12:
            refs.append(dict(reference=job['name'],location=f'line {i}',quote=quote))
    return refs


def pivot(text):
    """Infer a permutation of exactly four fields from a one-row invoice export."""
    from .adapters13 import LABELS, Review
    lines=text.splitlines()
    if len(lines)!=2:
        return
    solutions=[]
    for sep in ('|',';','\t',','):
        try:
            header,values=old.table(text,sep)
        except (ValueError,csv.Error):
            continue
        keys=[LABELS.get(k.strip().lower()) for k in header]
        if len(keys)==4 and set(keys)=={'Invoice','Subtotal','Tax','Total'}:
            solutions.append('\n'.join(k+': '+v.strip() for k,v in zip(keys,values)))
    if len(solutions)>1:
        raise Review('Ambiguous invoice columns.')
    if solutions:
        return solutions[0].encode()


def currency(text):
    """Require one explicit code in the same position on all three money fields."""
    from .adapters13 import Review
    unit=None
    lines=[]
    values=[]
    for line in text.splitlines():
        key,_,value=line.partition(': ')
        if key not in ('Subtotal','Tax','Total'):
            lines.append(line)
            continue
        m=re.fullmatch(r'([A-Z]{3}) ([0-9][0-9.,]*)|([0-9][0-9.,]*) ([A-Z]{3})',value)
        if not m:
            continue
        position=(m[1] or m[4],bool(m[1]))
        if unit and unit!=position:
            raise Review('Inconsistent currencies. Reconcile the original invoice.')
        unit=position
        values.append(key)
        lines.append(key+': '+(m[2] or m[3]))
    if not unit:
        return
    if len(values)!=3 or set(values)!={'Subtotal','Tax','Total'}:
        raise Review('A currency code is missing. Reconcile the original invoice.')
    return '\n'.join(lines).encode(),unit[0]
