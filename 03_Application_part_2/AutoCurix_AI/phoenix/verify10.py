"""Bounded numeric checks. Never import or run a submitted program."""
import ast
import operator

CMP = {ast.Lt:operator.lt, ast.LtE:operator.le, ast.Gt:operator.gt,
       ast.GtE:operator.ge, ast.Eq:operator.eq, ast.NotEq:operator.ne}


def verify(fn, tests, evaluate, numeric):
    if sum(1 for _ in ast.walk(fn)) > 256:
        raise ValueError('Use a shorter function for example checks.')
    allowed = (ast.FunctionDef, ast.arguments, ast.arg, ast.Assign, ast.Return, ast.If,
               ast.Compare, ast.Name, ast.Constant, ast.Load, ast.Store, ast.BinOp,
               ast.UnaryOp, ast.USub, ast.Add, ast.Sub, ast.Mult, ast.Div,
               ast.Mod, ast.FloorDiv, ast.For, ast.Call, ast.AugAssign, *CMP)
    if any(not isinstance(n, allowed) for n in ast.walk(fn)):
        raise ValueError('Use numeric assignments, simple comparisons and arithmetic returns only.')

    for node in ast.walk(fn):
        if isinstance(node,ast.Call) and not any(isinstance(loop,ast.For) and loop.iter is node
                and isinstance(node.func,ast.Name) and node.func.id=='range' and not node.keywords
                and 1<=len(node.args)<=3 for loop in ast.walk(fn)):
            raise ValueError('Only range loops are supported.')
        if isinstance(node,ast.Name) and node.id=='range' and isinstance(node.ctx,ast.Store):
            raise ValueError('Do not shadow range.')
    if any(isinstance(n,ast.For) for n in ast.walk(fn)) and any(a.arg=='range' for a in fn.args.args):
        raise ValueError('Do not shadow range.')

    def block(statements, env):
        nonlocal budget
        for stmt in statements:
            budget-=1
            if budget<0:
                raise ValueError('Example work limit reached.')
            if isinstance(stmt,ast.For) and isinstance(stmt.target,ast.Name) and isinstance(stmt.iter,ast.Call) and not stmt.orelse:
                args=[evaluate(a,env) for a in stmt.iter.args]
                if any(type(v)!=int for v in args):
                    raise ValueError('Use integer range bounds.')
                values=range(*args)
                if len(values)>256:
                    raise ValueError('Use at most 256 loop iterations.')
                for value in values:
                    env[stmt.target.id]=value
                    result=block(stmt.body,env)
                    if result is not None:
                        return result
                continue
            if isinstance(stmt,ast.AugAssign) and isinstance(stmt.target,ast.Name):
                expr=ast.BinOp(left=stmt.target,op=stmt.op,right=stmt.value)
                env[stmt.target.id]=evaluate(expr,env)
                continue
            if isinstance(stmt, ast.Return):
                return evaluate(stmt.value,env)
            if isinstance(stmt, ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):
                env[stmt.targets[0].id] = evaluate(stmt.value,env)
                continue
            if isinstance(stmt, ast.If) and isinstance(stmt.test,ast.Compare) and len(stmt.test.ops)==1:
                test = stmt.test
                ok = CMP[type(test.ops[0])](evaluate(test.left,env),evaluate(test.comparators[0],env))
                visited.add((id(stmt),bool(ok)))
                result = block(stmt.body if ok else stmt.orelse,env)
                if result is not None:
                    return result
                continue
            raise ValueError('Unsupported statement at line '+str(stmt.lineno))

    visited=set()
    budget=12000
    for i, case in enumerate(tests,1):
        if len(case)!=len(fn.args.args)+1:
            raise ValueError('Incorrect example length.')
        env={a.arg:numeric(v) for a,v in zip(fn.args.args,case[:-1])}
        actual=block(fn.body,env)
        if actual!=numeric(case[-1]):
            raise ValueError(f'Example failed. Case {i} expected {case[-1]}, got {actual}.')
    return dict(scope='examples', distinct_inputs=len({tuple(row[:-1]) for row in tests}),
                branches_checked=len(visited),branches_total=2*sum(isinstance(n,ast.If) for n in ast.walk(fn)))


def repair(code, tests, inspect):
    if len(tests)<3:
        return None
    try:
        tree=ast.parse(code)
    except SyntaxError:
        return None
    if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef):
        return None
    fn=tree.body[0]
    if len(fn.body)==1 and isinstance(fn.body[0],ast.Return):
        return None
    nodes=[n for n in ast.walk(fn) if isinstance(n,(ast.BinOp,ast.Compare,ast.AugAssign))]
    if len(nodes)>10:
        return None
    matches=[]
    for node in nodes:
        comparison=isinstance(node,ast.Compare)
        if comparison and len(node.ops)!=1:
            continue
        original=node.ops[0] if comparison else node.op
        for typ in (CMP if comparison else (ast.Add,ast.Sub,ast.Mult,ast.Div)):
            if typ is type(original):
                continue
            if comparison:
                node.ops[0]=typ()
            else:
                node.op=typ()
            try:
                matches.append(inspect(ast.unparse(tree),tests))
            except (SyntaxError,ValueError,ArithmeticError):
                pass
            finally:
                if comparison:
                    node.ops[0]=original
                else:
                    node.op=original
            if len(matches)>1:
                return None
    if matches:
        return dict(matches[0],repair_method='Local multi-statement repair')
