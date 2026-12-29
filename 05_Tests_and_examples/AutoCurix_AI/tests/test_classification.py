import pandas as pd
import pytest
from phoenix.classification import MODELS, train_classifier

@pytest.mark.parametrize('model',MODELS)
def test_models(model):
    if model in ("xgboost", "lightgbm", "catboost"): pytest.importorskip(model)
    df=pd.DataFrame({'x':range(60),'city':['a','b','c']*20,'y':[0,1]*30})
    r=train_classifier(df,'y',model=model)
    assert r['model']==model and 0<=r['macro_f1']<=1
    assert sum(map(sum,r['confusion_matrix']))==r['test_rows']==15

def test_invalid_model():
    with pytest.raises(ValueError,match='Unsupported classifier'):
        train_classifier(pd.DataFrame(),'y',model='invalid')
