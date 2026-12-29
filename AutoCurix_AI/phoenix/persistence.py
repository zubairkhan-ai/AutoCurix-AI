"""Data-only model registry. No pickle, imports or executable deserialization."""
import hashlib
import json
import re
from pathlib import Path
import numpy as np
import pandas as pd
import sklearn
from sklearn.linear_model import LogisticRegression, LinearRegression
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error
from sklearn.model_selection import train_test_split
from .failures import FailureSignal

LIMIT = 2_000_000

def fail(message, code='MODEL_SCHEMA_INVALID'):
    raise FailureSignal(message, code, 'DATA_VALIDATION', 'model_registry')

def path_for(config, model_id):
    if not isinstance(model_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',model_id):
        fail('Expected a simple model identifier','MODEL_PATH_INVALID')
    root = config.workspace / 'models'
    if root.is_symlink(): fail('Model directory symlink rejected','MODEL_PATH_INVALID')
    root.mkdir(exist_ok=True)
    path = root / (model_id+'.json')
    if path.is_symlink(): fail('Model symlink rejected','MODEL_PATH_INVALID')
    return path

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def matrix(df, features):
    if set(df.columns)!=set(features) or len(df.columns)!=len(features):
        fail('Prediction features must match saved schema','PREDICTION_SCHEMA_MISMATCH')
    if not 1<=len(df)<=100000: fail('Prediction row limit exceeded','MODEL_RESOURCE_LIMIT')
    for c in features:
        if not pd.api.types.is_numeric_dtype(df[c]): fail('Numeric features required','PREDICTION_SCHEMA_MISMATCH')
    x=df[features].to_numpy(dtype=float)
    if np.isinf(x).any(): fail('Infinite features rejected','PREDICTION_SCHEMA_MISMATCH')
    return x

def train_save(config,df,target,model_id,task='classification'):
    path=path_for(config,model_id)
    if path.exists(): raise FileExistsError('Model already exists')
    if task not in ('classification','regression'): fail('Unsupported task')
    if not 20<=len(df)<=100000 or not 2<=len(df.columns)<=51: fail('Training dimensions outside limits','MODEL_RESOURCE_LIMIT')
    df=df.drop_duplicates(); features=list(df.drop(columns=[target]).columns)
    if not all(isinstance(c,str) and 0<len(c)<=200 for c in features): fail('Invalid feature names')
    x=matrix(df[features],features); y=df[target]
    if y.isna().any() or y.nunique()<2: fail('Target must be complete and variable')
    if df[features].duplicated().any(): fail('Duplicate feature rows with conflicting targets')
    if task=='regression' and (not pd.api.types.is_numeric_dtype(y) or not np.isfinite(y).all()): fail('Finite numeric target required')
    if task=='classification' and y.nunique()!=2: fail('Persistence supports binary classification only')
    if pd.api.types.is_numeric_dtype(y) and not np.isfinite(y).all(): fail('Finite target required')
    a,b,c,d=train_test_split(x,y,test_size=.25,random_state=42,stratify=y if task=='classification' else None)
    if np.isnan(a).all(axis=0).any(): fail('All-missing training feature')
    median=np.nanmedian(a,axis=0); a=np.where(np.isnan(a),median,a); b=np.where(np.isnan(b),median,b)
    mean=a.mean(axis=0); scale=a.std(axis=0); scale[scale==0]=1
    a=(a-mean)/scale; b=(b-mean)/scale
    model=LogisticRegression(max_iter=1000) if task=='classification' else LinearRegression()
    model.fit(a,c); pred=model.predict(b)
    metrics={'accuracy':float(accuracy_score(d,pred)),'macro_f1':float(f1_score(d,pred,average='macro'))} if task=='classification' else {'mae':float(mean_absolute_error(d,pred))}
    payload={'version':1,'model_id':model_id,'task':task,'algorithm':'logistic_regression' if task=='classification' else 'linear_regression','features':features,'target':target,'median':median.tolist(),'mean':mean.tolist(),'scale':scale.tolist(),'coef':np.asarray(model.coef_).ravel().tolist(),'intercept':float(np.asarray(model.intercept_).ravel()[0]),'classes':model.classes_.tolist() if task=='classification' else [],'metrics':metrics,'train_rows':len(a),'test_rows':len(b),'fit_scope':'training_only','sklearn_version':sklearn.__version__}
    digest=hashlib.sha256(canonical(payload)).hexdigest(); raw=canonical({'payload':payload,'sha256':digest})
    if len(raw)>LIMIT: fail('Model size limit exceeded','MODEL_RESOURCE_LIMIT')
    with path.open('xb') as f: f.write(raw)
    return {'model_id':model_id,'artifact':'models/'+path.name,'sha256':digest,'metrics':metrics,'train_rows':len(a),'test_rows':len(b),'features':features,'format':'data_only_json'}

def load(config,model_id):
    path=path_for(config,model_id)
    if not path.is_file(): fail('Model not found','MODEL_NOT_FOUND')
    with path.open('rb') as f: raw=f.read(LIMIT+1)
    if len(raw)>LIMIT: fail('Model size limit exceeded','MODEL_RESOURCE_LIMIT')
    try:
        envelope=json.loads(raw); p=envelope['payload']; digest=hashlib.sha256(canonical(p)).hexdigest()
        if digest!=envelope['sha256']: fail('Model checksum mismatch','MODEL_INTEGRITY_FAILED')
        if p['version']!=1: fail('Unsupported model format version','MODEL_VERSION_UNSUPPORTED')
        if p['model_id']!=model_id or p['task'] not in ('classification','regression'): raise ValueError()
        features=p['features']; n=len(features)
        if not 1<=n<=50 or not all(isinstance(c,str) and 0<len(c)<=200 for c in features) or len(set(features))!=n: raise ValueError()
        for key in ('median','mean','scale','coef'):
            v=np.asarray(p[key],dtype=float)
            if v.shape!=(n,) or not np.isfinite(v).all() or (key=='scale' and (v<=0).any()): raise ValueError()
        if not np.isfinite(float(p['intercept'])): raise ValueError()
        if p['algorithm']!=('logistic_regression' if p['task']=='classification' else 'linear_regression'): raise ValueError()
        if p['task']=='classification' and (len(p['classes'])!=2 or not all(type(c) in (str,int,float,bool) for c in p['classes']) or p['classes'][0]==p['classes'][1]): raise ValueError()
    except FailureSignal: raise
    except (ValueError,TypeError,KeyError,IndexError,OverflowError,RecursionError) as exc: fail('Malformed model data','MODEL_SCHEMA_INVALID')
    return p,digest

def predict(config,model_id,df):
    p,digest=load(config,model_id); x=matrix(df,p['features']); x=np.where(np.isnan(x),p['median'],x)
    scores=((x-p['mean'])/p['scale'])@np.asarray(p['coef'])+p['intercept']
    if not np.isfinite(scores).all(): fail('Nonfinite prediction','PREDICTION_INVALID')
    predictions=[p['classes'][int(s>0)] for s in scores] if p['task']=='classification' else scores.tolist()
    return {'model_id':model_id,'sha256':digest,'rows':len(df),'predictions':predictions,'task':p['task']}

def list_models(config):
    root=path_for(config,'registry_probe').parent
    return {'models':sorted(p.stem for p in root.glob('*.json') if p.is_file() and not p.is_symlink() and re.fullmatch(r'[A-Za-z0-9_-]{1,64}',p.stem))}
