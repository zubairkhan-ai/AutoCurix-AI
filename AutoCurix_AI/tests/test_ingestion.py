import pytest
import pandas as pd
from phoenix.config import Config
from phoenix.ingestion import DatasetStore, IngestionError

@pytest.fixture
def store(tmp_path):
    c=Config(tmp_path); c.initialize(); return DatasetStore(c)

@pytest.mark.parametrize('ext,content,delimiter', [('csv','a,b\n1,2\n',','),('csv','a;b\n1;2\n',';'),('tsv','a\tb\n1\t2\n','\t'),('json','[{"a":1,"b":2}]',None)])
def test_formats(store,ext,content,delimiter):
    name='data.'+ext; p=store.root/name; p.write_text(content)
    r=store.profile(name); assert r['rows']==1 and r['columns']==['a','b'] and r['delimiter']==delimiter
    assert p.read_text()==content

def test_encoding(store):
    (store.root/'a.csv').write_bytes('name,age\ncaf\xe9,2\n'.encode('cp1252'))
    assert store.profile('a.csv')['encoding']=='cp1252'

@pytest.mark.parametrize('ext', ['xlsx','parquet'])
def test_binary(store,ext):
    pytest.importorskip('openpyxl' if ext=='xlsx' else 'pyarrow')
    df=pd.DataFrame({'a':[1,2],'b':[3,None]}); p=store.root/('a.'+ext)
    if ext=='xlsx': df.to_excel(p,index=False)
    else: df.to_parquet(p,index=False)
    assert store.profile(p.name)['missing_values']['b']==1

@pytest.mark.parametrize('name,content',[('a.csv','a,b\n1,2,3\n'),('a.csv','a,a\n1,2\n'),('a.csv','a,b\n'),('a.json','{bad'),('a.json','[{"a":[1]}]'),('a.xlsx','bad')])
def test_bad(store,name,content):
    (store.root/name).write_text(content)
    with pytest.raises(IngestionError): store.profile(name)

@pytest.mark.parametrize('name',['../a.csv','missing.csv','a.exe','C:\\a.csv',None])
def test_path(store,name):
    with pytest.raises(IngestionError): store.profile(name)

def test_limit(store):
    (store.root/'a.csv').write_text('a,b\n1,2\n'); store.limit=3
    with pytest.raises(IngestionError): store.profile('a.csv')

def test_list(store):
    for name in ['a.csv','b.json','c.exe']: (store.root/name).write_text('x')
    assert [x['file'] for x in store.list_datasets()['datasets']]==['a.csv','b.json']

def test_config_limit(tmp_path,monkeypatch):
    monkeypatch.setenv('PHOENIX_DATASET_MAX_BYTES','1000'); assert Config.from_env().dataset_max_bytes==1000
    with pytest.raises(ValueError): Config(tmp_path,dataset_max_bytes=0)
