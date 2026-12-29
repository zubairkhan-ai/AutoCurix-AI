"""Isolated release-gate workflows. Never writes to the user's workspace."""
import argparse
import hashlib
import json
import tempfile
import time
import threading
from pathlib import Path
from .config import Config
from .tools import ToolEngine
from .recovery import recover


def run_gate(root, rows=20000):
    import numpy as np
    import pandas as pd
    config=Config(Path(root),dataset_max_bytes=100_000_000)
    config.initialize()
    engine=ToolEngine(config)
    records=[]
    rng=np.random.default_rng(42)
    x=rng.normal(size=(rows,4))
    df=pd.DataFrame(x,columns=list('abcd'))
    df['target']=(x[:,0]+x[:,1]+rng.normal(0,.4,rows)>1.5).astype(int)
    dataset=config.workspace/'datasets'/'classification.csv'
    df.to_csv(dataset,index=False)
    pd.DataFrame({'area':range(40),'price':[3*i+100 for i in range(40)]}).to_csv(config.workspace/'datasets'/'houses.csv',index=False)
    pd.DataFrame({'date':pd.date_range('2024-01-01',periods=80),'sales':10+2*np.arange(80)}).to_csv(config.workspace/'datasets'/'sales.csv',index=False)
    before=hashlib.sha256(dataset.read_bytes()).hexdigest()
    def check(name, fn):
        start=time.perf_counter(); cpu=time.process_time()
        try:
            details=fn(); status='passed'
        except Exception as exc:
            details={'error':str(exc),'type':type(exc).__name__}; status='failed'
        records.append(dict(name=name,status=status,seconds=time.perf_counter()-start,cpu_seconds=time.process_time()-cpu,details=details))
    def require(condition,message):
        if not condition: raise RuntimeError(message)
    def call(tool,**args):
        e=engine.execute_result(tool,args); json.dumps(e,allow_nan=False)
        require(e['status']=='ok',str(e)); return e['result']
    def failure(tool,code,**args):
        e=engine.execute_result(tool,args); require(e.get('failure_code')==code,str(e)); return {'failure_code':code}
    def artifact(r):
        p=config.workspace/r['artifact']; require(hashlib.sha256(p.read_bytes()).hexdigest()==r['sha256'],'Artifact digest mismatch'); return {'artifact':r['artifact'],'bytes':p.stat().st_size}
    def profile():
        r=call('profile_dataset',file_name='classification.csv'); require(r['rows']==rows,'Wrong row count'); return {'rows':rows,'bytes':r['size_bytes']}
    def repeat():
        args=dict(file_name='classification.csv',target='target'); a=call('train_classifier',**args); b=call('train_classifier',**args); require(a==b,'Non-reproducible result'); require(a['train_rows']+a['test_rows']==rows,'Split mismatch'); return a
    def search():
        r=call('automl_search',file_name='classification.csv',target='target',method='random',budget=1); require(r['fit_scope']=='cv_fold_training_only','Fit scope mismatch'); return r
    def persistence():
        call('save_model',file_name='houses.csv',target='price',model_id='house',task='regression'); r=call('predict_model',model_id='house',record={'area':20}); require(abs(r['predictions'][0]-160)<1e-8,'Prediction mismatch'); return r
    def forecast_report():
        e=engine.execute_result('forecast_series',dict(file_name='sales.csv',target='sales',time_column='date',model='lag_regression',horizon=30)); require(e['status']=='ok' and len(e['result']['forecast'])==30,'Forecast failed'); return artifact(call('generate_report',output_name='forecast.html',evidence=[e]))
    def recovery():
        args=dict(file_name='houses.csv',target='price',model='invalid'); a=recover(engine,'train_regressor',args); b=recover(engine,'train_regressor',args,allowed=['select_supported_model']); require(a['status']=='approval_required' and b['status']=='recovered' and b['retries']==1 and b['verified'],'Recovery contract mismatch'); return {'unauthorized':a['status'],'authorized':b['status'],'retries':b['retries']}
    def unchanged():
        require(hashlib.sha256(dataset.read_bytes()).hexdigest()==before,'Input changed'); return {'sha256':before}
    check('profile',profile); check('reproducibility',repeat); check('automl',search); check('persistence',persistence); check('forecast_report',forecast_report)
    check('dataset_report',lambda:artifact(call('generate_report',output_name='dataset.html',file_name='classification.csv')))
    check('chart',lambda:artifact(call('visualize_dataset',file_name='classification.csv',column='a',output_name='chart.png')))
    check('recovery',recovery)
    check('path_rejection',lambda:failure('generate_report','REPORT_PATH_INVALID',file_name='houses.csv',output_name='../bad.html'))
    check('missing_target',lambda:failure('train_classifier','TARGET_NOT_FOUND',file_name='classification.csv',target='missing'))
    check('input_integrity',unchanged)
    return {'rows':rows,'checks':records,'passed':sum(r['status']=='passed' for r in records),'failed':sum(r['status']=='failed' for r in records)}


def main():
    p=argparse.ArgumentParser(); p.add_argument('--rows',type=int,choices=[20000,100000],default=20000); p.add_argument('--output',type=Path); args=p.parse_args()
    try:
        import psutil
    except ImportError:
        psutil=None
    stop=threading.Event(); samples=[]
    def sample():
        process=psutil.Process()
        while not stop.is_set():
            samples.append(process.memory_info().rss)
            stop.wait(.02)
    monitor=threading.Thread(target=sample,daemon=True) if psutil else None
    if monitor: monitor.start()
    start=time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix='phoenix_qa_') as root:
            result=run_gate(root,args.rows)
    finally:
        stop.set()
        if monitor: monitor.join()
    result['elapsed_seconds']=time.perf_counter()-start
    result['sampled_peak_rss_bytes']=max(samples) if samples else None
    result['memory_sampling_interval_seconds']=.02 if samples else None
    raw=json.dumps(result,indent=2,allow_nan=False)
    if args.output:
        with args.output.open('x',encoding='utf-8') as f: f.write(raw+'\n')
    print(raw); return int(result['failed']>0)

if __name__=='__main__': raise SystemExit(main())
