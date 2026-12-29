"""Read-only descriptive analysis with bounded correlation output."""
import math
import numpy as np
import pandas as pd

def number(value):
    return float(value) if pd.notna(value) and math.isfinite(float(value)) else None

def analyze(df, target=None):
    if target is not None and target not in df.columns:
        raise ValueError('Target column not found')
    rows, cols = df.shape
    profiles = {}
    numeric = df.select_dtypes(include='number')
    for name in df.columns:
        s = df[name]
        p = {'dtype': str(s.dtype), 'missing': int(s.isna().sum()), 'unique': int(s.nunique()), 'missing_pct': float(s.isna().mean()*100)}
        if name in numeric.columns:
            x = s.replace([np.inf, -np.inf], np.nan).dropna()
            p['nonfinite'] = int(s.notna().sum()-len(x))
            q1, q3 = x.quantile(.25), x.quantile(.75)
            iqr = q3-q1
            p.update({k:number(v) for k,v in {'mean':x.mean(),'std':x.std(),'min':x.min(),'max':x.max(),'median':x.median(),'q1':q1,'q3':q3,'skewness':x.skew(),'kurtosis':x.kurt()}.items()})
            p['iqr_outliers'] = int(((x < q1-1.5*iqr)|(x > q3+1.5*iqr)).sum())
        else:
            p['top_values'] = [{'value':str(k),'count':int(v)} for k,v in s.value_counts().head(10).items()]
        profiles[str(name)] = p
    selected = numeric.iloc[:,:50].replace([np.inf,-np.inf],np.nan)
    corr = selected.corr() if selected.shape[1] else pd.DataFrame()
    missing = int(df.isna().sum().sum())
    duplicates = int(df.duplicated().sum())
    result = {'rows':rows,'column_count':cols,'missing_cells':missing,'duplicates':duplicates,'completeness_pct':100*(1-missing/(rows*cols)), 'memory_bytes':int(df.memory_usage(deep=True).sum()),'profiles':profiles,'pearson_correlation':{str(c):{str(r):number(v) for r,v in corr[c].items()} for c in corr},'correlation_truncated':numeric.shape[1]>50}
    if target is not None:
        s=df[target]; counts=s.value_counts().head(20)
        result['target_distribution']={'column':target,'unique':int(s.nunique()),'missing':int(s.isna().sum()),'top_values':[{'value':str(k),'count':int(v)} for k,v in counts.items()], 'truncated':s.nunique()>20}
    return result
