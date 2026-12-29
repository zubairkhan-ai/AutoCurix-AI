import pytest
import pandas as pd
from phoenix.boosting import BOOSTERS
from phoenix.classification import train_classifier
from phoenix.regression import train_regressor
from phoenix.automl import search_models

@pytest.mark.parametrize('name', BOOSTERS)
def test_boosting_models(name):
    pytest.importorskip(name)
    df=pd.DataFrame({'x':range(40),'label':['low']*20+['high']*20})
    result=train_classifier(df,'label',model=name)
    assert result['accuracy']>=.8
    assert set(result['classes'])=={'low','high'}
    df['label']=df.x*3+100
    assert train_regressor(df,'label',model=name)['r2']>.7

@pytest.mark.parametrize('task', ['classification','regression'])
def test_boosting_search(task):
    for name in BOOSTERS: pytest.importorskip(name)
    df=pd.DataFrame({'x':range(40),'label':(['low']*20+['high']*20) if task=='classification' else [i*3 for i in range(40)]})
    result=search_models(df,'label',task=task,boosting=True)
    assert result['evaluated_candidates']==10
    assert result['failed_candidates']==0
