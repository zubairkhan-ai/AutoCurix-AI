"""Structured, conservative failure evidence for the tool boundary."""
from uuid import uuid4
from .ingestion import IngestionError

class FailureSignal(ValueError):
    def __init__(self, message, code, category, stage, evidence=None, actions=()):
        super().__init__(message)
        self.details = (code, category, stage, evidence or {}, list(actions))

# Legacy validation messages are mapped exactly, not guessed from arbitrary exceptions.
RULES = {
    'Dataset not found': ('DATASET_NOT_FOUND','DATA_VALIDATION','ingestion','select_existing_dataset'),
    'Expected a dataset filename, not a path': ('INVALID_DATASET_PATH','ACCESS_VALIDATION','ingestion','provide_dataset_filename'),
    'Unsupported or unauthorized dataset': ('DATASET_NOT_ALLOWED','ACCESS_VALIDATION','ingestion','validate_dataset_access'),
    'Dataset exceeds configured byte limit': ('DATASET_BYTE_LIMIT','RESOURCE_LIMIT','ingestion','reduce_dataset_size'),
    'Grid exceeds candidate budget; use random search or increase budget': ('SEARCH_BUDGET_EXCEEDED','RESOURCE_LIMIT','search_configuration','reduce_search_space'),
    'SMOTE requires numeric features; categorical interpolation is not supported': ('SMOTE_CATEGORICAL','CONFIGURATION','preprocessing','disable_smote'),
    'SMOTE requires numeric features': ('SMOTE_CATEGORICAL','CONFIGURATION','preprocessing','disable_smote'),
    'SMOTE is classification only; AutoML balance must be none or smote': ('INVALID_BALANCE','CONFIGURATION','preprocessing','disable_smote'),
    'AutoML supports 12-100000 rows and 1-100 features': ('AUTOML_DIMENSION_LIMIT','RESOURCE_LIMIT','search_configuration','validate_dataset_dimensions'),
    'KNN imputation row budget exceeded': ('KNN_ROW_LIMIT','RESOURCE_LIMIT','preprocessing','use_median_imputation'),
    'Unsupported classifier': ('UNKNOWN_MODEL','CONFIGURATION','model_selection','select_supported_model'),
    'Unknown regression model': ('UNKNOWN_MODEL','CONFIGURATION','model_selection','select_supported_model'),
}

def describe_failure(tool, exc):
    message = str(exc)
    if isinstance(exc, FailureSignal):
        code, category, stage, evidence, actions = exc.details
    elif message in RULES and isinstance(exc, ValueError):
        code, category, stage, action = RULES[message]
        evidence, actions = {}, [action]
    elif isinstance(exc, FileExistsError):
        code, category, stage, evidence, actions = 'OUTPUT_EXISTS','IO','output',{},['choose_new_output_name']
    elif isinstance(exc, ImportError):
        code, category, stage, evidence, actions = 'DEPENDENCY_UNAVAILABLE','DEPENDENCY','execution',{},['check_dependencies']
    elif isinstance(exc, MemoryError):
        code, category, stage, evidence, actions = 'MEMORY_EXHAUSTED','RESOURCE_LIMIT','execution',{},['reduce_workload']
    elif isinstance(exc, IngestionError):
        code, category, stage, evidence, actions = 'INGESTION_FAILED','DATA_VALIDATION','ingestion',{},['inspect_dataset_format']
    else:
        code, category, stage, evidence, actions = 'UNCLASSIFIED_FAILURE','UNKNOWN','execution',{},[]
    return {'status':'tool_failed','error':message[:1000], 'failure_id':str(uuid4()), 'schema_version':1,
            'tool':tool,'failure_code':code,'category':category,'stage':stage,
            'retryable':isinstance(exc, FailureSignal) and code == 'TEMPORARY_EXECUTION','evidence':{'exception_type':type(exc).__name__, **evidence},
            'recovery_candidates':actions}
