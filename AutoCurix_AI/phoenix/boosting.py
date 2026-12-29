"""Optional CPU boosting estimators with label-safe classification."""
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.preprocessing import LabelEncoder

BOOSTERS = ('xgboost', 'lightgbm', 'catboost')

def make_booster(name, classification, seed=42):
    try:
        if name == 'xgboost':
            from xgboost import XGBClassifier, XGBRegressor
            return (XGBClassifier if classification else XGBRegressor)(n_estimators=50, max_depth=3, n_jobs=1, random_state=seed, verbosity=0)
        if name == 'lightgbm':
            from lightgbm import LGBMClassifier, LGBMRegressor
            return (LGBMClassifier if classification else LGBMRegressor)(n_estimators=50, max_depth=3, min_child_samples=2, n_jobs=1, random_state=seed, verbosity=-1)
        if name == 'catboost':
            from catboost import CatBoostClassifier, CatBoostRegressor
            return (CatBoostClassifier if classification else CatBoostRegressor)(iterations=50, depth=3, thread_count=1, random_seed=seed, verbose=False, allow_writing_files=False)
    except ImportError as exc:
        raise ValueError(f'Optional boosting dependency unavailable: {name}') from exc
    raise ValueError('Unknown boosting model')

class BoostClassifier(ClassifierMixin, BaseEstimator):
    def __init__(self, name='xgboost', seed=42):
        self.name = name
        self.seed = seed

    def fit(self, X, y):
        self.encoder_ = LabelEncoder().fit(y)
        self.classes_ = self.encoder_.classes_
        self.estimator_ = make_booster(self.name, True, self.seed)
        self.estimator_.fit(X, self.encoder_.transform(y))
        return self

    def predict(self, X):
        if self.name == 'lightgbm':
            import numpy as np
            raw = self.estimator_.booster_.predict(X)
            labels = (raw > .5).astype(int) if raw.ndim == 1 else np.argmax(raw, axis=1)
        else:
            labels = self.estimator_.predict(X).astype(int).ravel()
        return self.encoder_.inverse_transform(labels)

from sklearn.base import RegressorMixin

class BoostRegressor(RegressorMixin, BaseEstimator):
    def __init__(self, name='xgboost', seed=42):
        self.name = name
        self.seed = seed

    def fit(self, X, y):
        self.estimator_ = make_booster(self.name, False, self.seed)
        self.estimator_.fit(X, y)
        return self

    def predict(self, X):
        return (self.estimator_.booster_.predict(X) if self.name == "lightgbm" else self.estimator_.predict(X)).ravel()
