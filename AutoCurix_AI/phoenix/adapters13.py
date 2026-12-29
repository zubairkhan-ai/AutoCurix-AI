"""Domain checks for the shared recovery planner. No subprocess or model calls."""
import ast
import csv
import io
import re
import tokenize
import unicodedata

from . import discovery as d, recovery12 as old
from .verify10 import CMP
from . import repair_ext as ext, generalize14 as g, strategy14 as routes

DECLARED='Read declared CSV separator'
SYNTAX='Complete function syntax'
EXPRESSION='Repair one expression'
CONCEPT='Match related concepts'
FIELDS='Map invoice field labels'
SPACE='Read space-grouped amounts'
from . import generalize15 as more
TERMINAL=(*routes.RESEARCH, more.SPELLING)


class Review(ValueError):
    """A stop that needs more evidence or explicit user clarification."""


def separator_methods(text):
    """Infer one-character export separators from the first row, including new symbols."""
    header=text.partition('\n')[0][:1024]
    candidates={}
    for ch in header:
        if ch in '^~' or (ord(ch)>127 and unicodedata.category(ch) in ('Po','Sm','So')):
            candidates[f'Read separator U+{ord(ch):04X}']=ch
            if len(candidates)>6:
                raise Review('Too many possible separators. Export a delimited table.')
    return candidates


def is_separator(method):
    return bool(re.fullmatch(r'Read separator U\+[0-9A-F]{4,6}',method))


def split_export(text,method):
    # Recover the parameter only from this file. History cannot supply a character.
    sep=separator_methods(text).get(method)
    if not sep:
        raise Review('Separator evidence changed.')
    rows=old.table(text,sep)
    buf=io.StringIO(newline='')
    csv.writer(buf).writerows(rows)
    d.check(old.table(buf.getvalue(),',')==rows,'Export round trip failed.')
    return rows,buf.getvalue().encode()


class Adapter:
    @staticmethod
    def preview(raw,job,path):
        return ''

    @staticmethod
    def transform(method,raw,job):
        return old.transform(method,raw,job)


class Profile(Adapter):
    declaration=re.compile(r'(?i)sep=([,;|\t])\r?\n')

    def diagnose(self,raw,job):
        if raw.lstrip().startswith(b'|') and more.grid(raw.decode('utf-8-sig')):
            return 'Markdown table with alignment cells',(more.GRID,)
        if self.declaration.match(raw.decode('utf-8-sig')):
            return 'Declared separator before the header', (DECLARED,)
        try:
            d.profile(raw)
        except (ValueError,csv.Error) as exc:
            if b',' in raw.splitlines()[0]:
                # Preserve the original handling of invalid comma CSV.
                return '',()
            text=raw.decode('utf-8-sig')
            try:
                if g.compound(text):
                    return 'Consistent compound delimiter across rows',(g.TOKEN,)
            except (ValueError,csv.Error) as error:
                raise Review('Check the compound table separator. '+str(error)) from None
            if ext.repeated(text):
                return 'Repeated CSV separator in header',(ext.MULTI,)
            extra=separator_methods(text)
            return 'Comma parsing failed to recover consistent columns',(*old.DELIMITERS,*extra)
        return '',()

    def transform(self,method,raw,job):
        if method==more.GRID:
            return more.grid(raw.decode('utf-8-sig'))
        if is_separator(method):
            rows,result=split_export(raw.decode('utf-8-sig'),method)
            d.profile(result)
            return result
        if method==g.TOKEN:
            return g.compound(raw.decode('utf-8-sig'))
        if method==ext.MULTI:
            return ext.parse_multi(raw.decode('utf-8-sig'))
        if method==DECLARED:
            text=raw.decode('utf-8-sig')
            match=self.declaration.match(text)
            body=text[match.end():]
            rows=old.table(body,match[1])
            if len(set(rows[0]))!=len(rows[0]):
                raise Review('Duplicate column names in the declared table.')
            buf=io.StringIO(newline='')
            csv.writer(buf).writerows(rows)
            d.check(old.table(buf.getvalue(),',')==rows,'CSV round trip failed.')
            result=buf.getvalue().encode()
            d.profile(result)
            return result
        return super().transform(method,raw,job)

    def preview(self,raw,job,path):
        profile=d.profile(raw)
        return f"{profile['rows']} rows · {len(profile['columns'])} columns · {sum(c['missing'] for c in profile['columns'])} missing cells"


