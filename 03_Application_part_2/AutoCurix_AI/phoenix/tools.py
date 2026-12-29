"""Allowlisted deterministic dataset tools. No arbitrary code execution."""
import pandas as pd
from inspect import signature
from .failures import FailureSignal, describe_failure
from .ingestion import DatasetStore
from .eda import analyze
from .cleaning import clean_frame
from .preprocessing import summarize, prepare_split
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, f1_score

class ToolError(ValueError):
    def __init__(self, message, failure=None):
        super().__init__(message)
        self.failure = failure

    def to_dict(self):
        return self.failure or {"status":"tool_failed", "error":str(self)}

class ToolEngine:
    def __init__(self, config):
        self.config = config
        self.store = DatasetStore(config)
        self.registry = {'generate_report':self.generate_report,'save_model':self.save_model,'predict_model':self.predict_model,'list_models':self.list_models,'inspect_model':self.inspect_model,'visualize_dataset': self.visualize, 'explain_model': self.explain, 'visualize_forecast': self.visualize_forecast, 'forecast_series': self.forecast, 'automl_search': self.automl, 'preprocess_dataset': self.preprocess, 'clean_advanced': self.clean_advanced, 'analyze_dataset': self.analyze, 'profile_dataset': self.store.profile, 'list_datasets': self.store.list_datasets, 'inspect_dataset': self.inspect, 'clean_dataset': self.clean, 'train_classifier': self.train, 'train_regressor': self.regress, 'explore_clusters': self.explore}

    def load(self, file_name):
        return self.store.load(file_name)[0]

    def analyze(self, file_name, target=None):
        return analyze(self.load(file_name), target)

    def inspect(self, file_name):
        df = self.load(file_name)
        return {'rows': len(df), 'columns': list(df.columns), 'missing_values': {k:int(v) for k,v in df.isna().sum().items()}, 'duplicates': int(df.duplicated().sum()), 'data_types': {k:str(v) for k,v in df.dtypes.items()}}

    def clean(self, file_name, output_name):
        df = self.load(file_name)
        path = self.config.dataset_path(output_name)
        cleaned = df.drop_duplicates()
        # Do not impute before splitting; avoid leakage.
        with path.open('x', encoding='utf-8', newline='') as handle:
            cleaned.to_csv(handle, index=False)
        return {'output': output_name, 'rows': len(cleaned), 'duplicates_removed': len(df)-len(cleaned)}

    def clean_advanced(self, file_name, output_name=None, target=None, normalize_text=False,
                       drop_missing_target=False, numeric_columns=(), dry_run=False,
                       drop_duplicates=True, replace_infinite=True):
        df, audit = clean_frame(self.load(file_name), target=target,
            normalize_text=normalize_text, drop_missing_target=drop_missing_target,
            numeric_columns=numeric_columns, drop_duplicates=drop_duplicates,
            replace_infinite=replace_infinite)
        if not dry_run:
            if not isinstance(output_name, str) or not output_name or any(x in output_name for x in ('/', chr(92), ':')):
                raise ToolError('Expected an output CSV filename')
            path = self.config.dataset_path(output_name)
            with path.open('x', encoding='utf-8', newline='') as handle:
                df.to_csv(handle, index=False)
        return {**audit, 'dry_run':dry_run, 'output':None if dry_run else output_name}

    def supervised_data(self, file_name, target):
        df = self.load(file_name)
        if target not in df.columns:
            raise FailureSignal("Target must exist", "TARGET_NOT_FOUND", "DATA_VALIDATION", "preprocessing",
                {"requested_target":str(target)[:200], "available_columns":[str(c)[:200] for c in df.columns[:100]], "column_count":len(df.columns)},
                ["request_target_correction"])
        return df

    def preprocess(self, file_name, target, **options):
        return summarize(self.supervised_data(file_name, target), target, **options)

    def train(self, file_name, target, **options):
        from .classification import train_classifier
        return train_classifier(self.supervised_data(file_name, target), target, **options)

    def regress(self, file_name, target, **options):
        from .regression import train_regressor
        return train_regressor(self.supervised_data(file_name, target), target, **options)

    def explore(self, file_name, **options):
        from .unsupervised import explore
        return explore(self.load(file_name), **options)

    def automl(self, file_name, target, **options):
        from .automl import search_models
        return search_models(self.supervised_data(file_name, target), target, **options)

    def forecast(self, file_name, target, time_column, model="naive", horizon=5, window=3, alpha=.3):
        from .forecasting import forecast
        return forecast(self.supervised_data(file_name, target), target, time_column, model, horizon, window, alpha)

    def visualize(self, file_name, output_name, chart='histogram', column=None, second_column=None):
        from .visualization import visualize
        return visualize(self.config, self.load(file_name), output_name, chart, column, second_column)

    def explain(self, file_name, target, output_name, task='classification', chart='importance'):
        from .visualization import explain
        return explain(self.config, self.supervised_data(file_name,target), target, output_name, task, chart)

    def visualize_forecast(self, file_name, target, time_column, output_name, model='naive', horizon=5, window=3, alpha=.3):
        from .visualization import forecast_chart
        return forecast_chart(self.config, self.forecast(file_name,target,time_column,model,horizon,window,alpha), output_name)

    def save_model(self,file_name,target,model_id,task='classification'):
        from .persistence import train_save
        return train_save(self.config,self.supervised_data(file_name,target),target,model_id,task)

    def predict_model(self,model_id,file_name=None,record=None):
        from .persistence import predict
        if (file_name is None)==(record is None) or (record is not None and not isinstance(record,dict)):
            raise FailureSignal('Provide exactly one dataset or record','PREDICTION_SCHEMA_MISMATCH','DATA_VALIDATION','prediction')
        return predict(self.config,model_id,self.load(file_name) if file_name is not None else pd.DataFrame([record]))

    def list_models(self):
        from .persistence import list_models
        return list_models(self.config)

    def inspect_model(self,model_id):
        from .persistence import load
        p,digest=load(self.config,model_id)
        return {**p,'sha256':digest}

    def generate_report(self, output_name, file_name=None, target=None, task=None, evidence=None):
        from .reporting import report, fail
        if evidence is None:
            if file_name is None or task not in (None,'classification','regression'):
                fail('Provide dataset and optional supervised task')
            evidence=[self.execute_result('analyze_dataset',dict(file_name=file_name,target=target))]
            if task is not None:
                evidence.append(self.execute_result('train_classifier' if task=='classification' else 'train_regressor',dict(file_name=file_name,target=target)))
        elif file_name is not None or target is not None or task is not None:
            fail('Use either supplied evidence or dataset mode')
        return report(self.config,output_name,evidence)

    def execute(self, name, arguments):
        try:
            if not isinstance(name, str) or name not in self.registry:
                raise FailureSignal('Unknown tool: '+str(name), 'UNKNOWN_TOOL', 'CONFIGURATION', 'dispatch', actions=['select_registered_tool'])
            if not isinstance(arguments, dict):
                raise FailureSignal('Arguments must be a dictionary', 'INVALID_ARGUMENTS', 'CONFIGURATION', 'dispatch')
            try:
                signature(self.registry[name]).bind(**arguments)
            except TypeError as exc:
                raise FailureSignal(str(exc), 'INVALID_ARGUMENTS', 'CONFIGURATION', 'dispatch', actions=['validate_tool_arguments']) from exc
            return self.registry[name](**arguments)
        except (ValueError, TypeError, OSError, ImportError, MemoryError, RuntimeError) as exc:
            failure = describe_failure(str(name)[:200], exc)
            raise ToolError(str(exc), failure) from exc

    def execute_result(self, name, arguments):
        """Agent-facing result envelope; legacy execute still raises ToolError."""
        try:
            return {'status':'ok', 'tool':name, 'result':self.execute(name, arguments)}
        except ToolError as exc:
            return exc.to_dict()
