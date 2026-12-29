import pandas as pd
import pytest
from phoenix.cleaning import clean_frame
from phoenix.config import Config
from phoenix.tools import ToolEngine, ToolError


def test_normalize_and_deduplicate():
    df=pd.DataFrame({'city':[' A ','A',' '], 'y':[1,1,0]})
    out,a=clean_frame(df,target='y',normalize_text=True)
    assert len(out)==2 and out.city.isna().sum()==1 and a['duplicates_removed']==1
    assert df.city.iloc[0]==' A '

def test_infinite():
    out,a=clean_frame(pd.DataFrame({'x':[1,float('inf'),-float('inf')]}),drop_duplicates=False)
    assert out.x.isna().sum()==2 and a['infinite_replaced']['x']==2

def test_target_protected():
    out,_=clean_frame(pd.DataFrame({'y':[' A ',' ']}),target='y',normalize_text=True)
    assert list(out.y)==[' A ',' ']

def test_drop_labels():
    out,a=clean_frame(pd.DataFrame({'y':[1,None]}),target='y',drop_missing_target=True)
    assert len(out)==1 and a['missing_target_removed']==1

@pytest.mark.parametrize('kwargs',[{'target':'bad'},{'drop_missing_target':True},{'numeric_columns':['x']},{'target':'x','numeric_columns':['x']}])
def test_invalid(kwargs):
    with pytest.raises(ValueError): clean_frame(pd.DataFrame({'x':['bad']}),**kwargs)

def test_numeric():
    out,_=clean_frame(pd.DataFrame({'x':['1','2']}),numeric_columns=['x'])
    assert list(out.x)==[1,2]

def test_empty():
    with pytest.raises(ValueError): clean_frame(pd.DataFrame({'y':[None]}),target='y',drop_missing_target=True)

def test_engine(tmp_path):
    c=Config(tmp_path); c.initialize(); root=tmp_path/'datasets'; p=root/'a.csv'; p.write_text('x,y\n1,0\n1,0\n2,1\n'); original=p.read_bytes(); e=ToolEngine(c)
    assert e.execute('clean_advanced',{'file_name':'a.csv','dry_run':True})['rows_after']==2
    assert len(list(root.iterdir()))==1
    e.execute('clean_advanced',{'file_name':'a.csv','output_name':'b.csv'})
    assert p.read_bytes()==original and e.inspect('b.csv')['rows']==2
    for name in ['b.csv','../bad.csv','a.csv']:
        with pytest.raises(ToolError): e.execute('clean_advanced',{'file_name':'a.csv','output_name':name})
