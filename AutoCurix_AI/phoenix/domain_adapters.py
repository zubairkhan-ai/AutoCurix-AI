"""Explicit adapters; the registry itself has no domain dependencies."""
import errno
from dataclasses import replace

from .capabilities import Argument as A, Capability, CapabilityRegistry
from .tools import ToolEngine, ToolError
from .ingestion import IngestionError
from .failures import FailureSignal, describe_failure

DESCRIPTIONS={
 'train_classifier':'Fit or build a classifier from labeled data; training only, not prediction or saving',
 'train_regressor':'Train a regression model to predict a numeric target column from a dataset',
 'analyze_dataset':'Explore dataset statistics, missing values, distributions and correlations',
 'automl_search':'Compare and tune supervised machine learning models using cross validation',
 'forecast_series':'Predict future time series values from chronological observations',
 'list_datasets':'List available dataset files',
 'predict_model':'Apply an already saved model to new input records; not model training',
 'save_model':'Explicitly persist a trained model to a named artifact',
 'generate_report':'Create a report from dataset analysis or existing evidence',
}


# Reviewed locally for repeatability. New capabilities and contract versions
# do not inherit permission merely by declaring "read".
REPEATABLE_READS = frozenset(
    ("data_science", name, 1) for name in (
        "list_datasets", "inspect_dataset", "profile_dataset", "analyze_dataset",
        "preprocess_dataset", "train_classifier", "train_regressor", "forecast_series",
        "explore_clusters", "automl_search")
) | {("software_engineering", "check_python_syntax", 1)}


def _read_result(engine, name, arguments):
    """Classify a narrow set of real OS failures before losing the exception chain."""
    try:
        return {"status": "ok", "tool": name, "result": engine.execute(name, arguments)}
    except ToolError as exc:
        cause = exc.__cause__
        if isinstance(cause, IngestionError):
            cause = cause.__cause__
        if not isinstance(cause, OSError):
            return exc.to_dict()
        winerror = getattr(cause, "winerror", None)
        if winerror in (32, 33):
            condition = "sharing_violation"
        elif winerror is None and cause.errno in (errno.EAGAIN, errno.EBUSY):
            condition = "resource_busy"
        elif winerror is None and cause.errno == errno.ETIMEDOUT:
            condition = "read_timeout"
        else:
            return exc.to_dict()
        return describe_failure(name, FailureSignal(
            "Temporary read failure", "TEMPORARY_EXECUTION", "EXECUTION", "execution",
            {"io_condition": condition}, actions=["retry_temporary"]))


def build_registry(config, *, detect_transient_reads=False):
    engine=ToolEngine(config)
    registry=CapabilityRegistry()
    s=A('string'); req=A('string',True); b=A('boolean'); i=A('integer'); n=A('number'); nullable=A('string',nullable=True)
    f={'file_name':req}; t={**f,'target':req}; out={'output_name':req}
    prep={'imputation':s,'scaling':s,'encoding':s,'seed':i,'reduction':s,'feature_count':A('integer',nullable=True,minimum=1),'power':b,'balance':s}
    forecast={**t,'time_column':req,'model':s,'horizon':A('integer',minimum=1,maximum=100),'window':A('integer',minimum=1,maximum=50),'alpha':A('number',minimum=0,maximum=1)}
    specs={
      'list_datasets':({},'read',('datasets',)), 'profile_dataset':(f,'read',('rows','columns')), 'inspect_dataset':(f,'read',('rows','columns')),
      'analyze_dataset':({**f,'target':nullable},'read',('rows','profiles')), 'clean_dataset':({**f,**out},'write',('output',)),
      'clean_advanced':({**f,'output_name':nullable,'target':nullable,'normalize_text':b,'drop_missing_target':b,'numeric_columns':A('array'),'dry_run':b,'drop_duplicates':b,'replace_infinite':b},'write',('dry_run',)),
      'preprocess_dataset':({**t,**prep},'read',('train_rows','test_rows')), 'train_classifier':({**t,**prep,'model':s},'read',('accuracy','macro_f1')),
      'train_regressor':({**t,**prep,'model':s},'read',('rmse',)), 'explore_clusters':({**f,'model':s,'clusters':i,'contamination':n,'exclude':A('array')},'read',('rows','labels')),
      'automl_search':({**t,'task':s,'folds':A('integer',minimum=2,maximum=5),'seed':i,'method':s,'budget':A('integer',minimum=1,maximum=30),'expanded':b,'imputation':s,'boosting':b,'reduction':s,'feature_count':prep['feature_count'],'balance':s},'read',('holdout_metrics',)),
      'forecast_series':(forecast,'read',('forecast','rmse')), 'visualize_forecast':({**forecast,**out},'write',('artifact','sha256')),
      'visualize_dataset':({**f,**out,'chart':s,'column':nullable,'second_column':nullable},'write',('artifact','sha256')),
      'explain_model':({**t,**out,'task':s,'chart':s},'write',('artifact','sha256')),
      'save_model':({**t,'model_id':req,'task':s},'write',('artifact','sha256')), 'predict_model':({'model_id':req,'file_name':nullable,'record':A('object',nullable=True)},'read',('predictions',)),
      'list_models':({},'read',('models',)), 'inspect_model':({'model_id':req},'read',('sha256',)),
      'generate_report':({**out,'file_name':nullable,'target':nullable,'task':nullable,'evidence':A('array',nullable=True)},'write',('artifact','sha256'))}
    if set(specs)!=set(engine.registry): raise RuntimeError('Capability coverage mismatch')
    meanings={'target':'Literal name of the target column, even if it resembles a verb', 'file_name':'Input dataset filename', 'output_name':'Requested output filename', 'seed':'Explicit random seed integer', 'model':'Requested algorithm name', 'model_id':'Identifier of a persisted model'}
    for name,(args,permission,fields) in specs.items():
        args={k:replace(a,description=meanings.get(k,k.replace('_',' ')),explicit_label=k in ('target','seed')) for k,a in args.items()}
        if name == 'train_classifier':
            args['model'] = replace(args['model'], description=args['model'].description +
                ' [clarification aliases: classifier type|classification algorithm]')
        if name in ('train_classifier', 'train_regressor', 'preprocess_dataset'):
            args['imputation'] = replace(args['imputation'], description=args['imputation'].description +
                ' [clarification aliases: additional preprocessing|preprocessing required]')
        contract = Capability(name, 'data_science', DESCRIPTIONS.get(name, name.replace('_', ' ')),
                              args, permission, fields)
        repeatable = (contract.domain, name, contract.version) in REPEATABLE_READS
        if detect_transient_reads and permission == "read" and repeatable:
            registry.register(contract, lambda arguments, name=name: _read_result(engine, name, arguments))
        else:
            registry.register(contract, lambda arguments, name=name: engine.execute_result(name, arguments))
    # Reuse the training backend's names without changing the public tool schema.
    from .classification import MODELS
    registry.register_optional_selector("train_classifier", "model", MODELS)
    return registry

