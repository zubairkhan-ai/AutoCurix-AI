import pytest
from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.domain_adapters import build_registry, register_software_probe
from phoenix.config import Config

@pytest.fixture
def registry(tmp_path):
    config=Config(tmp_path); config.initialize(); return build_registry(config)

def test_coverage(registry):
    assert len(registry.discover('data_science'))==20
    assert registry.invoke('list_datasets',{})['status']=='ok'

def test_extension(registry):
    register_software_probe(registry)
    assert len(registry.discover('software_engineering'))==1
    assert registry.invoke('check_python_syntax',{'source':'raise RuntimeError()'})['result']['valid']
    assert registry.invoke('check_python_syntax',{'source':'x ='})['failure_code']=='PYTHON_SYNTAX_ERROR'

def test_duplicate(registry):
    register_software_probe(registry)
    with pytest.raises(ValueError): register_software_probe(registry)

@pytest.mark.parametrize('args',[{}, {'file_name':'x','target':'y','extra':1},{'file_name':'x','target':'y','seed':True},{'file_name':'x','target':'y','power':'yes'}])
def test_invalid(registry,args):
    assert registry.invoke('train_classifier',args)['failure_code']=='INVALID_CAPABILITY_ARGUMENTS'

def test_permission(registry):
    args={'file_name':'x.csv','output_name':'y.csv'}
    assert registry.invoke('clean_dataset',args)['failure_code']=='CAPABILITY_APPROVAL_REQUIRED'
    assert registry.invoke('clean_dataset',args,approved=('clean_dataset',))['failure_code']=='DATASET_NOT_FOUND'

def test_unknown(registry):
    assert registry.invoke('missing',{})['failure_code']=='UNKNOWN_CAPABILITY'

def test_contract_copy(registry):
    catalog=registry.discover(); catalog[0]['input_schema']['properties'].clear()
    assert registry.discover()[0]['input_schema']['properties']

def test_bad_handler():
    r=CapabilityRegistry(); r.register(Capability('bad','test','bad',{},result_fields=('value',)),lambda a:{'status':'ok','tool':'bad','result':{}})
    assert r.invoke('bad',{})['failure_code']=='CAPABILITY_HANDLER_FAILED'

def test_real_classifier(registry,tmp_path):
    import shutil
    from pathlib import Path
    shutil.copy(Path(__file__).parents[1]/'examples'/'customers.csv',tmp_path/'datasets'/'customers.csv')
    result=registry.invoke('train_classifier',{'file_name':'customers.csv','target':'purchased'})
    assert result['status']=='ok' and result['result']['accuracy']==1
