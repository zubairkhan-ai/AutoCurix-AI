"""Bounded local recovery. Rank methods, never copy prior answers or approvals."""
import ast
import csv
import io
import re
from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256

from . import discovery as d

ENCODING = 'Decode marked UTF-16'
DELIMITERS = {'Read semicolon CSV': ';', 'Read tab-separated CSV': '\t', 'Read pipe-separated CSV': '|'}
CODE = 'Change one arithmetic operator'
SEARCH = 'Match singular and plural terms'
MONEY = 'Parse grouped invoice amounts'
METHODS = {'analysis': list(DELIMITERS), 'debug': [CODE], 'research': [SEARCH], 'invoice': [MONEY]}
LIMIT = 512_000


def observations(records):
    """Require the downstream audit, including for failed or partial workflows."""
    for row in records:
        for stage in row['stages']:
            plan = stage.get('recovery12')
            if not plan or not plan.get('method') or stage.get('reused_from'):
                continue
            if stage.get('status') not in ('checked', 'failed'):
                continue
            audit = next((t for t in row['stages'] if t.get('after') == [stage['id']]
                          and t['tool'] in ('summary','test','report','audit')), None)
            if stage['status']=='checked' and (not audit or audit['status'] not in ('checked','failed')):
                continue
            yield stage, stage['status']=='checked' and audit['status']=='checked'


def dashboard(records):
    data = defaultdict(Counter)
    for stage, ok in observations(records):
        plan = stage['recovery12']
        stat = data[stage['domain'],plan['method']]
        stat['attempts'] += 1
        stat['verified'] += int(ok)
        stat['transfers'] += int(bool(plan['transfer']))
    return [dict(domain=domain, method=method, **counts)
            for (domain,method),counts in sorted(data.items())]


def rank(stage, records, methods):
    """Weight local outcomes twice. Transfer only the shared decoder on BOM evidence."""
    ranks = []
    for method in methods:
        wins = losses = 0
        peers = set()
        for old, ok in observations(records):
            if old['recovery12']['method'] != method:
                continue
            local = old['domain'] == stage['domain']
            if not local and method != ENCODING:
                continue
            if ok:
                wins += 2 if local else 1
                if not local:
                    peers.add(old['domain'])
            else:
                losses += 2 if local else 1
        ranks.append(dict(method=method, score=round((wins+2)/(wins+losses+4),4),
                          transfer=sorted(peers), wins=wins, losses=losses))
    return sorted(ranks,key=lambda x:-x['score'])


def table(text, sep):
    reader = csv.reader(io.StringIO(text,newline=''),delimiter=sep,strict=True)
    rows = []
    for row in reader:
        if not row:
            continue
        if len(rows)>=10001 or not 2<=len(row)<=250 or (rows and len(row)!=len(rows[0])):
            raise ValueError('Review row widths and separators.')
        rows.append(row)
    if len(rows)<2:
        raise ValueError('Include a header and data.')
    return rows


class Ambiguous(ValueError):
    pass


def code_patch(text, tests):
    if len(text)>8000 or len({tuple(t[:-1]) for t in tests})<2 or any(len(t)!=3 for t in tests):
        return None
    tree = ast.parse(text)
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return None
    fn=tree.body[0]
    if (len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return) or fn.decorator_list or
            fn.returns or len(fn.args.args)!=2 or any(a.annotation for a in fn.args.args)):
        return None
    expr=fn.body[0].value
    if not (isinstance(expr,ast.BinOp) and type(expr.op) in d.OPS and
            isinstance(expr.left,ast.Name) and isinstance(expr.right,ast.Name) and
            {expr.left.id,expr.right.id}=={a.arg for a in fn.args.args}):
        return None
    # Independent arithmetic oracle, followed by the normal bounded AST verifier.
    valid=[]
    for op,calc in d.OPS.items():
        try:
            reverse=expr.left.id!=fn.args.args[0].arg
            if all(calc(b,a)==y if reverse else calc(a,b)==y for a,b,y in tests):
                valid.append(op)
        except ArithmeticError:
            continue
    if len(valid)>1:
        raise Ambiguous('Multiple arithmetic operators pass. Add a distinguishing example.')
    if len(valid)!=1 or valid[0]==type(expr.op):
        return None
    expr.op=valid[0]()
    patch=ast.unparse(tree)
    d.inspect_code(patch,tests)
    return patch.encode()


def research_words(goal,name):
    return set(re.findall(r'\w{3,}',goal.lower().replace(name.lower(),'')))-set(
        'the for and from report search document research pdf find about create write'.split())


def variants(words):
    return {w[:-1] if w.endswith('s') else w+'s' for w in words
            if w.isascii() and w.isalpha() and len(w)>=4 and not w.endswith(('ss','us','is'))}


