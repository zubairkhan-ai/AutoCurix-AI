"""Train-only fitted preprocessing for supervised tabular tasks."""
import numpy as np
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer, KNNImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler, MinMaxScaler, RobustScaler, PowerTransformer
from sklearn.model_selection import train_test_split


def prepare_split(df, target, *, imputation='median', scaling='standard', encoding='onehot', seed=42, task="classification", reduction="none", feature_count=None, power=False, balance="none"):
    if task not in ("classification", "regression"): raise ValueError("Unsupported task")
    if target not in df or df[target].isna().any() or df[target].nunique() < 2:
        raise ValueError('Regression target must exist, have no missing values and at least two distinct values' if task == 'regression' else 'Target must exist, have no missing labels and at least two classes')
    if task == "regression" and (not np.issubdtype(df[target].dtype, np.number) or not np.isfinite(df[target]).all()): raise ValueError("Regression target must be finite numeric")
    if imputation not in ('mean','median','most_frequent','knn') or scaling not in ('none','standard','minmax','robust') or encoding not in ('onehot','ordinal'):
        raise ValueError('Unsupported preprocessing strategy')
    if df.drop(columns=[target]).isna().all().any(): raise ValueError('All-missing feature; remove or repair it explicitly')
    df = df.drop_duplicates()
    X, y = df.drop(columns=[target]), df[target]
    if not len(X.columns): raise ValueError('No feature columns')
    Xtr, Xte, ytr, yte = train_test_split(X,y,test_size=.25,random_state=seed,stratify=y if task == "classification" else None)
    nums = list(Xtr.select_dtypes(include='number').columns)
    cats = [c for c in Xtr if c not in nums]
    Xtr, Xte = Xtr.copy(), Xte.copy()
    for frame in (Xtr,Xte):
        frame[nums] = frame[nums].replace([np.inf,-np.inf],np.nan)
        for c in cats:
            frame[c] = frame[c].astype(object).where(frame[c].notna(),np.nan)
    if any(Xtr[c].isna().all() for c in Xtr): raise ValueError('All-missing training feature; remove or repair it explicitly')
    steps = [('impute',KNNImputer() if imputation == 'knn' else SimpleImputer(strategy=imputation))]
    if power: steps.append(('power',PowerTransformer(method='yeo-johnson', standardize=False)))
    scalers = {'standard':StandardScaler,'minmax':MinMaxScaler,'robust':RobustScaler}
    if scaling != 'none': steps.append(('scale',scalers[scaling]()))
    enc = OneHotEncoder(handle_unknown='ignore') if encoding=='onehot' else OrdinalEncoder(handle_unknown='use_encoded_value',unknown_value=-1)
    prep = ColumnTransformer([('num',Pipeline(steps),nums),('cat',Pipeline([('impute',SimpleImputer(strategy='most_frequent')),('encode',enc)]),cats)])
    train = prep.fit_transform(Xtr)
    test = prep.transform(Xte)
    from .features import reduce_features, balance_training
    train,test,reducer = reduce_features(train,test,ytr,reduction,feature_count,task)
    prep.phoenix_reducer_ = reducer
    if task != "classification" and balance != "none": raise ValueError("Balancing is classification only")
    if balance == "smote":
        if cats: raise ValueError("SMOTE requires numeric features")
        from .fold_features import FoldSMOTE
        train,ytr = FoldSMOTE(seed).fit_resample(train,ytr)
    else: train,ytr = balance_training(train,ytr,balance,seed)
    return prep,train,test,ytr,yte


def summarize(df,target,**options):
    prep,train,test,ytr,yte = prepare_split(df,target,**options)
    names = prep.get_feature_names_out()
    reducer = prep.phoenix_reducer_
    if options.get('reduction') == 'pca': names = np.array([f'pca_{i+1}' for i in range(train.shape[1])])
    elif reducer is not None: names = names[reducer.get_support()]
    diagnostics = []
    if reducer is not None and hasattr(reducer, 'scores_'):
        for name, score in zip(prep.get_feature_names_out(), reducer.scores_):
            if not np.isfinite(score):
                diagnostics.append({'feature':str(name),'issue':'infinite_selection_score' if np.isinf(score) else 'undefined_selection_score'})
    return {'selection_diagnostics':diagnostics,'train_rows':len(ytr),'test_rows':len(yte),'feature_count':train.shape[1], 'feature_names':names.tolist(), 'fit_scope':'training_only','strategies':options}
