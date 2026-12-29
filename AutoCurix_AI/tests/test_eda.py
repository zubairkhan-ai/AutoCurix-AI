import json
import pandas as pd
import numpy as np
import pytest
from phoenix.eda import analyze

def test_statistics():
    r=analyze(pd.DataFrame({'x':[1,2,3,4,100], 'c':['a','a','b','b','b']}),'c')
    assert r['profiles']['x']['median']==3
    assert r['profiles']['x']['iqr_outliers']==1
    assert r['target_distribution']['top_values'][0]['count']==3

def test_missing_and_duplicates():
    r=analyze(pd.DataFrame({'x':[1,1,None]}))
    assert r['missing_cells']==1 and r['duplicates']==1

def test_nonfinite_json():
    r=analyze(pd.DataFrame({'x':[np.inf,np.nan], 'y':[1,1]}))
    assert r['profiles']['x']['mean'] is None
    assert r['profiles']['x']['nonfinite']==1
    json.dumps(r,allow_nan=False)

def test_correlation():
    r=analyze(pd.DataFrame({'x':[1,2,3], 'y':[2,4,6]}))
    assert r['pearson_correlation']['x']['y']==pytest.approx(1)

def test_invalid_target():
    with pytest.raises(ValueError): analyze(pd.DataFrame({'x':[1]}),'bad')

def test_no_numeric():
    assert analyze(pd.DataFrame({'c':['a','b']}))['pearson_correlation']=={}

def test_bounded_correlation():
    r=analyze(pd.DataFrame({str(i):[1,2] for i in range(51)}))
    assert r['correlation_truncated'] and len(r['pearson_correlation'])==50

def test_no_mutation():
    df=pd.DataFrame({'x':[1,None,3]}); before=df.copy(deep=True)
    analyze(df); pd.testing.assert_frame_equal(df,before)
