import pytest
from phoenix.config import Config
from phoenix.tools import ToolEngine, ToolError

@pytest.fixture
def engine(tmp_path):
    c=Config(tmp_path); c.initialize()
    (c.workspace/'datasets'/'sample.csv').write_text('age,city,label\n'+'\n'.join(f'{i if i!=3 else ""},{"A" if i%2 else "B"},{i%2}' for i in range(40))+'\n0,B,0\n')
    return ToolEngine(c)

def test_inspect(engine):
    r=engine.execute('inspect_dataset',{'file_name':'sample.csv'})
    assert r['rows']==41 and r['duplicates']==1 and r['missing_values']['age']==1

def test_clean(engine):
    r=engine.execute('clean_dataset',{'file_name':'sample.csv','output_name':'clean.csv'})
    assert r['rows']==40 and engine.inspect('clean.csv')['missing_values']['age']==1

def test_train(engine):
    r=engine.execute('train_classifier',{'file_name':'sample.csv','target':'label'})
    assert r['train_rows']==30 and r['test_rows']==10 and 0<=r['accuracy']<=1

@pytest.mark.parametrize('name,args',[('unknown',{}),('inspect_dataset',{'file_name':'../sample.csv'}),('inspect_dataset',{'file_name':'absent.csv'}),('inspect_dataset',{}),('train_classifier',{'file_name':'sample.csv','target':'bad'}),('clean_dataset',{'file_name':'sample.csv','output_name':'sample.csv'})])
def test_errors(engine,name,args):
    with pytest.raises(ToolError): engine.execute(name,args)