def syntax_patch(text):
    """One missing colon or unmatched opening delimiter. No string rewrites."""
    try:
        ast.parse(text)
        return None
    except SyntaxError as error:
        lines=text.splitlines(keepends=True)
        if error.msg=="expected ':'" and error.lineno:
            index=error.lineno-1
            line=lines[index].rstrip()
            if '#' in line or not re.match(r'^\s*(def |if |elif |else$|for )',line):
                return None
            lines[index]=line+':\n'
            candidate=''.join(lines)
        elif 'was never closed' in error.msg:
            stack=[]
            pairs={'(':')','[':']','{':'}'}
            try:
                for t in tokenize.generate_tokens(io.StringIO(text).readline):
                    if t.type!=tokenize.OP:
                        continue
                    if t.string in pairs:
                        stack.append(pairs[t.string])
                    elif t.string in pairs.values() and (not stack or stack.pop()!=t.string):
                        return None
            except tokenize.TokenError:
                pass
            if len(stack)!=1 or '#' in text.splitlines()[-1]:
                return None
            candidate=text.rstrip()+stack[0]+'\n'
        else:
            return None
    tree=ast.parse(candidate)
    if len(tree.body)==1 and isinstance(tree.body[0],ast.FunctionDef):
        return candidate.encode()


def expression_patch(text,cases):
    """Search a finite set of single AST mutations, withholding observational ties."""
    tree=ast.parse(text)
    nodes=list(ast.walk(tree))
    if len(nodes)>100 or len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return None
    if any(isinstance(n,(ast.Call,ast.For,ast.While)) for n in nodes):
        return None
    sites=[n for n in nodes if isinstance(n,(ast.BinOp,ast.AugAssign,ast.Compare))]
    if not 1<=len(sites)<=6:
        return None
    found=[]
    for site in sites:
        comparison=isinstance(site,ast.Compare)
        if comparison and len(site.ops)!=1:
            return None
        before=site.ops[0] if comparison else site.op
        for op in (CMP if comparison else d.OPS):
            if type(before)==op:
                continue
            try:
                if comparison:
                    site.ops[0]=op()
                else:
                    site.op=op()
                source=ast.unparse(tree)
                d.inspect_code(source,cases)
                found.append(source)
            except (SyntaxError,ValueError,ArithmeticError):
                continue
            finally:
                if comparison:
                    site.ops[0]=before
                else:
                    site.op=before
            if len(found)>1:
                raise Review('Multiple corrections fit. Add a distinguishing boundary case.')
    return found[0].encode() if found else None


class Python(Adapter):
    def diagnose(self,raw,job):
        text=raw.decode('utf-8-sig')
        tests=job['examples']
        if tests:
            targets={tuple(row[:-1]):row[-1] for row in tests}
            if any(targets[tuple(row[:-1])]!=row[-1] for row in tests):
                raise Review('Conflicting expected outputs. Reconcile the examples.')
        if len(text)>8000 or not tests or job.get('generated_cases'):
            return '',()
        try:
            d.inspect_code(text,tests)
        except SyntaxError as exc:
            if len({tuple(t[:-1]) for t in tests})>=2 and 'def ' in text:
                return f'Syntax at line {exc.lineno} · {exc.msg}',(SYNTAX,)
        except (ValueError,ArithmeticError) as exc:
            if len({tuple(t[:-1]) for t in tests})>=2:
                if len({tuple(t[:-1]) for t in tests})>=3:
                    return str(exc)[:150],((*routes.CODE,more.PRODUCT) if len(tests)>=8 else routes.CODE)
                if old.code_patch(text,tests):
                    return str(exc)[:150],(old.CODE,)
        return '',()

    def transform(self,method,raw,job):
        if method==more.PRODUCT:
            return more.interaction(raw.decode('utf-8-sig'),job['examples'])
        if method==g.AFFINE:
            return g.affine(raw.decode('utf-8-sig'),job['examples'])
        if method==SYNTAX:
            return syntax_patch(raw.decode('utf-8-sig'))
        if method==ext.PAIR:
            return ext.pair_patch(raw.decode('utf-8-sig'),job['examples'])
        if method==EXPRESSION:
            return expression_patch(raw.decode('utf-8-sig'),job['examples'])
        return super().transform(method,raw,job)

    def preview(self,raw,job,path):
        d.inspect_code(raw.decode('utf-8-sig'),job['examples'])
        return raw.decode('utf-8-sig')