def matching(raw, words):
    return any(words.intersection(re.findall(r'\w+',line[:600].lower()))
               for line in raw.decode('utf-8-sig').splitlines())


def amounts(text):
    # Only remove thousands commas in complete money fields. Never infer a missing total.
    pattern=r'(?im)^([ \t]*(?:subtotal|tax|total)[ \t]*[:#][ \t]*)(\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?)([ \t]*\r?)$'
    converted=re.sub(pattern,lambda m:m[1]+m[2].replace(',','')+m[3],text)
    if converted==text:
        raise ValueError('No unambiguous thousands grouping.')
    return converted.encode()


def transform(method, raw, job):
    if method==ENCODING:
        if not raw.startswith((b'\xff\xfe',b'\xfe\xff')) or raw[:4] in (b'\xff\xfe\x00\x00',b'\x00\x00\xfe\xff'):
            raise ValueError('Missing UTF-16 byte order mark.')
        text=raw.decode('utf-16')
        if '\x00' in text:
            raise ValueError('Unexpected binary input.')
        return text.encode()
    text=raw.decode('utf-8-sig')
    if method in DELIMITERS:
        rows=table(text,DELIMITERS[method])
        buffer=io.StringIO(newline='')
        csv.writer(buffer).writerows(rows)
        if rows!=table(buffer.getvalue(),','):
            raise ValueError('Cell round-trip failed.')
        return buffer.getvalue().encode()
    if method==CODE:
        return code_patch(text,job['examples'])
    if method==MONEY:
        return amounts(text)
    if method==SEARCH:
        words=research_words(job['goal'],job['name'])
        if words and not matching(raw,words) and matching(raw,variants(words)):
            return raw
    return None


def check_candidate(raw, job, method):
    tool=job['tool']
    if tool=='analysis':
        d.profile(raw)
    elif tool=='debug':
        d.inspect_code(raw.decode('utf-8-sig'),job['examples'])
    elif tool=='invoice':
        d.invoice('\n'.join(raw.decode('utf-8-sig').splitlines()))
    elif tool=='research':
        words=research_words(job['goal'],job['name'])
        if method==SEARCH:
            words=variants(words)
        d.check(matching(raw,words) if words else raw.strip(),'No matching text.')


def prepare(stage, raw, records, training):
    """Propose only a unique, checked transformation for the top local source."""
    job=stage['options'][0]
    tool=stage['tool']
    if (not raw or len(raw)>LIMIT or training or tool not in METHODS or job['url'] or
            job['name'].lower().endswith(('.pdf','.html')) or
            stage['goal'].lower().startswith('research summary of ')):
        return raw
    if tool=='invoice':
        text=raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')
        for label in ('invoice(?: id| number)?','subtotal','tax','total'):
            if len(re.findall(r'(?im)^[ \t]*'+label+r'[ \t]*[:#]',text))>1:
                stage['clarify12']='Duplicate invoice field. Reconcile all amounts and identifiers.'
                return raw
    try:
        check_candidate(raw,job,None)
        return raw
    except (ValueError,ArithmeticError,SyntaxError,csv.Error,RecursionError) as exc:
        cause=str(exc)[:140]
    marked=raw.startswith((b'\xff\xfe',b'\xfe\xff'))
    methods=[ENCODING] if marked else METHODS[tool]
    if tool=='analysis' and not marked:
        # Never reinterpret malformed rows under an existing comma header.
        if b',' in raw.splitlines()[0]:
            return raw
    if tool=='debug' and (job.get('generated_cases') or not job['examples']) and not marked:
        return raw
    ranked=rank(stage,records,methods)
    candidates=[]
    for item in ranked:
        try:
            result=transform(item['method'],raw,job)
            if result:
                check_candidate(result,job,item['method'])
                candidates.append((item,result))
        except Ambiguous as exc:
            stage['clarify12']=str(exc)
            return raw
        except (ValueError,ArithmeticError,SyntaxError,csv.Error,RecursionError):
            continue
    if len(candidates)>1:
        stage['clarify12']='Ambiguous separators. Export a comma CSV with clear headers.'
        return raw
    if not candidates:
        return raw
    item,result=candidates[0]
    if item['losses']>=4 and item['losses']>item['wins']:
        stage['clarify12']='Repeated verification failures. Review the input or select another source.'
        return raw
    plan=dict(item,cause=cause,confidence='review',digest=sha256(result).hexdigest(),
              alternatives=[x['method'] for x in ranked if x!=item],
              preview=result.decode() if item['method']==CODE else '')
    stage['recovery12']=plan
    job['method12']=item['method']
    job['expected12']=plan['digest']
    return result


