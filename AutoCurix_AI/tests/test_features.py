import numpy as np
import pandas as pd
import pytest
from phoenix.preprocessing import prepare_split, summarize
from phoenix.features import balance_training
from phoenix.classification import train_classifier
from phoenix.regression import train_regressor

@pytest.fixture
def frame():
    return pd.DataFrame({'a':np.arange(40,dtype=float),'b':np.sin(np.arange(40)), 'y':[0]*30+[1]*10})

@pytest.mark.parametrize('method',['select','pca'])
def test_reduction(frame,method):
    r=summarize(frame,'y',reduction=method,feature_count=1)
    assert r['feature_count']==len(r['feature_names'])==1
    assert train_classifier(frame,'y',reduction=method,feature_count=1)['test_rows']==10

@pytest.mark.parametrize('method',['over','under'])
def test_balance(frame,method):
    _,x,t,y,z=prepare_split(frame,'y',balance=method)
    assert y.value_counts().nunique()==1 and len(t)==len(z)==10
    assert len(x)==len(y)

def test_knn_power(frame):
    frame.loc[0,'a']=np.nan
    _,x,t,_,_=prepare_split(frame,'y',imputation='knn',power=True)
    assert np.isfinite(x).all() and np.isfinite(t).all()

def test_regression(frame):
    frame['y']=frame.a*3+1
    assert train_regressor(frame,'y',reduction='select',feature_count=1)['r2']>.99
    with pytest.raises(ValueError,match='classification only'): prepare_split(frame,'y',task='regression',balance='over')

@pytest.mark.parametrize('method,count',[('pca',3),('select',0),('none',1)])
def test_invalid(frame,method,count):
    with pytest.raises(ValueError): prepare_split(frame,'y',reduction=method,feature_count=count)

def test_train_only(frame):
    p,x,t,y,z=prepare_split(frame,'y',reduction='pca',feature_count=1)
    assert p.phoenix_reducer_.n_samples_==len(y)==30
