"""Bounded, deterministic classifier registry."""
from sklearn.linear_model import LogisticRegression
from sklearn.tree import DecisionTreeClassifier
from sklearn.ensemble import RandomForestClassifier, ExtraTreesClassifier, AdaBoostClassifier, GradientBoostingClassifier
from sklearn.svm import SVC
from sklearn.neighbors import KNeighborsClassifier
from sklearn.naive_bayes import GaussianNB
from sklearn.neural_network import MLPClassifier
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, balanced_accuracy_score, confusion_matrix
from scipy.sparse import issparse
import warnings
from sklearn.exceptions import ConvergenceWarning
from .preprocessing import prepare_split
from .boosting import BOOSTERS, BoostClassifier

MODELS = ('logistic_regression','decision_tree','random_forest','extra_trees','adaboost','gradient_boosting','svm','knn','naive_bayes','mlp') + BOOSTERS

def train_classifier(df, target, model='logistic_regression', **options):
    seed = options.get('seed',42)
    factories = {
        'logistic_regression': lambda: LogisticRegression(max_iter=1000,random_state=seed),
        'decision_tree': lambda: DecisionTreeClassifier(random_state=seed),
        'random_forest': lambda: RandomForestClassifier(n_estimators=100,random_state=seed,n_jobs=1),
        'extra_trees': lambda: ExtraTreesClassifier(n_estimators=100,random_state=seed,n_jobs=1),
        'adaboost': lambda: AdaBoostClassifier(random_state=seed),
        'gradient_boosting': lambda: GradientBoostingClassifier(random_state=seed),
        'svm': lambda: SVC(), 'knn': lambda: KNeighborsClassifier(n_neighbors=min(5,len(ytr))),
        'naive_bayes': lambda: GaussianNB(), 'mlp': lambda: MLPClassifier(max_iter=500,random_state=seed),
    }
    factories.update({n: (lambda n=n: BoostClassifier(n, seed)) for n in BOOSTERS})
    if model not in factories: raise ValueError('Unsupported classifier')
    prep,Xtr,Xte,ytr,yte = prepare_split(df,target,**options)
    if model == 'naive_bayes':
        if (Xtr.shape[0]+Xte.shape[0])*Xtr.shape[1]*8 > 128_000_000: raise ValueError('Dense conversion exceeds memory budget')
        Xtr = Xtr.toarray() if issparse(Xtr) else Xtr
        Xte = Xte.toarray() if issparse(Xte) else Xte
    estimator = factories[model]()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        estimator.fit(Xtr,ytr)
    convergence_warning = any(issubclass(w.category, ConvergenceWarning) for w in caught)
    pred = estimator.predict(Xte)
    return {'convergence_warning':convergence_warning, 'accuracy':float(accuracy_score(yte,pred)), 'macro_f1':float(f1_score(yte,pred,average='macro',zero_division=0)), 'macro_precision':float(precision_score(yte,pred,average='macro',zero_division=0)), 'macro_recall':float(recall_score(yte,pred,average='macro',zero_division=0)), 'balanced_accuracy':float(balanced_accuracy_score(yte,pred)), 'confusion_matrix':confusion_matrix(yte,pred,labels=estimator.classes_).tolist(), 'classes':estimator.classes_.tolist(), 'train_rows':len(ytr),'test_rows':len(yte),'model':model,'seed':seed}
