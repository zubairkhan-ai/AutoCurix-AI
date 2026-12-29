"""Paired missing-feature demonstration with real local datasets and training-only imputation."""
import argparse
from pathlib import Path
import json
import sys
import numpy as np
from sklearn.datasets import load_iris, load_wine
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from sklearn.model_selection import train_test_split

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phoenix.preprocessing import prepare_split


def trial(load, seed):
    data=load(as_frame=True).frame.drop_duplicates().reset_index(drop=True)
    rng=np.random.default_rng(seed)
    x=data.drop(columns=['target'])
    mask=rng.random(x.shape)<.12
    data[x.columns]=x.mask(mask)
    data=data.drop_duplicates()
    x=data.drop(columns=['target'])
    y=data.target
    tr,te,ytr,yte=train_test_split(x,y,test_size=.25,random_state=seed,stratify=y)
    if not tr.isna().any().any() or y.isna().any():
        raise RuntimeError('Fault injection invalid.')
    try:
        LogisticRegression(max_iter=1000).fit(tr,ytr)
    except ValueError as exc:
        if 'nan' not in str(exc).lower():
            raise
    else:
        raise RuntimeError('Control no longer reproduces a missing-value failure.')
    prep,train,test,labels,target=prepare_split(data,'target',seed=seed)
    if not (labels.equals(ytr) and target.equals(yte) and
            np.isfinite(train).all() and np.isfinite(test).all()):
        raise RuntimeError('Unexpected split or unresolved input.')
    stats=prep.named_transformers_['num'].named_steps['impute'].statistics_
    np.testing.assert_allclose(stats,tr.median().values)
    # Perturb only held-out features. Refitting the pipeline must leave train rows unchanged.
    changed=data.copy()
    changed.loc[te.index,x.columns]+=100
    _,again,_,same,_=prepare_split(changed,'target',seed=seed)
    np.testing.assert_allclose(again,train)
    if not same.equals(labels):
        raise RuntimeError('Training partition changed.')
    model=LogisticRegression(max_iter=1000,random_state=seed).fit(train,labels)
    return dict(dataset=load.__name__,seed=seed,train=len(labels),held_out=len(target),
                missing=int(x.isna().sum().sum()),control='NaN rejected',fit='verified',
                training_only=True,accuracy=round(accuracy_score(target,model.predict(test)),6))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',type=Path)
    args=parser.parse_args()
    results=[trial(dataset,seed) for dataset in (load_iris,load_wine) for seed in (17,29,43,67,89)]
    with args.file.open('x',encoding='utf-8') as dest:
        json.dump(results,dest,indent=2)
    for dataset in ('load_iris','load_wine'):
        samples=[r for r in results if r['dataset']==dataset]
        print(dataset,len(samples),'verified recoveries. Mean held-out accuracy',
              round(np.mean([r['accuracy'] for r in samples]),4))
