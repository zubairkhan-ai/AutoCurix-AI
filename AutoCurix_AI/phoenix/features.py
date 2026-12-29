"""Optional train-fitted feature reduction and random class balancing."""
import numpy as np
from scipy.sparse import issparse
from sklearn.decomposition import PCA
from sklearn.feature_selection import SelectKBest, f_classif, r_regression


def classification_scores(X, y):
    # Infinite F scores are meaningful for perfect separation; NaN denotes
    # undefined scores (e.g. constant features). Preserve both for diagnostics.
    with np.errstate(divide='ignore', invalid='ignore'):
        scores, pvalues = f_classif(X, y)
    return scores, pvalues


def regression_scores(X, y):
    return np.square(r_regression(X, y, force_finite=True))


def reduce_features(train, test, y, method='none', count=None, task='classification'):
    if method == 'none':
        if count is not None: raise ValueError('Feature count requires a reduction method')
        return train, test, None
    if method not in ('select', 'pca') or not isinstance(count, int) or isinstance(count, bool) or count < 1 or count > train.shape[1]:
        raise ValueError('Invalid feature reduction or count')
    if method == 'pca':
        if count > train.shape[0]: raise ValueError('PCA count exceeds training rows')
        if (train.shape[0]+test.shape[0])*train.shape[1]*8 > 128_000_000: raise ValueError('PCA dense memory limit exceeded')
        train = train.toarray() if issparse(train) else train
        test = test.toarray() if issparse(test) else test
        reducer = PCA(n_components=count, svd_solver='full')
    else:
        reducer = SelectKBest(classification_scores if task == 'classification' else regression_scores, k=count)
    return reducer.fit_transform(train,y), reducer.transform(test), reducer


def balance_training(X, y, method='none', seed=42):
    if method == 'none': return X,y
    if method not in ('over','under'): raise ValueError('Unknown balancing method')
    rng = np.random.default_rng(seed)
    labels = np.asarray(y)
    groups = [np.flatnonzero(labels == c) for c in np.unique(labels)]
    size = (max if method == 'over' else min)(map(len,groups))
    if size*len(groups)>1_000_000 or size*len(groups)*X.shape[1]*8>128_000_000: raise ValueError('Balancing memory budget exceeded')
    indices = np.concatenate([np.concatenate([g,rng.choice(g,size-len(g),replace=True)]) if method=='over' else rng.choice(g,size,replace=False) for g in groups])
    rng.shuffle(indices)
    return X[indices], y.iloc[indices]
