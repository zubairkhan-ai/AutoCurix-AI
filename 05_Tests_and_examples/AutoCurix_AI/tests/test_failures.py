import json
import pytest
from phoenix.config import Config
from phoenix.tools import ToolEngine, ToolError

@pytest.fixture
def engine(tmp_path):
    c=Config(tmp_path); c.initialize()
    (tmp_path/'datasets'/'sample.csv').write_text('x,y\n1,0\n2,1\n')
    return ToolEngine(c)

@pytest.mark.parametrize('tool,args,code',[
 ('missing',{},'UNKNOWN_TOOL'),
 ('inspect_dataset',{},'INVALID_ARGUMENTS'),
 ('inspect_dataset',{'file_name':'absent.csv'},'DATASET_NOT_FOUND'),
 ('inspect_dataset',{'file_name':'../sample.csv'},'INVALID_DATASET_PATH'),
 ('train_classifier',{'file_name':'sample.csv','target':'bad'},'TARGET_NOT_FOUND'),
 ('clean_dataset',{'file_name':'sample.csv','output_name':'sample.csv'},'OUTPUT_EXISTS'),
])
def test_failure_codes(engine,tool,args,code):
    r=engine.execute_result(tool,args)
    assert r['failure_code']==code and r['status']=='tool_failed' and not r['retryable']
    assert r['failure_id'] and r['schema_version']==1
    json.dumps(r)

def test_target_evidence(engine):
    r=engine.execute_result('train_classifier',{'file_name':'sample.csv','target':'bad'})
    assert r['evidence']['available_columns']==['x','y']
    assert r['evidence']['requested_target']=='bad'

def test_legacy_and_success(engine):
    assert engine.execute_result('inspect_dataset',{'file_name':'sample.csv'})['result']['rows']==2
    with pytest.raises(ToolError) as e: engine.execute('missing',{})
    assert e.value.to_dict()['failure_code']=='UNKNOWN_TOOL'
    assert e.value.to_dict()['failure_id']!=engine.execute_result('missing',{})['failure_id']

def test_unknown_runtime(engine):
    def broken(): raise RuntimeError('unexpected')
    engine.registry['broken']=broken
    r=engine.execute_result('broken',{})
    assert r['failure_code']=='UNCLASSIFIED_FAILURE' and not r['recovery_candidates']
