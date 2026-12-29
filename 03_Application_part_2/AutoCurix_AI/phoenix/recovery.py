"""Opt-in, bounded recovery for read-only tools; no access-policy overrides."""
from time import perf_counter
from math import isfinite
from .failures import FailureSignal

READ_ONLY = {'forecast_series','automl_search','train_classifier','train_regressor','inspect_dataset','profile_dataset','preprocess_dataset'}
ACTIONS = {'SEARCH_BUDGET_EXCEEDED':'reduce_search_space','KNN_ROW_LIMIT':'use_median_imputation','SMOTE_CATEGORICAL':'disable_smote','UNKNOWN_MODEL':'select_supported_model','TEMPORARY_EXECUTION':'retry_temporary'}

def verify(tool, envelope):
    if envelope.get('status') != 'ok': return False
    r = envelope.get('result')
    if not isinstance(r, dict): return False
    if tool == 'automl_search':
        metrics = r.get('holdout_metrics', {})
        keys = ('accuracy','macro_f1') if r.get('task') == 'classification' else ('rmse',)
    elif tool == 'train_classifier': metrics, keys = r, ('accuracy','macro_f1')
    elif tool == 'train_regressor': metrics, keys = r, ('rmse',)
    elif tool == 'forecast_series':
        metrics, keys = r, ('mae','rmse','smape')
        future = r.get('forecast')
        if not isinstance(future,list) or not future or not all(isinstance(p,dict) and isinstance(p.get('timestamp'),str) and isinstance(p.get('prediction'),(int,float)) and isfinite(p['prediction']) for p in future): return False
    else: return isinstance(r.get('rows',r.get('train_rows')),int) and r.get('rows',r.get('train_rows')) > 0
    return all(isinstance(metrics.get(k),(int,float)) and isfinite(metrics[k]) for k in keys) and r.get('test_rows',0)>0

def recover(engine, tool, arguments, allowed=(), max_retries=1):
    if tool not in READ_ONLY or not isinstance(arguments,dict): raise ValueError('Recovery requires a supported read-only tool and dictionary arguments')
    if type(max_retries) is not int or not 0 <= max_retries <= 3: raise ValueError('Retry budget must be 0-3')
    allowed = frozenset(allowed)
    if not allowed <= set(ACTIONS.values()): raise ValueError('Unknown recovery permission')
    current = dict(arguments); history=[]; start=perf_counter(); used=set()
    for attempt in range(max_retries+1):
        result=engine.execute_result(tool,current)
        verified=verify(tool,result)
        record={'attempt':attempt+1,'arguments':dict(current),'outcome':result,'verified':verified}
        history.append(record)
        if verified: status='recovered' if attempt else 'ok'; break
        if result.get('status')=='ok': status='verification_failed'; break
        code=result.get('failure_code'); action=ACTIONS.get(code)
        if not action: status='stopped'; break
        if action not in allowed: status='approval_required'; break
        if attempt==max_retries: status='retry_budget_exhausted'; break
        if action in used and action!='retry_temporary': status='stopped'; break
        updated=dict(current)
        if action=='reduce_search_space' and tool=='automl_search': updated['method']='random'
        elif action=='use_median_imputation' and tool=='automl_search': updated['imputation']='median'
        elif action=='disable_smote' and tool in {'automl_search','train_classifier','preprocess_dataset'}: updated['balance']='none'
        elif action=='select_supported_model' and tool in {'train_classifier','train_regressor'}: updated['model']='logistic_regression' if tool=='train_classifier' else 'linear_regression'
        elif action=='select_supported_model' and tool=='forecast_series': updated['model']='naive'
        elif action=='retry_temporary' and result.get('retryable') is True: pass
        else: status='stopped'; break
        if updated==current and action!='retry_temporary': status='stopped'; break
        record['recovery_action']=action; used.add(action); current=updated
    return {'status':status,'tool':tool,'attempts':len(history),'retries':len(history)-1,'elapsed_seconds':perf_counter()-start,'history':history,'verified':history[-1]['verified']}

class TemporaryFault(FailureSignal):
    """Explicit transient fault used by the test harness, not inferred from arbitrary errors."""
    def __init__(self):
        super().__init__('Injected temporary failure','TEMPORARY_EXECUTION','EXECUTION','execution',actions=['retry_temporary'])