def _python_sentence_period(prefix, snippet):
    """In prose, treat one final period after a numeric token as punctuation.

    An unquoted trailing '2.' can also mean a float. Delimit literal code
    or write '2.0' to make that intent explicit. Never repair syntax here.
    """
    import io
    import re
    import tokenize

    if (not snippet[-1:].isdigit() or any(c in snippet for c in "\r\n`")
            or not re.search(r"\b(?:syntax|code|source|snippet)(?:[ \t]+(?:of|for|in|is))?[ \t]+\Z",
                             prefix, re.I)
            or re.search(r"\b(?:verbatim|literal|exact|exactly|raw)\s", prefix, re.I)):
        return False
    # Lex only. A digit inside a comment, identifier or string is not a
    # numeric token. Preserve incomplete input for the syntax checker.
    last = None
    try:
        for token in tokenize.generate_tokens(io.StringIO(snippet).readline):
            if token.type in (tokenize.ERRORTOKEN, tokenize.COMMENT):
                return False
            if token.type not in (tokenize.NEWLINE, tokenize.ENDMARKER):
                last = token
    except (tokenize.TokenError, SyntaxError):
        return False
    return last is not None and last.type == tokenize.NUMBER and last.end == (1, len(snippet))


def register_software_probe(registry):
    """Minimal real second-domain tool: parse Python syntax, never execute it."""
    import ast
    def check(args):
        try:
            tree=ast.parse(args['source'])
            return {'status':'ok','tool':'check_python_syntax','result':{'valid':True,'node_count':sum(1 for _ in ast.walk(tree))}}
        except SyntaxError as exc:
            return describe_failure('check_python_syntax',FailureSignal(exc.msg,'PYTHON_SYNTAX_ERROR','CODE_VALIDATION','syntax',{'line':exc.lineno}))
    registry.register(Capability('check_python_syntax','software_engineering','Check or validate Python source code syntax, detect syntax errors using AST parsing; never execute code',{'source':A('string',True)},result_fields=('valid','node_count')),check)
    # Older registry implementations may support invocation alone.
    register_rule = getattr(registry, 'register_sentence_period_rule', None)
    if callable(register_rule):
        register_rule('check_python_syntax', 'source', _python_sentence_period)


def artifact_dependency_roles():
    """Trusted adapter metadata; identifiers are literal, not runtime outputs."""
    roles = {name: (("consume", "file_name", "dataset"),) for name in (
        "profile_dataset", "inspect_dataset", "analyze_dataset", "preprocess_dataset",
        "train_classifier", "train_regressor", "automl_search", "explore_clusters")}
    roles["clean_dataset"] = (("consume", "file_name", "dataset"), ("produce", "output_name", "dataset"))
    return roles
