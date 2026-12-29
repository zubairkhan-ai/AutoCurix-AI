import numpy as np
import pandas as pd
import pytest
from phoenix.automl import search_models
from phoenix.fold_features import FoldReducer,FoldSMOTE
from phoenix.preprocessing import prepare_split

def data(n=1000):
    rng=np.random.default_rng(42)
    x=rng.normal(size=(n,4)); y=(x[:,0]+x[:,1]>1.5).astype(int)
    return pd.DataFrame(dict(a=x[:,0],b=x[:,1],c=x[:,2],d=x[:,3],y=y))

@pytest.mark.parametrize('method',['grid','random','bayesian'])
def test_fold_search(method):
    r=search_models(data(),'y',method=method,budget=7,reduction='pca',feature_count=2,balance='smote')
    assert r['failed_candidates']==0 and r['test_rows']==250


def test_fold_audit(monkeypatch):
    seen=[]; original=FoldReducer.fit
    def audit(self,X,y=None):
        seen.append(len(X)); return original(self,X,y)
    monkeypatch.setattr(FoldReducer,'fit',audit)
    search_models(data(),'y',method='random',budget=2,reduction='select',feature_count=2)
    assert seen.count(500)==6 and seen.count(750)==1

def test_smote_training_only():
    df=data(); _,a,b,c,d=prepare_split(df,'y',balance='smote')
    assert len(b)==len(d)==250 and c.value_counts().nunique()==1 and len(a)>750

def test_smote_fold_audit(monkeypatch):
    seen=[]; original=FoldSMOTE.fit_resample
    def audit(self,X,y):
        seen.append(len(y)); return original(self,X,y)
    monkeypatch.setattr(FoldSMOTE,'fit_resample',audit)
    search_models(data(),'y',method='random',budget=2,balance='smote')
    assert seen.count(500)==6 and seen.count(750)==1

def test_invalid():
    with pytest.raises(ValueError,match='numeric'): search_models(data().assign(cat='a'),'y',balance='smote')
    with pytest.raises(ValueError,match='classification'): search_models(data(),'y',task='regression',balance='smote')
    with pytest.raises(ValueError,match='Feature count'): FoldReducer('pca',99).fit(np.ones((4,2)))
    with pytest.raises(ValueError,match='two training'): FoldSMOTE().fit_resample(np.ones((4,2)),[0,0,0,1])

def test_large_search():
    r=search_models(data(20000),'y',method='random',budget=1,reduction='select',feature_count=2)
    assert r['train_rows']==15000 and r['test_rows']==5000 and r['failed_candidates']==0
