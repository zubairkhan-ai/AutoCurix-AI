from phoenix.quality import run_gate

def test_release_gate(tmp_path):
    result=run_gate(tmp_path,1000)
    assert result['failed']==0, result
    assert result['passed']==11

def test_large_search_limit():
    import numpy as np
    import pandas as pd
    import pytest
    from phoenix.automl import search_models
    for rows in (500000,1000000):
        df=pd.DataFrame({'x':np.arange(rows),'y':np.arange(rows)%2})
        with pytest.raises(ValueError,match='12-100000 rows'):
            search_models(df,'y')

def test_byte_limit(tmp_path):
    from phoenix.config import Config
    from phoenix.tools import ToolEngine
    c=Config(tmp_path,dataset_max_bytes=10); c.initialize()
    (tmp_path/'datasets'/'large.csv').write_text('x,y\n12345,67890\n')
    assert ToolEngine(c).execute_result('profile_dataset',{'file_name':'large.csv'})['failure_code']=='DATASET_BYTE_LIMIT'
