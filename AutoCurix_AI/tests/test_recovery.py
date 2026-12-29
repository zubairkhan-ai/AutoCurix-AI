import pytest
from pathlib import Path
from phoenix.config import Config
from phoenix.tools import ToolEngine
from phoenix.recovery import recover, TemporaryFault

@pytest.fixture
def engine(tmp_path):
    c=Config(tmp_path); c.initialize()
    (tmp_path/'datasets'/'customers.csv').write_bytes((Path(__file__).resolve().parents[1]/'examples'/'customers.csv').read_bytes())
    return ToolEngine(c)

def test_budget(engine):
    args=dict(file_name='customers.csv',target='purchased',budget=1)
    r=recover(engine,'automl_search',args,['reduce_search_space'])
    assert r['status']=='recovered' and r['verified'] and r['retries']==1
    assert r['history'][0]['outcome']['failure_code']=='SEARCH_BUDGET_EXCEEDED' and 'method' not in args

def test_approval(engine):
    r=recover(engine,'automl_search',dict(file_name='customers.csv',target='purchased',balance='smote'))
    assert r['status']=='approval_required' and r['retries']==0

def test_smote(engine):
    r=recover(engine,'automl_search',dict(file_name='customers.csv',target='purchased',balance='smote'),['disable_smote'])
    assert r['status']=='recovered'

def test_model(engine):
    r=recover(engine,'train_classifier',dict(file_name='customers.csv',target='purchased',model='bad'),['select_supported_model'])
    assert r['status']=='recovered'

@pytest.mark.parametrize('file,target',[('../customers.csv','purchased'),('customers.csv','bad')])
def test_stop(engine,file,target):
    assert recover(engine,'train_classifier',dict(file_name=file,target=target))['status']=='stopped'

@pytest.mark.parametrize('persistent',[False,True])
def test_transient(engine,persistent):
    original=engine.registry['inspect_dataset']; calls=[]
    def injected(file_name):
        calls.append(1)
        if persistent or len(calls)==1: raise TemporaryFault()
        return original(file_name)
    engine.registry['inspect_dataset']=injected
    r=recover(engine,'inspect_dataset',dict(file_name='customers.csv'),['retry_temporary'],2)
    assert r['status']==('retry_budget_exhausted' if persistent else 'recovered')
    assert len(calls)==(3 if persistent else 2)

def test_invalid_result(engine):
    engine.registry['inspect_dataset']=lambda file_name: {}
    assert recover(engine,'inspect_dataset',dict(file_name='customers.csv'))['status']=='verification_failed'

def test_write_rejected(engine):
    with pytest.raises(ValueError): recover(engine,'clean_dataset',{})
