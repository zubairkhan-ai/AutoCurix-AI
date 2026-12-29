import numpy as np
import pandas as pd
import pytest
from phoenix.unsupervised import explore

@pytest.fixture
def data():
    rng=np.random.default_rng(42)
    return pd.DataFrame(np.vstack([rng.normal(-5,.2,(20,2)),rng.normal(5,.2,(20,2))]),columns=['x','y'])

@pytest.mark.parametrize('model',['kmeans','dbscan','agglomerative','gmm','isolation_forest','lof'])
def test_models(data,model):
    r=explore(data,model=model,clusters=2)
    assert sum(r['label_counts'].values())==40
    assert len(r['labels'])==40
    if model in ('kmeans','gmm','agglomerative'): assert r['silhouette']>.8
    if model in ('isolation_forest','lof'): assert r['anomaly_count']==r['label_counts'].get('-1',0)

def test_exclude(data):
    assert explore(data,exclude=['y'])['features']==['x']

@pytest.mark.parametrize('options',[{'model':'bad'},{'clusters':1},{'contamination':0},{'exclude':['bad']}])
def test_invalid(data,options):
    with pytest.raises(ValueError): explore(data,**options)

def test_missing(data):
    data['x']=np.nan
    with pytest.raises(ValueError): explore(data)

def test_lof_outlier():
    x=pd.DataFrame({'x':list(np.linspace(0,1,39))+[100.]})
    assert explore(x,model='lof')['labels'][-1]==-1