def apply(job,raw):
    result=transform(job['method12'],raw,job)
    d.check(result and sha256(result).hexdigest()==job['expected12'],'Recovery changed. Rebuild the plan.')
    check_candidate(result,job,job['method12'])
    return result


def verify(job,raw,out):
    """Independent postconditions on the approved in-memory view."""
    tool=job['tool']
    if tool=='analysis':
        rows=table(raw.decode('utf-8-sig'),',')
        d.check(out['rows']==len(rows)-1 and [c['column'] for c in out['columns']]==rows[0]
                and all(c['missing']==sum(not row[i].strip() for row in rows[1:])
                        for i,c in enumerate(out['columns'])),'CSV audit failed.')
        for i,col in enumerate(out['columns']):
            values=[float(r[i]) for r in rows[1:] if re.fullmatch(r'[-+]?\d{1,25}(?:\.\d+)?',r[i].strip())]
            total=0.
            for value in values:
                total+=value
            expected=round(total/len(values),6) if values else None
            d.check(col.get('numeric')==len(values) and col.get('numeric_mean')==expected,'CSV audit failed.')
    elif tool=='debug':
        verified=d.inspect_code(raw.decode('utf-8-sig'),job['examples'])
        d.check(out.get('executed') is False and out.get('syntax')==verified['syntax'],'Code scope audit failed.')
        d.check(out['code']==raw.decode('utf-8-sig') and out['examples_passed']==len(job['examples']),
                'Code audit failed.')
        if job['method12']==CODE:
            out['repair_method']=CODE
    elif tool=='research':
        lines=raw.decode('utf-8-sig').splitlines()
        d.check(out.get('references'),'No cited passage to audit.')
        for ref in out['references']:
            n=int(ref['location'].split()[-1])
            d.check(ref['reference']==job['name'] and 1<=n<=len(lines) and
                    lines[n-1][:600]==ref['quote'],'Source line audit failed.')
    else:
        fields=out['fields']
        original=d.invoice('\n'.join(raw.decode('utf-8-sig').splitlines()))
        d.check(all(fields.get(key)==value for key,value in original.items()) and
                fields.get('currency')==job.get('currency14') and
                (not fields.get('currency') or fields['currency']+' '+fields['total'] in out['body']),
                'Invoice source audit failed.')
        d.check(Decimal(fields['subtotal'])+Decimal(fields['tax'])==Decimal(fields['total'])
                and fields['invoice'] in out['subject'] and fields['total'] in out['body']
                and out['sent'] is False and 'X-Unsent: 1' in out['draft'],'Invoice audit failed.')


def retry_guard(stage,prior):
    """A linked retry must change evidence or strategy after a deterministic failure."""
    if prior['status']!='failed' or not stage.get('options') or not prior.get('sources'):
        return
    job=stage['options'][0]
    previous=prior['sources'][0]
    if not job.get('digest') or previous.get('digest')!=job['digest'] or job['name']!=previous['name']:
        return
    advice=stage['advice']
    if stage.get('recovery12') and job.get('method12')!=previous.get('method12'):
        advice['message']='Review a different local correction. '+advice['message']
        job['repair_once']=False
        stage['strategy']=job['method12']
        return
    cause=prior.get('diagnosis',{}).get('cause')
    unchanged=(job.get('method12') or cause in ('CSV structure','Missing evidence','Invoice discrepancy')
               or (cause in ('Python syntax','Example mismatch') and previous.get('repair_once')))
    if unchanged:
        message='This check already failed on the same input. '+prior.get('strategy','Review the source.')+' Change the file, choose an alternate source or build a revised goal.'
        advice.update(confidence='clarify',message=message)
        stage['strategy']=message


def explain(stage):
    advice=stage['advice']
    if stage.get('clarify12'):
        advice.update(confidence='clarify',message=stage['clarify12'])
    plan=stage.get('recovery12')
    if plan and advice['confidence']!='clarify':
        advice.update(confidence='confirm',message=plan['method']+
                      ' in memory. Source unchanged. '+advice['message'])
        advice['alternatives'].insert(0,'Correct the original input separately and rebuild, or select another source.')


def blockers(stage,deps):
    """Keep originating failures when several dependency branches converge."""
    roots={}
    for dep in deps:
        if dep['status']=='failed':
            roots[dep['id']]=dict(id=dep['id'],domain=dep['domain'],**dep['diagnosis'])
        for root in dep.get('blocked_by',[]):
            roots[root['id']]=root
    if roots:
        stage['blocked_by']=list(roots.values())
        stage['error']='Waiting for failed checks · '+', '.join(
            str(k)+' '+v['cause'] for k,v in roots.items())
