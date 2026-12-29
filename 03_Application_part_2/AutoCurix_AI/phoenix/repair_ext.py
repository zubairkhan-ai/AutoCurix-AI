"""Additional specialist transformations. No file writes, model calls or source execution."""
import ast
import csv
import io
import json
import re
import unicodedata
from itertools import combinations, product

from . import discovery as d, recovery12 as old
from .verify10 import CMP

ENVELOPE = 'Extract a single JSON text field'
MULTI = 'Read a repeated separator'
PAIR = 'Repair two expression operators'
FOLD = 'Match normalized Unicode terms'
DECIMAL = 'Read decimal-comma amounts'


def envelope(raw):
    """Accept exactly one string and reject duplicate keys or nested documents."""
    text = raw.decode('utf-8-sig').strip()
    if not (text.startswith('{') and text.endswith('}')):
        return None
    try:
        pairs = json.loads(text, object_pairs_hook=list)
    except (ValueError,RecursionError):
        return None
    if (len(pairs)==1 and pairs[0][0] in ('text','content') and
            isinstance(pairs[0][1],str) and pairs[0][1].strip()):
        return pairs[0][1].encode()


def repeated(text):
    """Use non-overlapping literal runs. Never split inside quoted cells."""
    header = text.partition('\n')[0]
    found = set(re.findall(r'([|:;~^]{2,6})',header))
    return {x for x in found if len(set(x))==1}


def parse_multi(text):
    from .adapters13 import Review
    delimiters = repeated(text)
    if len(delimiters)!=1 or '\x1f' in text:
        raise Review('Ambiguous repeated separators. Export a conventional CSV.')
    delimiter = next(iter(delimiters))
    # Keep an existing consistent, single-character interpretation ambiguous.
    for alt in old.DELIMITERS.values():
        if alt==delimiter[0]:
            continue
        try:
            old.table(text,alt)
        except (csv.Error,ValueError):
            continue
        raise Review('Ambiguous export. More than one separator fits the input.')
    if re.search(re.escape(delimiter[0])+r'{'+str(len(delimiter)+1)+r',}',text):
        raise Review('Inconsistent separator runs. Review empty fields.')
    # Replace delimiters outside CSV quotes only. Escaped double quotes toggle twice.
    quoted = False
    segments = text.split('"')
    for i,segment in enumerate(segments):
        if not quoted:
            segments[i] = segment.replace(delimiter,'\x1f')
            if delimiter[0] in segments[i]:
                raise Review('Mixed separators. Quote cells that contain delimiter characters.')
        quoted = not quoted
    rows = old.table('"'.join(segments),'\x1f')
    buf = io.StringIO(newline='')
    csv.writer(buf).writerows(rows)
    d.check(old.table(buf.getvalue(),',')==rows,'Cell round trip failed.')
    candidate = buf.getvalue().encode()
    d.profile(candidate)
    return candidate


def pair_patch(text, cases):
    """Second-order search after a failed one-edit search. At most 150 trials."""
    from .adapters13 import Review
    if len({tuple(row[:-1]) for row in cases})<4 or len(text)>3000:
        return None
    tree = ast.parse(text)
    nodes = list(ast.walk(tree))
    if len(nodes)>64 or len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return None
    if any(isinstance(n,(ast.Call,ast.For,ast.While,ast.Lambda)) for n in nodes):
        return None
    sites = []
    for n in nodes:
        if isinstance(n,ast.Compare):
            if len(n.ops)!=1 or type(n.ops[0]) not in CMP:
                return None
            sites.append((n,n.ops[0],CMP))
        if isinstance(n,(ast.BinOp,ast.AugAssign)):
            if type(n.op) not in d.OPS:
                return None
            sites.append((n,n.op,d.OPS))
    if not 2<=len(sites)<=4:
        return None

    def put(node,op):
        if isinstance(node,ast.Compare):
            node.ops[0]=op
        else:
            node.op=op

    valid = None
    for (left,x,ops1),(right,y,ops2) in combinations(sites,2):
        for a,b in product(ops1,ops2):
            if a is type(x) or b is type(y):
                continue
            try:
                put(left,a())
                put(right,b())
                draft = ast.unparse(tree)
                d.inspect_code(draft,cases)
            except (SyntaxError,ValueError,ArithmeticError):
                continue
            finally:
                put(left,x)
                put(right,y)
            if valid is not None and valid!=draft:
                raise Review('Multiple two-edit drafts fit. Provide a distinguishing example.')
            valid = draft
    return valid.encode() if valid else None


def folded_refs(job,raw):
    """Normalize only for retrieval. Preserve exact source characters and locations."""
    from .adapters13 import FILLER, LEXICON

    def fold(text):
        return ''.join(c for c in unicodedata.normalize('NFKD',text.casefold())
                       if not unicodedata.combining(c))

    def keys(words):
        return {LEXICON.get(w,w) for w in words}

    goal = job['goal'].lower().replace(job['name'].lower(),'')
    terms = old.research_words(fold(goal),'') - FILLER
    if not terms:
        return []
    original = old.research_words(job['goal'],job['name']) - FILLER
    wanted = keys(terms)
    refs = []
    for number,line in enumerate(raw.decode('utf-8-sig').splitlines(),1):
        quote = line[:600]
        tokens = set(re.findall(r'\w+',quote.lower()))
        if original and original<=tokens:
            return []
        normalized = set(re.findall(r'\w+',fold(quote)))
        if (wanted<=keys(normalized) and
                (original!=terms or bool((normalized-tokens)&terms)) and len(refs)<12):
            refs.append(dict(location=f'line {number}',reference=job['name'],quote=quote))
    return refs


EU = re.compile(r'(?:[0-9]{1,14}|[0-9]{1,3}(?:\.[0-9]{3})+),[0-9]{2}')


def decimal_invoice(text):
    """All three fields must explicitly agree on comma decimals."""
    labels = {'Subtotal','Tax','Total'}
    lines = []
    seen = set()
    for line in text.splitlines():
        name,sep,value = line.partition(': ')
        if name in labels:
            if name in seen or not EU.fullmatch(value):
                return None
            seen.add(name)
            value = value.replace('.','').replace(',','.')
        lines.append(name+sep+value)
    if seen==labels:
        return '\n'.join(lines).encode()
