"""Univariate regular-frequency forecasting with a fixed chronological holdout."""
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from .failures import FailureSignal

MODELS = ('naive', 'moving_average', 'exponential_smoothing', 'lag_regression')

def fail(message, code, evidence=None, actions=(), category='DATA_VALIDATION'):
    raise FailureSignal(message, code, category, 'forecast_preparation', evidence, actions)

def predict(history, model, horizon, window, alpha):
    values = list(map(float, history))
    if model == 'exponential_smoothing':
        level = values[0]
        for v in values[1:]: level = alpha*v+(1-alpha)*level
        return np.full(horizon, level)
    if model == 'lag_regression':
        x = np.lib.stride_tricks.sliding_window_view(np.asarray(values), window+1)
        estimator = LinearRegression().fit(x[:, :-1], x[:, -1])
    result = []
    for _ in range(horizon):
        if model == 'naive': v = values[-1]
        elif model == 'moving_average': v = float(np.mean(values[-window:]))
        else: v = float(estimator.predict([values[-window:]])[0])
        values.append(v); result.append(v)
    return np.asarray(result)

def forecast(df, target, time_column, model='naive', horizon=5, window=3, alpha=.3):
    if model not in MODELS:
        fail('Unsupported forecast model', 'UNKNOWN_MODEL', {'supported_models':list(MODELS)}, ['select_supported_model'], 'CONFIGURATION')
    if type(horizon) is not int or not 1 <= horizon <= 100 or type(window) is not int or not 1 <= window <= 50 or not isinstance(alpha,(int,float)) or not 0 < alpha <= 1:
        fail('Invalid forecast parameters', 'FORECAST_PARAMETERS', category='CONFIGURATION')
    if time_column not in df.columns or time_column == target:
        fail('Invalid time column', 'TIME_COLUMN_INVALID', {'requested_time_column':str(time_column)[:200]}, ['request_time_column_correction'])
    if not 20 <= len(df) <= 100000:
        fail('Forecast requires 20-100000 observations', 'FORECAST_ROW_LIMIT', {'rows':len(df)}, category='RESOURCE_LIMIT')
    if pd.api.types.is_numeric_dtype(df[time_column]):
        fail('Time column must contain date strings or timestamps', 'TIME_INVALID')
    dates = pd.to_datetime(df[time_column], errors='coerce', utc=True, format='mixed')
    if dates.isna().any(): fail('Invalid timestamps', 'TIME_INVALID', {'invalid_count':int(dates.isna().sum())})
    if dates.duplicated().any(): fail('Duplicate timestamps', 'TIME_DUPLICATE', {'duplicate_count':int(dates.duplicated().sum())})
    y = pd.to_numeric(df[target], errors='coerce').to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(y).all() or np.max(np.abs(y)) > 1e100: fail('Target must contain finite bounded numeric values', 'FORECAST_TARGET_INVALID')
    order = np.argsort(dates.to_numpy()); dates = pd.DatetimeIndex(dates.iloc[order]); y = y[order]
    freq = pd.infer_freq(dates)
    if freq is None: fail('Irregular time intervals', 'TIME_IRREGULAR', actions=['request_regular_series'])
    ntest = min(100, max(1, len(y)//4)); train = y[:-ntest]; test = y[-ntest:]
    if model in ('moving_average','lag_regression') and len(train) < 2*window+1:
        fail('Insufficient training history for window', 'FORECAST_WINDOW_LIMIT', category='CONFIGURATION')
    pred = predict(train, model, ntest, window, alpha)
    future = predict(y, model, horizon, window, alpha)
    if not np.isfinite(pred).all() or not np.isfinite(future).all() or max(np.max(np.abs(pred)),np.max(np.abs(future))) > 1e140:
        fail('Forecast produced unstable values', 'FORECAST_UNSTABLE', category='EXECUTION')
    error = test-pred; denom = np.abs(test)+np.abs(pred)
    smape = np.divide(2*np.abs(error), denom, out=np.zeros_like(error), where=denom!=0)
    try: future_dates = pd.date_range(dates[-1], periods=horizon+1, freq=freq)[1:]
    except (ValueError, OverflowError) as exc: fail('Future timestamps exceed supported range', 'TIME_RANGE_LIMIT')
    return {'model':model,'frequency':freq,'timezone':'UTC','train_rows':len(train),'test_rows':ntest,'fit_scope':'chronological_training_only','evaluation_mode':'fixed_origin_recursive','train_end':dates[-ntest-1].isoformat(),'test_start':dates[-ntest].isoformat(),'mae':float(np.mean(np.abs(error))),'rmse':float(np.sqrt(np.mean(error**2))),'smape':float(100*np.mean(smape)),'baseline_mae':float(np.mean(np.abs(test-train[-1]))),'holdout':[{'timestamp':d.isoformat(),'actual':float(a),'prediction':float(p)} for d,a,p in zip(dates[-ntest:],test,pred)],'future_fit_scope':'all_observed_data','forecast':[{'timestamp':d.isoformat(),'prediction':float(p)} for d,p in zip(future_dates,future)]}
