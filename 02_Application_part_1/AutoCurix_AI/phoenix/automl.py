"""Bounded model search: fold-local preprocessing and untouched holdout."""
import numpy as np
from inspect import signature
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.impute import SimpleImputer, KNNImputer
from sklearn.model_selection import GridSearchCV, RandomizedSearchCV, ParameterGrid, StratifiedKFold, KFold, train_test_split
from sklearn.linear_model import LogisticRegression, Ridge, LinearRegression
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor, ExtraTreesClassifier, ExtraTreesRegressor
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor
from sklearn.metrics import f1_score, accuracy_score, mean_squared_error, r2_score


def logistic_grid(estimator_class=LogisticRegression):
    """Use the supported regularization API, preserving candidate order."""
    parameters = signature(estimator_class).parameters
    if "alpha" in parameters:
        return {"model__alpha": [10.0, 1.0, 0.1]}
    if "C" in parameters:
        return {"model__C": [0.1, 1.0, 10.0]}
    raise ValueError("Unsupported LogisticRegression regularization API")

def search_models(df, target, task='classification', folds=3, seed=42, method='grid', budget=12, expanded=False, imputation='median', boosting=False, reduction="none", feature_count=None, balance="none"):
    if method not in ('grid','random','bayesian') or not 1 <= budget <= 30 or imputation not in ('median','mean','knn'):
        raise ValueError('Invalid search method, budget or imputation')
    if task not in ('classification','regression') or not 2 <= folds <= 5:
        raise ValueError('Invalid task or fold count (2-5)')
    if target not in df or df[target].isna().any() or df[target].nunique()<2:
        raise ValueError('Target must exist, be complete and vary')
    if task=='regression' and (not np.issubdtype(df[target].dtype,np.number) or not np.isfinite(df[target]).all()):
        raise ValueError('Regression target must be finite numeric')
    df=df.drop_duplicates()
    X,y=df.drop(columns=[target]),df[target]
    if not 12<=len(X)<=100000 or not 1<=X.shape[1]<=100:
        raise ValueError('AutoML supports 12-100000 rows and 1-100 features')
    if X.duplicated().any():
        raise ValueError('Repeated feature rows with conflicting targets require explicit resolution')
    nums=list(X.select_dtypes(include='number').columns)
    cats=[c for c in X if c not in nums]
    X=X.copy(); X[nums]=X[nums].replace([np.inf,-np.inf],np.nan)
    for c in cats:
        X[c]=X[c].astype(object).where(X[c].notna(),np.nan)
    if X.isna().all().any(): raise ValueError('All-missing feature')
    if sum(X[c].nunique() for c in cats)>1000: raise ValueError('Categorical cardinality budget exceeded')
    classification=task=='classification'
    a,b,c,d=train_test_split(X,y,test_size=.25,random_state=seed,stratify=y if classification else None)
    if classification and c.value_counts().min()<folds: raise ValueError('Insufficient training examples per class for CV')
    if imputation == "knn" and len(X)>10000: raise ValueError("KNN imputation row budget exceeded")
    if balance not in ("none", "smote") or (balance != "none" and not classification): raise ValueError("SMOTE is classification only; AutoML balance must be none or smote")
    if balance == "smote" and cats: raise ValueError("SMOTE requires numeric features; categorical interpolation is not supported")
    if reduction not in ("none", "select", "pca") or (reduction == "none" and feature_count is not None) or (reduction != "none" and (not isinstance(feature_count,int) or feature_count<1)): raise ValueError("Invalid feature reduction or count")
    prep=ColumnTransformer([('num',Pipeline([('impute',KNNImputer() if imputation=='knn' else SimpleImputer(strategy=imputation)),('scale',StandardScaler())]),nums),('cat',Pipeline([('impute',SimpleImputer(strategy='most_frequent')),('encode',OneHotEncoder(handle_unknown='ignore'))]),cats)])
    if classification:
        grids=[{'model':[LogisticRegression(max_iter=1000,random_state=seed)],**logistic_grid()}, {'model':[DecisionTreeClassifier(random_state=seed)],'model__max_depth':[3, None]}, {'model':[RandomForestClassifier(n_estimators=50,random_state=seed,n_jobs=1)],'model__max_depth':[3,None]}]
        cv=StratifiedKFold(folds,shuffle=True,random_state=seed); scoring='f1_macro'
    else:
        grids=[{'model':[Ridge(solver='lsqr')],'model__alpha':[.1,1,10]}, {'model':[DecisionTreeRegressor(random_state=seed)],'model__max_depth':[3,None]}, {'model':[RandomForestRegressor(n_estimators=50,random_state=seed,n_jobs=1)],'model__max_depth':[3,None]}]
        cv=KFold(folds,shuffle=True,random_state=seed); scoring='neg_root_mean_squared_error'
    if expanded:
        grids.append({'model':[ExtraTreesClassifier(n_estimators=50,random_state=seed,n_jobs=1) if classification else ExtraTreesRegressor(n_estimators=50,random_state=seed,n_jobs=1)], 'model__max_depth':[3,None]})
        if not classification: grids.append({'model':[LinearRegression()]})
    if boosting:
        from .boosting import BOOSTERS, BoostClassifier, BoostRegressor
        for name in BOOSTERS:
            model = BoostClassifier(name, seed) if classification else BoostRegressor(name, seed)
            grids.append({'model':[model]})
    total=len(ParameterGrid(grids))
    if method=='grid' and total>budget: raise ValueError('Grid exceeds candidate budget; use random search or increase budget')
    from .fold_features import FoldReducer, FoldSMOTE
    steps=[('prep',prep)]
    if reduction != 'none': steps.append(('reduce',FoldReducer(reduction,feature_count,task)))
    if balance == 'smote':
        from imblearn.pipeline import Pipeline as SamplingPipeline
        steps.append(('balance',FoldSMOTE(seed)))
    else: SamplingPipeline=Pipeline
    steps.append(('model',grids[0]['model'][0]))
    pipeline=SamplingPipeline(steps)
    common=dict(cv=cv,scoring=scoring,n_jobs=1,error_score=np.nan,refit=False)
    from sklearn.base import clone
    from sklearn.model_selection import cross_val_score
    def params(p): return {k:((v.name if hasattr(v, 'name') and type(v).__name__ in ("BoostClassifier", "BoostRegressor") else type(v).__name__) if k=='model' else v) for k,v in p.items()}
    if method=='bayesian':
        import optuna
        configurations=list(ParameterGrid(grids))
        study=optuna.create_study(direction='maximize',sampler=optuna.samplers.TPESampler(seed=seed,n_startup_trials=3))
        records=[]; seen=set()
        def objective(trial):
            idx=trial.suggest_categorical('configuration',list(range(total)))
            p=configurations[idx]
            if idx in seen:
                return next(score for i,_,score in records if i==idx)
            seen.add(idx)
            try:
                values=cross_val_score(clone(pipeline).set_params(**p),a,c,cv=cv,scoring=scoring,n_jobs=1,error_score='raise')
                score=float(np.mean(values))
                if not np.isfinite(score): score=float('-inf')
            except (ValueError,TypeError,ArithmeticError):
                score=float('-inf')
            records.append((idx,p,score))
            return score
        study.optimize(objective,n_trials=budget,show_progress_bar=False)
        candidates=[p for _,p,_ in records]; scores=np.array([s for _,_,s in records])
    else:
        search=GridSearchCV(pipeline,grids,**common) if method=='grid' else RandomizedSearchCV(pipeline,grids,n_iter=min(total,budget),random_state=seed,**common)
        search.fit(a,c)
        scores=search.cv_results_['mean_test_score']; candidates=search.cv_results_['params']
    valid=np.flatnonzero(np.isfinite(scores))
    if not len(valid): raise ValueError('No successful candidate')
    ordered=sorted(valid,key=lambda i:-scores[i]); refit_failures=[]
    for best in ordered:
        best_params=candidates[best]
        try:
            fitted=clone(pipeline).set_params(**best_params).fit(a,c)
        except (ValueError,TypeError,ArithmeticError) as exc:
            refit_failures.append({'parameters':params(best_params),'error':str(exc)[:300]})
            continue
        break
    else: raise ValueError('All successful CV candidates failed final refit')
    pred=fitted.predict(b)
    results=[{'parameters':params(p),'mean_cv_score':float(s) if np.isfinite(s) else None,'rank':1+int(np.sum(scores[valid]>s)) if np.isfinite(s) else len(valid)+1,'status':'ok' if np.isfinite(s) else 'failed'} for p,s in zip(candidates,scores)]
    metrics={'macro_f1':float(f1_score(d,pred,average='macro',zero_division=0)), 'accuracy':float(accuracy_score(d,pred))} if classification else {'rmse':float(mean_squared_error(d,pred)**.5),'r2':float(r2_score(d,pred)) if d.nunique()>1 else None}
    return {'reduction':reduction,'feature_count':feature_count,'balance':balance,'refit_failures':refit_failures,'method':method,'candidate_budget':budget,'evaluated_candidates':len(scores),'failed_candidates':int(len(scores)-len(valid)),'task':task,'folds':folds,'scoring':scoring,'best_parameters':params(best_params),'best_cv_score':float(scores[best]),'candidates':sorted(results,key=lambda r:r['rank']),'holdout_metrics':metrics,'train_rows':len(a),'test_rows':len(b),'fit_scope':'cv_fold_training_only','seed':seed}
