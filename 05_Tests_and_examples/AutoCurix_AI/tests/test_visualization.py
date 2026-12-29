import hashlib
import numpy as np
import pandas as pd
import pytest
from phoenix.config import Config
from phoenix.tools import ToolEngine

@pytest.fixture
def engine(tmp_path):
    c=Config(tmp_path); c.initialize(); x=np.arange(80); pd.DataFrame({'x':x,'z':x%7,'y':x%2,'price':3*x,'date':pd.date_range('2024-01-01',periods=80)}).to_csv(tmp_path/'datasets'/'sample.csv',index=False)
    pd.DataFrame({'x':x,'z':x%7,'y':x%2}).to_csv(tmp_path/'datasets'/'model.csv',index=False)
    return ToolEngine(c)

@pytest.mark.parametrize('chart',['histogram','boxplot','scatter','missing','correlation'])
def test_charts(engine,chart):
    r=engine.execute('visualize_dataset',dict(file_name='sample.csv',output_name='chart.png',chart=chart,column='x',second_column='z'))
    data=(engine.config.workspace/r['artifact']).read_bytes(); assert data.startswith(b'\x89PNG'); assert hashlib.sha256(data).hexdigest()==r['sha256']

@pytest.mark.parametrize('output',['../bad.png','bad.svg','a/b.png'])
def test_path(engine,output):
    assert engine.execute_result('visualize_dataset',dict(file_name='sample.csv',output_name=output,column='x'))['failure_code']=='ARTIFACT_PATH_INVALID'

def test_overwrite(engine):
    args=dict(file_name='sample.csv',output_name='chart.png',column='x'); engine.execute('visualize_dataset',args); assert engine.execute_result('visualize_dataset',args)['failure_code']=='OUTPUT_EXISTS'

@pytest.mark.parametrize('task,target',[('classification','y'),('regression','x')])
def test_explain(engine,task,target):
    if task=='regression':
        p=engine.config.workspace/'datasets'/'model.csv'; df=pd.read_csv(p); df['z']=np.arange(len(df)); df['y']=df['z']%2; df.to_csv(p,index=False)
    r=engine.execute('explain_model',dict(file_name='model.csv',target=target,output_name='explain.png',task=task)); assert r['fit_scope']=='training_only' and r['importance_scope']=='holdout_sample' and not r['causal_evidence']; assert len(r['importance'])==2

def test_forecast(engine):
    r=engine.execute('visualize_forecast',dict(file_name='sample.csv',target='price',time_column='date',output_name='forecast.png')); assert len(r['forecast'])==5

@pytest.mark.parametrize('chart,task,target',[('confusion','classification','y'),('residual','regression','price'),('actual_predicted','regression','price')])
def test_evaluation_charts(engine,chart,task,target):
    p=engine.config.workspace/'datasets'/'model.csv'; df=pd.read_csv(p); df['price']=3*df['x']; df.to_csv(p,index=False)
    if task=='classification': df=df.drop(columns=['price']); df.to_csv(p,index=False)
    r=engine.execute('explain_model',dict(file_name='model.csv',target=target,output_name='evaluation.png',task=task,chart=chart)); assert r['chart']==chart

def test_recovery_write_block(engine):
    from phoenix.recovery import recover
    with pytest.raises(ValueError): recover(engine,'visualize_dataset',{})
