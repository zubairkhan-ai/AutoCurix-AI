"""Bounded language and evidence helpers for Studio. No model or network calls."""
import ast
import operator
import re


FILE=re.compile(r'(?<![\w.-])[\w-][\w.-]*\.(?:csv|py|html|md|txt|pdf)\b',re.I)
RECAP=re.compile(r'(?i)^(?:explain (?:the |these )?results?(?: in simple words)?|what happened|show (?:the )?(?:last )?results?|summari[sz]e (?:the )?(?:last )?(?:run|results)|what failed|why did (?:it|this) fail|kya hua|result samjhao|kyun fail hua)[?.! ]*$')
RETRY=re.compile(r'(?i)^(?:fix (?:this|it|this problem)|try again|retry|dobara koshish karo|isko theek karo)[?.! ]*$')
REPEAT=re.compile(r'(?i)^(?:use the same file again|repeat (?:that|it)|same file dobara use karo)[?.! ]*$')
DOCUMENTS=('.pdf','.txt','.md','.html')


def cases(goal,raw=None):
    """Independent expected values come from the requested operation or function name."""
    operations=[(r'add|addition|sum|plus|jama',operator.add),
                (r'subtract|subtraction|minus|difference',operator.sub),
                (r'multiply|multiplication|product',operator.mul),
                (r'divide|division|quotient',operator.truediv)]
    def ops(text):
        return [op for words,op in operations if re.search(r'\b(?:'+words+r')\b',text.replace('_',' '),re.I)]
    found=ops(FILE.sub('',goal))
    if raw and len(raw)<=8000:
        try:
            tree=ast.parse(raw.decode('utf-8-sig'))
        except (SyntaxError,UnicodeError,ValueError,RecursionError):
            tree=None
        if tree:
            if len(tree.body)!=1 or not isinstance(tree.body[0],ast.FunctionDef) or len(tree.body[0].args.args)!=2:
                return []
            if not found:
                found=ops(tree.body[0].name)
    if len(found)!=1:
        return []
    return [[x,y,found[0](x,y)] for x,y in [(2,3),(4,6),(-3,2),(0,7),(12,-3)]]


def local_name(text,files,prior,selected,extensions):
    explicit=FILE.findall(text)
    if explicit:
        if len(set(explicit))!=1:
            raise ValueError('Name one input per line.')
        return explicit[0]
    available=[f['name'] for f in files if f['name'].lower().endswith(extensions)]
    if selected in available:
        return selected
    previous={s['name'] for s in (prior or {}).get('stages',[]) if s.get('name') in available
              and s['status']=='checked' and not any(x.get('url') for x in s.get('sources',[]))}
    if len(previous)==1:
        return previous.pop()
    if len(available)==1:
        return available[0]
    raise ValueError('Choose a workspace file or type its name. '+(', '.join(available[:6]) or 'Use + to import a file.'))


