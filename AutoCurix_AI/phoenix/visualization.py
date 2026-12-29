"""Bounded headless chart artifacts and held-out model explanations."""
from io import BytesIO
import re
import hashlib
import numpy as np
from .failures import FailureSignal


def fail(message, code='VISUALIZATION_INVALID'):
    raise FailureSignal(message, code, 'CONFIGURATION', 'visualization')


def render(config, output, draw):
    if not isinstance(output, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.png', output):
        fail('Expected a simple PNG filename', 'ARTIFACT_PATH_INVALID')
    root = config.workspace / 'artifacts'
    if root.is_symlink() or not root.resolve().is_relative_to(config.workspace.resolve()):
        fail('Unsafe artifact directory', 'ARTIFACT_PATH_INVALID')
    path = root / output
    if path.exists() or path.is_symlink():
        raise FileExistsError('Artifact already exists')
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    fig = Figure(figsize=(8, 5), layout='constrained')
    FigureCanvasAgg(fig)
    ax = fig.subplots()
    draw(fig, ax)
    buf = BytesIO()
    fig.savefig(buf, format='png', dpi=120)
    data = buf.getvalue()
    if len(data) > 10_000_000:
        fail('PNG exceeds artifact budget', 'ARTIFACT_SIZE_LIMIT')
    with path.open('xb') as handle:
        handle.write(data)
    return {'artifact': 'artifacts/' + output, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def visualize(config, df, output, chart='histogram', column=None, second_column=None):
    if not 1 <= len(df) <= 100000 or not 1 <= len(df.columns) <= 100:
        fail('Visualization supports 1-100000 rows and 1-100 columns')
    if chart not in {'histogram','boxplot','scatter','missing','correlation'}:
        fail('Unsupported chart')
    sample = df.sample(n=min(len(df),10000), random_state=42)
    numeric = sample.select_dtypes(include='number').replace([np.inf,-np.inf],np.nan)
    evidence = {'chart':chart,'rows':len(df),'sample_rows':len(sample),'seed':42}
    if chart in {'histogram','boxplot','scatter'}:
        cols = [column,second_column] if chart=='scatter' else [column]
        if any(c not in numeric for c in cols): fail('Chart requires numeric columns')
        values = numeric[cols].dropna()
        if values.empty: fail('No finite observations')
        x = values.iloc[:,0].to_numpy(); q1,q3=np.percentile(x,[25,75]); iqr=q3-q1
        evidence.update(column=column, valid_rows=len(x), potential_outliers=int(((x<q1-1.5*iqr)|(x>q3+1.5*iqr)).sum()))
        def draw(fig,ax):
            if chart=='histogram': ax.hist(x,bins=30)
            elif chart=='boxplot': ax.boxplot(x)
            else: ax.scatter(x,values.iloc[:,1],s=8,alpha=.5); ax.set_ylabel(str(second_column)[:80])
            ax.set_xlabel(str(column)[:80]); ax.set_title(chart.replace('_',' ').title())
    elif chart=='missing':
        counts=df.isna().sum().sort_values(ascending=False)
        evidence['missing_counts']={str(k):int(v) for k,v in counts.items()}
        def draw(fig,ax):
            top=counts.head(20); ax.barh([str(c)[:50] for c in top.index],top.values); ax.invert_yaxis(); ax.set_title('Missing values (top 20 columns)')
    else:
        if not 2 <= len(numeric.columns) <= 30: fail('Correlation requires 2-30 numeric columns')
        corr=numeric.corr(); evidence['correlation']={str(c):{str(k):float(v) if np.isfinite(v) else None for k,v in corr[c].items()} for c in corr}
        def draw(fig,ax):
            im=ax.imshow(corr,vmin=-1,vmax=1,cmap='coolwarm'); fig.colorbar(im,ax=ax); labels=[str(c)[:30] for c in corr]; ax.set_xticks(range(len(labels)),labels,rotation=90); ax.set_yticks(range(len(labels)),labels); ax.set_title('Sample Pearson correlation')
    return {**evidence,**render(config,output,draw)}


def explain(config, df, target, output, task='classification', chart='importance'):
    if chart not in {'importance','confusion','residual','actual_predicted'} or (chart=='confusion' and task!='classification') or (chart in {'residual','actual_predicted'} and task!='regression'): fail('Chart incompatible with explanation task')
    from .preprocessing import prepare_split
    from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
    from sklearn.inspection import permutation_importance
    from sklearn.metrics import confusion_matrix, mean_absolute_error, f1_score
    if task not in {'classification','regression'} or not 20<=len(df)<=20000 or not 2<=len(df.columns)<=50:
        fail('Explanation requires 20-20000 rows and 1-49 features')
    if df.drop(columns=[target]).duplicated().any(): fail('Repeated feature rows require explicit review before explanation')
    if sum(df[c].nunique() for c in df.drop(columns=[target]).select_dtypes(exclude='number'))>200: fail('Categorical cardinality exceeds explanation budget')
    prep,xtr,xte,ytr,yte=prepare_split(df,target,task=task)
    if xtr.shape[1]>250 or (xtr.shape[0]+xte.shape[0])*xtr.shape[1]*8>64_000_000: fail('Explanation feature budget exceeded')
    xtr=xtr.toarray() if hasattr(xtr,'toarray') else xtr
    xte=xte.toarray() if hasattr(xte,'toarray') else xte
    model=(RandomForestClassifier if task=='classification' else RandomForestRegressor)(n_estimators=30,max_depth=8,n_jobs=1,random_state=42)
    model.fit(xtr,ytr)
    rng=np.random.default_rng(42); idx=rng.choice(len(yte),min(1000,len(yte)),replace=False)
    score='f1_macro' if task=='classification' else 'neg_mean_absolute_error'
    perm=permutation_importance(model,xte[idx],yte.iloc[idx],n_repeats=3,random_state=42,n_jobs=1,scoring=score)
    names=prep.get_feature_names_out(); order=np.argsort(-perm.importances_mean)
    importance=[{'feature':str(names[i]),'permutation_mean':float(perm.importances_mean[i]),'permutation_std':float(perm.importances_std[i]),'native_importance':float(model.feature_importances_[i])} for i in order]
    pred=model.predict(xte)
    metrics={'macro_f1':float(f1_score(yte,pred,average='macro',zero_division=0)), 'confusion_matrix':confusion_matrix(yte,pred,labels=model.classes_).tolist(),'classes':model.classes_.tolist()} if task=='classification' else {'mae':float(mean_absolute_error(yte,pred))}
    def draw(fig,ax):
        if chart=='confusion':
            im=ax.imshow(metrics['confusion_matrix'],cmap='Blues'); fig.colorbar(im,ax=ax); labels=[str(c)[:30] for c in metrics['classes']]; ax.set_xticks(range(len(labels)),labels); ax.set_yticks(range(len(labels)),labels); ax.set_xlabel('Predicted'); ax.set_ylabel('Actual'); ax.set_title('Holdout confusion matrix'); return
        if chart in {'residual','actual_predicted'}:
            actual=np.asarray(yte); ax.scatter(pred,actual-pred if chart=='residual' else actual,s=10,alpha=.5); ax.set_xlabel('Predicted'); ax.set_ylabel('Residual' if chart=='residual' else 'Actual'); ax.set_title('Holdout '+chart.replace('_',' '));
            if chart=='residual': ax.axhline(0,linestyle='--')
            else: ax.plot([actual.min(),actual.max()],[actual.min(),actual.max()],linestyle='--')
            return
        top=importance[:15]; ax.barh([r['feature'][:60] for r in top],[r['permutation_mean'] for r in top],xerr=[r['permutation_std'] for r in top]); ax.invert_yaxis(); ax.set_title('Holdout permutation importance'); ax.set_xlabel(score+' score decrease')
    return {'chart':chart,'task':task,'model':'random_forest','train_rows':len(ytr),'test_rows':len(yte),'importance_rows':len(idx),'fit_scope':'training_only','importance_scope':'holdout_sample','scoring':score,'importance':importance,'metrics':metrics,'causal_evidence':False,**render(config,output,draw)}


def forecast_chart(config, result, output):
    def draw(fig,ax):
        h=result['holdout']; f=result['forecast']; x=np.arange(len(h)); ax.plot(x,[p['actual'] for p in h],label='Holdout actual'); ax.plot(x,[p['prediction'] for p in h],label='Holdout prediction'); ax.plot(np.arange(len(h),len(h)+len(f)),[p['prediction'] for p in f],label='Future forecast'); ax.axvline(len(h)-.5,linestyle='--'); ax.set_xlabel('Periods from holdout start'); ax.legend(); ax.set_title('Forecast evaluation and future prediction')
    return {**result,**render(config,output,draw)}
