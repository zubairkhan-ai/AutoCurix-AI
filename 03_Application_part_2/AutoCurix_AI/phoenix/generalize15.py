"""Typed, local repairs. Neither filenames nor stored answers determine a repair."""
import ast
import csv
from fractions import Fraction
import io
import json
import re
import unicodedata

from . import discovery as d, recovery12 as old

GRID = 'Read a Markdown table with an alignment row'
PRODUCT = 'Infer an integer interaction term from independent examples'
SPELLING = 'Match combined spelling variations on one line'
OBJECT = 'Map a single JSON invoice by field name'
GUTTER = 'Remove consecutive numbered line gutters'


def gutter(text):
    """Recognize the entire numbered listing. Do not infer from the first row alone."""
    lines = text.splitlines()
    if not lines or not re.match(r'^L0*1: ', lines[0]):
        return None
    from .adapters13 import Review
    parts = []
    for number, line in enumerate(lines, 1):
        match = re.fullmatch(r'L([0-9]{1,6}): (.*)', line)
        if not match or int(match[1]) != number:
            raise Review('Broken line numbering. Check for missing or repeated lines.')
        parts.append(match[2])
    if len(parts) >= 2:
        return '\n'.join(parts).encode()


def grid(text):
    """Strict rectangular subset. Escaped pipes are data, ambiguous markup is withheld."""
    from .adapters13 import Review
    lines = text.strip().splitlines()
    if len(lines)<2 or not lines[0].startswith('|') or not re.match(r'^\s*\|\s*:?-{3}',lines[1]):
        return None
    rows = []
    for number,line in enumerate(lines):
        line = line.strip()
        if not (line.startswith('|') and line.endswith('|')) or '\\\\' in line or line.endswith('\\|'):
            raise Review('Unclear table boundary or escape. Export a rectangular table.')
        cells = [c.strip().replace('\\|','|') for c in re.split(r'(?<!\\)\|', line[1:-1])]
        if not 2<=len(cells)<=250 or (rows and len(rows[0])!=len(cells)):
            raise Review('Check Markdown table widths.')
        if number == 1:
            if not all(re.fullmatch(r':?-{3,}:?',c) for c in cells):
                raise Review('Check the table alignment row.')
            continue
        rows.append(cells)
    buf = io.StringIO(newline='')
    csv.writer(buf).writerows(rows)
    body = buf.getvalue()
    try:
        d.check(old.table(body,',')==rows,'Cell round trip failed.')
        d.profile(body.encode())
    except (ValueError,csv.Error) as exc:
        raise Review('Invalid Markdown table. '+str(exc)) from None
    return body.encode()


def invoice_object(text):
    from .adapters13 import Review, LABELS
    def fields(pairs):
        mapped = {}
        for key,value in pairs:
            label = LABELS.get(key.strip().casefold())
            if not label or label in mapped or type(value) is not str or not value.strip() or any(
                    not ch.isprintable() for ch in value):
                raise Review('Check for duplicate, extra or invalid JSON invoice fields.')
            mapped[label] = value.strip()
        return mapped
    try:
        obj = json.loads(text, object_pairs_hook=fields, parse_float=str, parse_int=str)
    except Review:
        raise
    except (ValueError,RecursionError):
        raise Review('Malformed invoice object. Supply a single complete record.') from None
    if type(obj) is not dict or set(obj)!={'Invoice','Subtotal','Tax','Total'}:
        raise Review('Expected exactly one ID, subtotal, tax and total.')
    return '\n'.join(k+': '+v for k,v in obj.items()).encode()


def spelling_refs(job, raw):
    """Require every query concept on the same original line. Keep the actual quote."""
    from .adapters13 import FILLER, LEXICON
    def fold(s):
        return ''.join(c for c in unicodedata.normalize('NFKD',s.casefold())
                       if not unicodedata.combining(c))
    goal = job['goal'].lower().replace(job['name'].lower(),'')
    wanted = old.research_words(fold(goal),'') - FILLER
    if not wanted:
        return []
    refs = []
    for i,line in enumerate(raw.decode('utf-8-sig').splitlines(),1):
        quote = line[:600]
        folded = fold(quote)
        joined = re.sub(r'(?<=[^\W_])[-_\u2010\u2011\u00ad](?=[^\W_])','',folded)
        if joined==folded:
            continue
        tokens = {LEXICON.get(t,t) for t in re.findall(r'\w+',joined)}
        if all(any(LEXICON.get(t,t) in tokens for t in {word}|old.variants({word})) for word in wanted):
            refs.append(dict(reference=job['name'],location=f'line {i}',quote=quote))
            if len(refs)==12:
                break
    return refs


def interaction(text,cases):
    """Exact elimination over [x*y, x, y, 1]. Require rank four and four spare points."""
    if len(text)>3000 or not 8<=len(cases)<=30 or any(len(row)!=3 or
            any(type(n) is not int or abs(n)>10**7 for n in row) for row in cases):
        return
    points = {(x,y):z for x,y,z in cases}
    if len(points)<8 or any(points[x,y]!=z for x,y,z in cases):
        return
    tree = ast.parse(text)
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return
    fn = tree.body[0]
    args = fn.args
    if (fn.decorator_list or fn.returns or getattr(fn,'type_params',[]) or len(args.args)!=2 or
            any(a.annotation for a in args.args) or args.defaults or args.kwonlyargs or
            args.posonlyargs or args.vararg or args.kwarg or len(fn.body)!=1 or
            not isinstance(fn.body[0],ast.Return) or fn.body[0].value is None):
        return
    xname,yname = [a.arg for a in args.args]
    nodes = list(ast.walk(fn.body[0].value))
    if (len(nodes)>36 or {n.id for n in nodes if isinstance(n,ast.Name)}!={xname,yname}
            or any(not isinstance(n,(ast.BinOp,ast.UnaryOp,ast.USub,ast.Name,ast.Load,
                                     ast.Constant,ast.Add,ast.Sub,ast.Mult)) for n in nodes)
            or any(type(n.value) is not int for n in nodes if isinstance(n,ast.Constant))):
        return
    rows = [list(map(Fraction,(x*y,x,y,1,z))) for (x,y),z in points.items()]
    for col in range(4):
        pivot = next((i for i in range(col,len(rows)) if rows[i][col]),None)
        if pivot is None:
            return
        rows[pivot],rows[col] = rows[col],rows[pivot]
        base = rows[col] = [v/rows[col][col] for v in rows[col]]
        for i,row in enumerate(rows):
            if col!=i and row[col]:
                rows[i] = [v-row[col]*b for v,b in zip(row,base)]
    coef = [row[-1] for row in rows[:4]]
    if not coef[0] or any(v.denominator!=1 or abs(v)>10000 for v in coef):
        return
    a,b,c,k = map(int,coef)
    if any(a*x*y+b*x+c*y+k!=z for x,y,z in cases):
        return
    expr = f'{a} * {xname} * {yname} + {b} * {xname} + {c} * {yname} + {k}'
    fn.body[0].value = ast.parse(expr,mode='eval').body
    source = ast.unparse(tree)
    d.inspect_code(source,cases)
    return source.encode()
