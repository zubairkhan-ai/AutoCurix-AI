"""Small supervised neural rankers fitted only on audited local observations.

SQLite is the source of truth. Weights are rebuilt deterministically from bounded
features on first use or when the training set changes. No model pickle or network.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import math
import os

from . import recovery12 as old, strategy14

DECODERS = ('Strip repeated UTF-8 marker', old.ENCODING, 'Decode marked UTF-32')
FAMILIES = {'encoding': DECODERS, 'separator': tuple(old.DELIMITERS), **strategy14.GROUPS}
WIDTH = {'encoding': 12, 'separator': 6, **dict.fromkeys(strategy14.GROUPS,8)}
MIN_PER_CLASS = 3


def features(raw, options, job=None):
    """Describe byte layout or delimiter consistency, without recording the text."""
    if tuple(options) == DECODERS:
        head = raw[:256]
        return 'encoding', [int(b == v) for b in head[:2] for v in (254,255,239,187)] + [
            round(head[i::4].count(0) / max(1,len(head[i::4])), 4) for i in range(4)]
    if tuple(options) == FAMILIES['separator']:
        lines = [s for s in raw[:4096].splitlines()[:12] if s.strip()]
        if not lines:
            return '', []
        counts = [[line.count(sep.encode()) for line in lines] for sep in old.DELIMITERS.values()]
        return 'separator', [v for nums in counts for v in
                (min(1,nums[0]/4), round(sum(n==nums[0] and n>0 for n in nums)/len(nums),4))]
    return strategy14.features(raw,options,job or {})


def samples(records):
    """Deduplicate by source, reject malformed, incomplete and conflicting labels."""
    groups = defaultdict(dict)
    for stage, ok in old.observations(records):
        digest = stage.get('sha256','')
        if not ok or not isinstance(digest,str) or len(digest)!=64:
            continue
        meta = stage['recovery12']
        for step in meta.get('trace',[]):
            group = step.get('family')
            if group not in FAMILIES or step.get('state')!='candidate':
                continue
            label = step.get('method')
            values = step.get('layout')
            if (label not in FAMILIES[group] or label not in meta.get('path',[]) or
                    not isinstance(values,list) or len(values)!=WIDTH[group] or
                    any(type(v) not in (float,int) or not 0<=v<=1 for v in values)):
                continue
            row = (tuple(values),label)
            if groups[group].setdefault(digest,row)!=row:
                groups[group][digest] = None
    return {g:tuple(sorted((key,*row) for key,row in group.items() if row is not None))
            for g,group in groups.items()}


def train(np, rows, labels):
    x = np.asarray([r[1] for r in rows], dtype=float)
    y = np.asarray([labels.index(r[2]) for r in rows])
    freq = np.bincount(y)
    weights = 1.0 / (len(labels)*freq[y])
    w = np.random.default_rng(1391).normal(0,.25,(x.shape[1],12))
    v = np.random.default_rng(823).normal(0,.25,(12,len(labels)))
    b = np.zeros(12)
    c = np.zeros(len(labels))
    targets = np.eye(len(labels))[y]
    for _ in range(180):
        h = np.tanh(x @ w + b)
        logits = h @ v + c
        probs = np.exp(logits-logits.max(axis=1,keepdims=True))
        delta = (probs/probs.sum(axis=1,keepdims=True)-targets)*weights[:,None]
        hidden = (delta @ v.T)*(1-h*h)
        v -= .25*(h.T @ delta + .001*v)
        w -= .25*(x.T @ hidden + .001*w)
        c -= .25*delta.sum(axis=0)
        b -= .25*hidden.sum(axis=0)
    return w,b,v,c


def predict(model, x):
    import numpy as np
    w,b,v,c = model
    logits = np.tanh(np.asarray(x) @ w+b) @ v+c
    p = np.exp(logits-logits.max())
    i = int(p.argmax())
    return i,float(p[i]/p.sum())


@lru_cache(maxsize=8)
def fit(rows):
    counts = Counter(row[2] for row in rows)
    labels = sorted(k for k,n in counts.items() if n>=MIN_PER_CLASS)
    state = dict(unique=len(rows),counts=dict(counts),classes=labels,status='collecting',
                 validation=0,correct=0,baseline=0,trained=0)
    if len(labels)<2:
        return state,None
    import numpy as np
    training, validation = [], []
    for label in labels:
        subset = [r for r in rows if r[2]==label]
        split = max(1,len(subset)//4)
        validation.extend(subset[:split])
        training.extend(subset[split:])
    model = train(np,training,labels)
    good = sum(labels[predict(model,row[1])[0]]==row[2] for row in validation)
    majority = Counter(r[2] for r in training).most_common(1)[0][0]
    base = sum(row[2]==majority for row in validation)
    state.update(correct=good,baseline=base,validation=len(validation),status='withheld',trained=len(training))
    if good<=base or good/len(validation)<.8:
        return state,None
    state.update(status='active')
    return state,model


class Ranker:
    def __init__(self, records):
        self.enabled = os.environ.get('AUTOCURIX_NEURAL','1')!='0'
        self.rows = samples(records) if self.enabled else {}
        self.negatives = strategy14.evidence(records)

    def get(self, group):
        if not self.enabled:
            return dict(status='disabled',unique=0),None
        try:
            return fit(self.rows.get(group,()))
        except (ImportError,ArithmeticError,ValueError,RuntimeError):
            return dict(status='unavailable',unique=len(self.rows.get(group,()))),None

    def status(self):
        return {group:self.get(group)[0] for group in FAMILIES}

    def recommend(self, group, x):
        state,model = self.get(group)
        if model is None:
            return None
        try:
            index,confidence = predict(model,x)
        except (ImportError,ArithmeticError,ValueError,RuntimeError):
            return None
        if not math.isfinite(confidence) or confidence<.75:
            return None
        return dict(method=state['classes'][index],score=round(confidence,4),
                    trained=state['trained'],validation=state['validation'],correct=state['correct'])
