import numpy as np
import pandas as pd
import pytest
from phoenix.preprocessing import prepare_split, summarize

@pytest.fixture
def frame():
    return pd.DataFrame({'age':[float(i) for i in range(40)],'city':['A','B']*20,'target':[0,1]*20})

@pytest.mark.parametrize('scaling',['none','standard','minmax','robust'])
def test_scaling(frame,scaling):
    _,tr,te,ytr,yte=prepare_split(frame,'target',scaling=scaling)
    assert tr.shape==(30,3) and te.shape==(10,3)

@pytest.mark.parametrize('imputation',['mean','median','most_frequent'])
def test_imputation(frame,imputation):
    frame.loc[0,'age']=np.nan
    frame.loc[1,'city']=None
    _,tr,te,*_=prepare_split(frame,'target',imputation=imputation)
    assert np.isfinite(tr).all() and np.isfinite(te).all()

def test_train_only(frame):
    prep,tr,te,ytr,yte=prepare_split(frame,'target')
    assert prep.named_transformers_['num'].named_steps['impute'].statistics_[0]==frame.loc[ytr.index,'age'].median()
    assert abs(tr[:,0].mean())<1e-10
    assert not set(ytr.index)&set(yte.index)

def test_ordinal(frame):
    assert summarize(frame,'target',encoding='ordinal')['feature_count']==2

def test_unknown_category(frame):
    frame['city']=[str(i) for i in range(40)]
    prep,tr,te,*_=prepare_split(frame,'target',encoding='ordinal')
    assert (te[:,1]==-1).all()

def test_missing_target(frame):
    frame.loc[0,'target']=np.nan
    with pytest.raises(ValueError): prepare_split(frame,'target')

def test_all_missing(frame):
    frame['age']=np.nan
    with pytest.raises(ValueError,match='All-missing'): prepare_split(frame,'target')

def test_preservation(frame):
    before=frame.copy(deep=True)
    prepare_split(frame,'target')
    pd.testing.assert_frame_equal(frame,before)
