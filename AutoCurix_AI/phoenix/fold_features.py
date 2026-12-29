"""Cloneable fold-local transforms with bounded allocation."""
import numpy as np
from scipy.sparse import issparse
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.decomposition import PCA
from sklearn.feature_selection import SelectKBest
from .features import classification_scores, regression_scores

class FoldReducer(TransformerMixin, BaseEstimator):
    def __init__(self, method='select', count=1, task='classification'):
        self.method=method; self.count=count; self.task=task
    def _input(self,X):
        if self.method=='pca':
            if X.shape[0]*X.shape[1]*8>128_000_000: raise ValueError('PCA dense memory limit exceeded')
            return X.toarray() if issparse(X) else X
        return X
    def fit(self,X,y=None):
        if self.count> X.shape[1] or (self.method=='pca' and self.count>X.shape[0]): raise ValueError('Feature count exceeds fold dimensions')
        self.reducer_=PCA(n_components=self.count,svd_solver='full') if self.method=='pca' else SelectKBest(classification_scores if self.task=='classification' else regression_scores,k=self.count)
        self.reducer_.fit(self._input(X),y)
        return self
    def transform(self,X): return self.reducer_.transform(self._input(X))

class FoldSMOTE(BaseEstimator):
    def __init__(self, seed=42): self.seed=seed
    def fit_resample(self,X,y):
        from imblearn.over_sampling import SMOTE
        _,counts=np.unique(y,return_counts=True)
        if len(counts)<2 or min(counts)<2: raise ValueError('SMOTE needs at least two training examples per class')
        rows=int(max(counts))*len(counts)
        if rows>1_000_000 or rows*X.shape[1]*8>128_000_000: raise ValueError('SMOTE memory budget exceeded')
        self.sampler_=SMOTE(random_state=self.seed,k_neighbors=min(5,int(min(counts))-1))
        return self.sampler_.fit_resample(X,y)
