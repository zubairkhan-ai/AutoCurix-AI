import json
import hashlib
import pytest
from phoenix.config import Config
from phoenix.tools import ToolEngine

@pytest.fixture
def engine(tmp_path):
    c=Config(tmp_path); c.initialize(); (tmp_path/'datasets'/'demo.csv').write_text('x,y\n'+''.join(f'{i},{3*i+1}\n' for i in range(40)))
    return ToolEngine(c)

@pytest.mark.parametrize('ext',['json','html'])
def test_dataset(engine,ext):
    r=engine.execute('generate_report',dict(output_name='demo.'+ext,file_name='demo.csv',target='y',task='regression'))
    data=(engine.config.workspace/r['artifact']).read_bytes(); assert hashlib.sha256(data).hexdigest()==r['sha256']; assert r['evidence_count']==2; assert r['findings'][1]['summary']['rmse']<1e-9
    if ext=='json': assert json.loads(data)['schema_version']==1

def test_failure(engine):
    r=engine.execute('generate_report',dict(output_name='fail.json',file_name='missing.csv')); assert r['findings'][0]['status']=='tool_failed'

@pytest.mark.parametrize('name',['../bad.html','bad.svg','a/b.json'])
def test_path(engine,name):
    assert engine.execute_result('generate_report',dict(output_name=name,file_name='demo.csv'))['failure_code']=='REPORT_PATH_INVALID'

def test_overwrite(engine):
    args=dict(output_name='demo.json',file_name='demo.csv'); engine.execute('generate_report',args); assert engine.execute_result('generate_report',args)['failure_code']=='OUTPUT_EXISTS'

def test_escape(engine):
    e=[dict(tool='analyze_dataset',status='ok',result={'model':'<script>alert(1)</script>'})]; engine.execute('generate_report',dict(output_name='safe.html',evidence=e)); text=(engine.config.workspace/'artifacts/safe.html').read_text(); assert '<script>' not in text and '&lt;script&gt;' in text

def test_chart(engine):
    e=engine.execute_result('visualize_dataset',dict(file_name='demo.csv',output_name='chart.png',column='x')); r=engine.execute('generate_report',dict(output_name='chart.html',evidence=[e])); assert r['charts']==['chart.png']; (engine.config.workspace/'artifacts/chart.png').write_bytes(b'bad'); assert engine.execute_result('generate_report',dict(output_name='bad.html',evidence=[e]))['failure_code']=='REPORT_ARTIFACT_INTEGRITY'

def test_recovery(engine):
    e={'tool':'train_regressor','status':'recovered','history':[],'attempts':2,'retries':1,'verified':True}; r=engine.execute('generate_report',dict(output_name='recovery.json',evidence=[e])); assert r['findings'][0]['verified'] is True

def test_invalid(engine):
    for e in ([],[{'tool':'unknown','status':'ok','result':{}}],[{'tool':'analyze_dataset','status':'ok','result':{'rows':float('nan')}}]):
        assert engine.execute_result('generate_report',dict(output_name='bad.json',evidence=e))['status']=='tool_failed'
