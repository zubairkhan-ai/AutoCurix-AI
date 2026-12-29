import pandas as pd
import numpy as np
import pytest
from phoenix.forecasting import forecast, MODELS
from phoenix.failures import FailureSignal
from phoenix.recovery import recover
from phoenix.tools import ToolEngine
from phoenix.config import Config

def series():
    return pd.DataFrame({'date':pd.date_range('2024-01-01',periods=80).astype(str),'sales':np.arange(80)*2+10})

@pytest.mark.parametrize('model',MODELS)
def test_models(model):
    r=forecast(series().sample(frac=1,random_state=42),'sales','date',model)
    assert r['train_rows']==60 and r['test_rows']==20 and len(r['forecast'])==5
    assert r['train_end']<r['test_start'] and np.isfinite(r['rmse'])
    if model=='lag_regression': assert r['rmse']<1e-8

@pytest.mark.parametrize('model',MODELS)
def test_no_holdout_leakage(model):
    df=series(); a=forecast(df,'sales','date',model)
    df.loc[60:,'sales']+=1000; b=forecast(df,'sales','date',model)
    assert [x['prediction'] for x in a['holdout']]==[x['prediction'] for x in b['holdout']]

@pytest.mark.parametrize('kind,code',[('duplicate','TIME_DUPLICATE'),('invalid','TIME_INVALID'),('gap','TIME_IRREGULAR'),('target','FORECAST_TARGET_INVALID')])
def test_invalid(kind,code):
    df=series()
    if kind=='duplicate': df.loc[1,'date']=df.loc[0,'date']
    elif kind=='invalid': df.loc[1,'date']='bad'
    elif kind=='gap': df=df.drop(1)
    else: df.loc[1,'sales']=np.nan
    with pytest.raises(FailureSignal) as e: forecast(df,'sales','date')
    assert e.value.details[0]==code

def test_zero():
    df=series(); df['sales']=0
    assert forecast(df,'sales','date')['smape']==0

def test_recovery(tmp_path):
    c=Config(tmp_path); c.initialize(); series().to_csv(tmp_path/'datasets'/'sales.csv',index=False)
    e=ToolEngine(c); args=dict(file_name='sales.csv',target='sales',time_column='date',model='bad')
    assert recover(e,'forecast_series',args)['status']=='approval_required'
    r=recover(e,'forecast_series',args,['select_supported_model'])
    assert r['status']=='recovered' and r['verified'] and r['retries']==1
    assert r['history'][-1]['outcome']['result']['model']=='naive'
    assert args['model']=='bad'

def test_missing_time(tmp_path):
    c=Config(tmp_path); c.initialize(); series().to_csv(tmp_path/'datasets'/'sales.csv',index=False)
    r=ToolEngine(c).execute_result('forecast_series',dict(file_name='sales.csv',target='sales',time_column='bad'))
    assert r['failure_code']=='TIME_COLUMN_INVALID'

def test_future_dates():
    r=forecast(series(),'sales','date',horizon=10)
    assert len(r['forecast'])==10 and r['forecast'][0]['timestamp']=='2024-03-21T00:00:00+00:00'
