"""Bounded exploratory clustering and anomaly detection (in-sample)."""
import numpy as np
from sklearn.cluster import KMeans, DBSCAN, AgglomerativeClustering
from sklearn.mixture import GaussianMixture
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import silhouette_score


def explore(frame, model='kmeans', clusters=3, contamination=.1, exclude=()):
    if not 5 <= len(frame) <= 5000:
        raise ValueError('Exploration requires 5 to 5000 rows')
    if any(c not in frame for c in exclude):
        raise ValueError('Unknown excluded column')
    x = frame.drop(columns=list(exclude)).select_dtypes(include='number').replace([np.inf,-np.inf],np.nan)
    if not x.shape[1] or x.shape[1]>100 or x.isna().all().any():
        raise ValueError('Requires 1 to 100 numeric features without all-missing columns')
    if not 2 <= clusters < len(x) or not 0 < contamination <= .5:
        raise ValueError('Invalid clusters or contamination')
    z = StandardScaler().fit_transform(SimpleImputer(strategy='median').fit_transform(x))
    models = {'kmeans':KMeans(n_clusters=clusters,random_state=42,n_init=10), 'dbscan':DBSCAN(), 'agglomerative':AgglomerativeClustering(n_clusters=clusters), 'gmm':GaussianMixture(n_components=clusters,random_state=42), 'isolation_forest':IsolationForest(contamination=contamination,random_state=42), 'lof':LocalOutlierFactor(n_neighbors=min(20,len(x)-1),contamination=contamination)}
    if model not in models: raise ValueError('Unknown exploration model')
    labels = models[model].fit_predict(z)
    counts = {str(int(k)):int(v) for k,v in zip(*np.unique(labels,return_counts=True))}
    anomaly = model in ('isolation_forest','lof')
    mask = labels != -1
    score = None
    if not anomaly and 2 <= len(np.unique(labels[mask])) < mask.sum():
        score = float(silhouette_score(z[mask],labels[mask]))
    return {'model':model,'rows':len(x),'features':list(x.columns),'ignored_columns':[str(c) for c in frame if c not in x], 'label_counts':counts,'labels':labels.tolist(),'silhouette':score,'anomaly_count':counts.get('-1',0) if anomaly else None,'noise_count':counts.get('-1',0) if not anomaly else None,'fit_scope':'exploratory_full_dataset'}