# Controlled, reviewable vocabulary. Require all substantive query concepts
# in one original line before admitting a paraphrase.
GROUPS=(
 'refund refunds reimbursement reimbursements reimburse reimbursed',
 'shipping shipment shipments delivery dispatch deliveries',
 'deadline deadlines cutoff expiry expiration',
 'cancel cancellation cancellations canceling cancelled canceled',
 'purchase purchases purchasing bought buy',
 'warranty warranties guarantee guarantees',
 'privacy confidentiality confidential',
 'employee employees personnel staff',
 'leave vacation holidays holiday',
 'cost costs price prices pricing fee fees',
 'period duration window timeframe',
 'approval authorization permission',
 'required require requires mandatory necessary',
 'payment payments paying paid',
 'delay delays delayed late',
 'repair repairs fixing fix',
)
LEXICON={word:group.split()[0] for group in GROUPS for word in group.split()}
FILLER=set('policy policies rules details information explain regarding please what when where does are how'.split())


def semantic_refs(job,raw):
    terms=old.research_words(job['goal'],job['name'])-FILLER
    if not terms or not terms.intersection(LEXICON):
        return []
    expected={LEXICON.get(t,t) for t in terms}
    refs=[]
    for n,line in enumerate(raw.decode('utf-8-sig').splitlines(),1):
        tokens=set(re.findall(r'\w+',line[:600].casefold()))
        mapped={LEXICON.get(t,t) for t in tokens}
        if expected<=mapped and not terms<=tokens:
            refs.append(dict(reference=job['name'],location='line '+str(n),quote=line[:600]))
        if len(refs)==12:
            break
    return refs


class Research(Adapter):
    def diagnose(self,raw,job):
        words=old.research_words(job['goal'],job['name'])
        if not words:
            return '',()
        exact=words-FILLER
        if exact and any(exact<=set(re.findall(r'\w+',line[:600].lower()))
                         for line in raw.decode('utf-8-sig').splitlines()):
            return '',()
        return 'Check alternative spellings against the source',TERMINAL

    def transform(self,method,raw,job):
        if method==more.SPELLING:
            return raw if more.spelling_refs(job,raw) else None
        if method==g.JOIN:
            return raw if g.joined_refs(job,raw) else None
        if method==ext.FOLD:
            return raw if ext.folded_refs(job,raw) else None
        if method==CONCEPT:
            return raw if semantic_refs(job,raw) else None
        return super().transform(method,raw,job)

    def preview(self,raw,job,path):
        if path[-1]==more.SPELLING:
            refs=more.spelling_refs(job,raw)
            d.check(refs,'Missing original passage.')
            return '\n'.join(x['location']+' · '+x['quote'] for x in refs[:3])
        if path[-1]==g.JOIN:
            return '\n'.join(x['location']+' · '+x['quote'] for x in g.joined_refs(job,raw)[:3])
        if path[-1]==ext.FOLD:
            return '\n'.join(x['location']+' · '+x['quote'] for x in ext.folded_refs(job,raw)[:3])
        if path[-1]==CONCEPT:
            return '\n'.join(x['location']+' · '+x['quote'] for x in semantic_refs(job,raw)[:3])
        old.check_candidate(raw,job,path[-1])
        return ''


