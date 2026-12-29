"""Deterministic holdout regression with training-only preprocessing."""
from sklearn.linear_model import LinearRegression, Ridge, Lasso, ElasticNet
from sklearn.tree import DecisionTreeRegressor
from sklearn.ensemble import RandomForestRegressor, ExtraTreesRegressor, GradientBoostingRegressor
from sklearn.svm import SVR
from sklearn.neighbors import KNeighborsRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from .preprocessing import prepare_split
from .boosting import BOOSTERS, BoostRegressor


def train_regressor(df, target, model='linear_regression', seed=42, **options):
    factories = {'linear_regression': LinearRegression, 'ridge': Ridge, 'lasso': Lasso,
        'elastic_net': ElasticNet, 'decision_tree': lambda: DecisionTreeRegressor(random_state=seed),
        'random_forest': lambda: RandomForestRegressor(n_estimators=100, random_state=seed, n_jobs=1),
        'extra_trees': lambda: ExtraTreesRegressor(n_estimators=100, random_state=seed, n_jobs=1),
        'gradient_boosting': lambda: GradientBoostingRegressor(random_state=seed),
        'svr': SVR, 'knn': KNeighborsRegressor}
    factories.update({n: (lambda n=n: BoostRegressor(n, seed)) for n in BOOSTERS})
    if model not in factories: raise ValueError('Unknown regression model')
    _, Xtr, Xte, ytr, yte = prepare_split(df,target,seed=seed,task='regression',**options)
    if len(ytr)<5 or len(yte)<2: raise ValueError('Regression requires at least five training and two testing records')
    if ytr.nunique()<2: raise ValueError('Training target is constant')
    # Some estimators require dense arrays. Bound conversion before allocating.
    if hasattr(Xtr,'toarray'):
        if (Xtr.shape[0]+Xte.shape[0])*Xtr.shape[1]*8 > 128_000_000: raise ValueError('Dense feature memory limit exceeded')
        Xtr, Xte = Xtr.toarray(), Xte.toarray()
    estimator = factories[model]()
    estimator.fit(Xtr,ytr)
    pred = estimator.predict(Xte)
    mse = float(mean_squared_error(yte,pred))
    return {'model':model,'seed':seed,'train_rows':len(ytr),'test_rows':len(yte),'mae':float(mean_absolute_error(yte,pred)), 'mse':mse,'rmse':mse**.5,'r2':float(r2_score(yte,pred)) if yte.nunique()>1 else None,'fit_scope':'training_only'}