def translate(text,files,prior,selected):
    """Canonicalize supported requests. Keep literal filenames and target capitalization."""
    t=re.sub(r'(?i)^(?:(?:please|can you|could you|kindly|now|then)\s+)+','',text).strip()
    if re.match(r'(?i)^(what|how|why|when|where|who|explain|tell me)\b',t):
        return t
    if re.search(r'(?i)\b(send|delete|publish|pay|bhejo|bhej|hatao|transfer|install)\b',t):
        raise ValueError('Separate outgoing actions from preparation. Ask for a draft or a read-only check.')
    if re.match(r'(?i)^(check python syntax|inspect module|route ticket|search document|run automl|list datasets|preprocess|generate report)\b',t):
        return t
    def name(ext):
        return local_name(t,files,prior,selected,ext)
    urdu=re.search(r'(?i)\b(karo|kro|banao|bnao|batao|hai|kya|samjhao|nikalo|likho|dhundo)\b',t)
    if re.match(r'(?i)^(?:check|verify|validate|review) (?:this |my |the )?invoice[.?!]?$',t):
        return 'Check invoice '+name(DOCUMENTS)
    if re.match(r'(?i)^debug (?:my |this )?(?:python |calculator|code)',t) and not FILE.search(t):
        return 'Debug '+name('.py')+' '+t
    if not urdu and re.search(r'(?i)\bthen\b|;|\band (?:research|debug|analyze|check invoice|draft)\b',t):
        return t
    if re.match(r'(?i)^research\s+',t) and not urdu:
        return t
    if re.search(r'(?i)\b(?:fix|repair|correct)\b.*(?:calculator|code|python|\.py\b|bug)',t) or (urdu and re.search(r'(?i)python|code|bug|\.py\b',t)):
        if re.search(r'(?i)\b(generate|likho|banao|bnao)\b',t) and not FILE.search(t):
            return 'Generate Python function '+t
        f=name('.py')
        return 'Debug '+f+' '+t.replace(f,'').strip()
    if re.search(r'(?i)\b(invoice|bill)\b',t) and (urdu or re.match(r'(?i)^(?:check|validate|verify|review)\b',t)):
        return 'Check invoice '+name(DOCUMENTS)
    if urdu and re.search(r'(?i)\be-?mail\b',t):
        return 'Draft an email from '+name(DOCUMENTS)+' '+FILE.sub('',t)
    if re.match(r'(?i)^(?:write|make|create|draft) (?:a |an )?(?:client )?e-?mail',t) and not FILE.search(t) and not re.search(r'(?i)results|summary|findings',t):
        return 'Draft an email from '+name(DOCUMENTS)+' '+t
    if re.match(r'(?i)^(?:summari[sz]e|extract key findings|create a referenced report|give me a summary)\b',t) or (urdu and re.search(r'(?i)summary|khulasa',t)):
        return 'Research summary of '+name(DOCUMENTS)
    if urdu and re.search(r'(?i)pdf|document|policy|\.md\b|\.txt\b',t):
        query=re.sub(r'(?i)\b(is|iss|mein|main|ki|ko|ka|kya|hai|pdf|document|batao|dhundo|karo|se|mujhe|policyfile)\b',' ',FILE.sub('',t))
        return 'Research '+' '.join(re.findall(r'\w+',query))+' in '+name(DOCUMENTS)
    if urdu and re.search(r'(?i)research|search',t):
        return 'Research '+re.sub(r'(?i)\b(research|search|karo|kro|par|pe)\b',' ',t).strip()
    if re.search(r'(?i)\b(?:best model|automl)\b',t):
        target=re.search(r'(?i)\btarget[ :=]+([a-z_]\w*)',t)
        if not target:
            raise ValueError('Which column should the model predict? Choose AutoML and enter the target column.')
        return 'Run AutoML search on '+name('.csv')+' with target '+target[1]
    if (urdu and re.search(r'(?i)dataset|csv|data|classifier|model|regression',t)) or re.match(r'(?i)^(?:find missing values|analy[sz]e (?:this|my) dataset)\b',t):
        goal='Analyze '+name('.csv')
        if re.search(r'(?i)\b(train|classifier|regression|regressor)\b',t):
            target=re.search(r'(?i)\btarget[ :=]+([a-z_]\w*)',t)
            if not target:
                raise ValueError('Choose a target column before training.')
            kind='regressor' if re.search('regress',t,re.I) else 'classifier'
            goal+=' then train a '+kind+' with target '+target[1]
        return goal
    return t


def excerpts(rows):
    """Pick informative lines from across the document and retain source locations."""
    items=[(loc,' '.join(line.split())[:600]) for loc,line in rows if line.strip()]
    if len(items)<=5:
        return items
    terms=[set(re.findall(r'\w{4,}',line.lower())) for _,line in items]
    from collections import Counter
    counts=Counter(word for group in terms for word in group)
    used=set()
    chosen=[]
    for _ in range(5):
        idx=max((i for i in range(len(items)) if i not in chosen),
                key=lambda i:sum(counts[w] for w in terms[i]-used)/(1+len(terms[i]))**0.5)
        chosen.append(idx)
        used.update(terms[idx])
    return [items[i] for i in sorted(chosen)]
