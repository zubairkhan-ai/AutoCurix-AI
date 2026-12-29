import pandas as pd
import pytest
from phoenix.regression import train_regressor

@pytest.fixture
def frame():
    return pd.DataFrame({'x':range(40),'y':[2*x+3 for x in range(40)]})

@pytest.mark.parametrize('model',['linear_regression','ridge','lasso','elastic_net','decision_tree','random_forest','extra_trees','gradient_boosting','svr','knn'])
def test_models(frame,model):
    r=train_regressor(frame,'y',model=model)
    assert r['train_rows']==30 and r['test_rows']==10 and r['rmse']>=0
    assert r['fit_scope']=='training_only'
    if model=='linear_regression': assert r['r2']>0.999

def test_bad_target(frame):
    with pytest.raises(ValueError): train_regressor(frame.assign(y='bad'),'y')

def test_unknown_model(frame):
    with pytest.raises(ValueError): train_regressor(frame,'y',model='bad')

def test_infinite_target(frame):
    frame['y']=frame['y'].astype(float)
    frame.loc[0,'y']=float('inf')
    with pytest.raises(ValueError): train_regressor(frame,'y')
