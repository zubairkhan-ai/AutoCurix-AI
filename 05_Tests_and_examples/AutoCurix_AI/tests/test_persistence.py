import json
import numpy as np
import pandas as pd
import pytest
from phoenix.config import Config
from phoenix.tools import ToolEngine
from phoenix.persistence import train_save,predict,load,canonical

@pytest.fixture
def setup(tmp_path):
    c=Config(tmp_path); c.initialize(); x=np.arange(100,dtype=float)
    df=pd.DataFrame({'x':x,'z':x%7,'y':(x>49).astype(int)})
    df.to_csv(tmp_path/'datasets'/'data.csv',index=False)
    return c,df,ToolEngine(c)

@pytest.mark.parametrize('task',['classification','regression'])
def test_roundtrip(setup,task):
    c,df,e=setup
    if task=='regression': df['y']=3*df.x+2
    train_save(c,df,'y','demo',task)
    a=predict(c,'demo',df[['x','z']]); b=predict(c,'demo',df[['z','x']]); assert a==b
    if task=='regression': assert np.allclose(a['predictions'],df.y)
    else: assert np.mean(np.array(a['predictions'])==df.y)>.9
    assert e.execute('list_models',{})=={'models':['demo']}
    assert e.execute('inspect_model',{'model_id':'demo'})['fit_scope']=='training_only'

def test_single(setup):
    c,df,e=setup; e.execute('save_model',dict(file_name='data.csv',target='y',model_id='demo'))
    assert e.execute('predict_model',dict(model_id='demo',record={'x':90,'z':2}))['predictions']==[1]

@pytest.mark.parametrize('record',[{'x':1},{'x':1,'z':2,'extra':3},{'x':'bad','z':2}])
def test_schema(setup,record):
    c,df,e=setup; train_save(c,df,'y','demo')
    assert e.execute_result('predict_model',dict(model_id='demo',record=record))['failure_code']=='PREDICTION_SCHEMA_MISMATCH'

def test_tamper(setup):
    c,df,e=setup; train_save(c,df,'y','demo'); p=c.workspace/'models'/'demo.json'; obj=json.loads(p.read_text()); obj['payload']['coef'][0]=999; p.write_bytes(canonical(obj))
    assert e.execute_result('inspect_model',{'model_id':'demo'})['failure_code']=='MODEL_INTEGRITY_FAILED'

def test_paths(setup):
    c,df,e=setup
    assert e.execute_result('inspect_model',{'model_id':'../bad'})['failure_code']=='MODEL_PATH_INVALID'
    assert e.execute_result('inspect_model',{'model_id':'missing'})['failure_code']=='MODEL_NOT_FOUND'

def test_overwrite(setup):
    c,df,e=setup; train_save(c,df,'y','demo')
    assert e.execute_result('save_model',dict(file_name='data.csv',target='y',model_id='demo'))['failure_code']=='OUTPUT_EXISTS'

def test_malformed(setup):
    c,df,e=setup; train_save(c,df,'y','demo'); (c.workspace/'models'/'demo.json').write_text('not json')
    assert e.execute_result('inspect_model',{'model_id':'demo'})['failure_code']=='MODEL_SCHEMA_INVALID'
