"""Small arithmetic repairs and bounded, unambiguous Python draft extraction."""
import ast
import json
import re
import textwrap


def local_candidate(source, tests, inspect):
    """Try changing one binary operator in a two-argument return. Never run the file."""
    if len(tests)<3:
        return None
    try:
        tree=ast.parse(source)
    except (ValueError,SyntaxError,RecursionError):
        return None
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return None
    fn=tree.body[0]
    if (len(fn.args.args)!=2 or fn.args.defaults or fn.args.vararg or fn.args.kwarg or
            fn.args.kwonlyargs or fn.args.posonlyargs or fn.decorator_list or fn.returns or
            any(a.annotation for a in fn.args.args) or len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return)):
        return None
    value=fn.body[0].value
    if not (isinstance(value,ast.BinOp) and isinstance(value.left,ast.Name)
            and isinstance(value.right,ast.Name) and
            {value.left.id,value.right.id}=={a.arg for a in fn.args.args}):
        return None
    candidates=[]
    original=type(value.op)
    if original not in (ast.Add,ast.Sub,ast.Mult,ast.Div,ast.FloorDiv,ast.Mod):
        return None
    for op in (ast.Add,ast.Sub,ast.Mult,ast.Div):
        if op==original:
            continue
        value.op=op()
        try:
            result=inspect(ast.unparse(tree),tests)
        except (ValueError,ArithmeticError,SyntaxError):
            continue
        candidates.append(result)
    if len(candidates)==1:
        return dict(candidates[0],repair_method='Local operator repair')
    return None


def python_source(reply):
    """Accept plain source, one fenced block or a code-only JSON reply."""
    if not isinstance(reply,str) or not reply.strip() or len(reply)>32000:
        raise ValueError('Empty or oversized Python draft. Request one short function.')
    text=reply.strip().lstrip('\ufeff')
    if text.startswith('{'):
        try:
            obj=json.loads(text)
        except ValueError:
            obj=None
        if isinstance(obj,dict) and set(obj)=={'code'} and isinstance(obj['code'],str):
            text=obj['code'].strip()
    markers=list(re.finditer(r'(?m)^[ \t]*(?:`{3}|~{3})[^\n]*',text))
    if markers:
        block=re.search(r'(?ims)^[ \t]*(`{3}|~{3})[ \t]*(?:python3?|py)?[ \t]*\r?\n(.*?)^[ \t]*\1[ \t]*\r?$',text)
        if len(markers)!=2 or not block:
            raise ValueError('Expected one complete Python code block. Review the request and retry.')
        text=textwrap.dedent(block[2]).strip()
    if not text or len(text)>8000:
        raise ValueError('The Python draft must contain 1 to 8,000 characters.')
    return text
