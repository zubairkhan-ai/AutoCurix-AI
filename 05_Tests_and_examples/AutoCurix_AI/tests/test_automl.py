import numpy as np
import pandas as pd
import pytest
from phoenix.automl import search_models
from phoenix.preprocessing import summarize

@pytest.mark.parametrize('task',['classification','regression'])
def test_search(task):
    x=np.arange(40)
    df=pd.DataFrame({'x':x,'y':x%2 if task=='classification' else x*3+100})
    r=search_models(df,'y',task)
    assert len(r['candidates'])==7
    assert r['train_rows']==30 and r['test_rows']==10
    assert r['candidates'][0]['rank']==1
    assert r['fit_scope']=='cv_fold_training_only'

def test_invalid_folds():
    with pytest.raises(ValueError): search_models(pd.DataFrame(),'y',folds=6)

def test_conflicting_rows():
    with pytest.raises(ValueError,match='conflicting'):
        search_models(pd.DataFrame({'x':list(range(20))*2,'y':[0]*20+[1]*20}),'y')

def test_perfect_separation():
    df=pd.DataFrame({'x':np.arange(40),'perfect':np.arange(40)%2,'y':np.arange(40)%2})
    with np.errstate(divide='raise',invalid='raise'):
        r=summarize(df,'y',reduction='select',feature_count=1)
    assert any(d['issue']=='infinite_selection_score' for d in r['selection_diagnostics'])

from phoenix.automl import logistic_grid

def test_legacy_regularization_grid():
    class Legacy:
        def __init__(self, C=1): pass
    assert logistic_grid(Legacy)=={'model__C':[.1,1.,10.]}

def test_new_regularization_grid():
    class Modern:
        def __init__(self, alpha=1, C='deprecated'): pass
    assert logistic_grid(Modern)=={'model__alpha':[10.,1.,.1]}

def test_unknown_regularization_api():
    class Unknown: pass
    with pytest.raises(ValueError,match='Unsupported'): logistic_grid(Unknown)

@pytest.mark.parametrize('task',['classification','regression'])
def test_random_budget(task):
    x=np.arange(40)
    df=pd.DataFrame({'x':x,'y':x%2 if task=='classification' else x*3+100})
    r=search_models(df,'y',task,method='random',budget=3,expanded=True,imputation='knn')
    assert r['evaluated_candidates']==3 and r['failed_candidates']==0
    assert r['candidates']==search_models(df,'y',task,method='random',budget=3,expanded=True,imputation='knn')['candidates']

def test_expanded_regression():
    x=np.arange(40)
    r=search_models(pd.DataFrame({'x':x,'y':3*x+100}),'y','regression',expanded=True)
    assert r['evaluated_candidates']==10
    assert r['best_parameters']['model']=='LinearRegression'

def test_grid_budget():
    x=np.arange(40)
    with pytest.raises(ValueError,match='budget'):
        search_models(pd.DataFrame({'x':x,'y':x%2}),'y',budget=2)

@pytest.mark.parametrize('task',['classification','regression'])
def test_bayesian(task):
    x=np.arange(40)
    df=pd.DataFrame({'x':x,'y':x%2 if task=='classification' else 3*x+100})
    r=search_models(df,'y',task,method='bayesian',budget=5,expanded=True)
    assert 1<=r['evaluated_candidates']<=5
    assert r['failed_candidates']==0
    assert r['refit_failures']==[]
    assert r['candidates']==search_models(df,'y',task,method='bayesian',budget=5,expanded=True)['candidates']