LABELS={'invoice':'Invoice','invoice number':'Invoice','invoice id':'Invoice','invoice no':'Invoice',
        'subtotal':'Subtotal','sub total':'Subtotal','sub-total':'Subtotal','tax':'Tax','sales tax':'Tax',
        'total':'Total','grand total':'Total','invoice total':'Total'}
FIELD=re.compile(r'^\s*('+'|'.join(sorted(LABELS,key=len,reverse=True))+r')\s*[:#=]\s*(.*?)\s*$',re.I|re.ASCII)
SPACE_NUMBER=re.compile(r'[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+(?:\.[0-9]{1,2})?')


def invoice_lines(text):
    seen=set()
    result=[]
    for line in text.splitlines():
        m=FIELD.fullmatch(line)
        if not m:
            result.append(line)
            continue
        label=LABELS[m[1].lower()]
        if label in seen:
            raise Review('Duplicate invoice field · '+label+'. Reconcile the source.')
        seen.add(label)
        result.append(label+': '+m[2])
    return '\n'.join(result)


class Billing(Adapter):
    def diagnose(self,raw,job):
        text=raw.decode('utf-8-sig')
        if text.lstrip().startswith('{'):
            more.invoice_object(text)
            return 'Structured invoice fields',(more.OBJECT,)
        if g.pivot(text):
            return 'Field names in a horizontal table',(g.PIVOT,)
        canonical=invoice_lines(text)
        try:
            d.invoice('\n'.join(text.splitlines()))
            return '',()
        except ValueError as exc:
            if 'mismatch' in str(exc):
                raise Review('Invoice total mismatch. Reconcile the original amounts.')
        symbols=separator_methods(text)
        if symbols and not FIELD.fullmatch(text.splitlines()[0]):
            return 'Delimited key and amount table',tuple(symbols)
        if canonical!='\n'.join(text.splitlines()):
            return 'Invoice field spelling or separator',(FIELDS,)
        if g.currency(canonical):
            return 'Consistent currency on all amounts',(g.CURRENCY,)
        if ',' in canonical or any(SPACE_NUMBER.fullmatch(line.partition(': ')[2])
                                   for line in canonical.splitlines()):
            return 'Check monetary grouping and decimal layout',routes.MONEY
        raise Review('Incomplete or unsupported invoice. Check the ID, subtotal, tax and total.')

    def transform(self,method,raw,job):
        text=raw.decode('utf-8-sig')
        if is_separator(method):
            rows,_=split_export(text,method)
            if len(rows)!=4 or any(len(row)!=2 or row[0].strip().lower() not in LABELS or
                                   len(row[1].splitlines())!=1 or '\r' in row[1] or '\n' in row[1] for row in rows):
                return None
            return invoice_lines('\n'.join(k.strip()+': '+v.strip() for k,v in rows)).encode()
        if method==more.OBJECT:
            return more.invoice_object(text)
        if method==g.PIVOT:
            return g.pivot(text)
        if method==g.CURRENCY:
            result,code=g.currency(text)
            job['currency14']=code
            return result
        if method==ext.DECIMAL:
            return ext.decimal_invoice(text)
        if method==FIELDS:
            return invoice_lines(text).encode()
        if method==SPACE:
            lines=[]
            for line in text.splitlines():
                field,sep,value=line.partition(': ')
                if field in ('Subtotal','Tax','Total') and SPACE_NUMBER.fullmatch(value):
                    value=re.sub(r'[ \u00a0\u202f]','',value)
                lines.append(field+sep+value)
            return '\n'.join(lines).encode() if lines!=text.splitlines() else None
        return super().transform(method,raw,job)

    def preview(self,raw,job,path):
        f=d.invoice('\n'.join(raw.decode('utf-8-sig').splitlines()))
        unit=' '+job['currency14'] if job.get('currency14') else ''
        return '{invoice} · {subtotal} + {tax} = {total}'.format(**f)+unit+' · draft only'


REGISTRY={'analysis':Profile(),'debug':Python(),'research':Research(),'invoice':Billing()}
