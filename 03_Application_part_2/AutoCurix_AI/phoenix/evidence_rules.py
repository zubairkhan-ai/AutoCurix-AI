"""Versioned tool evidence rules. Only publish fixed labels and bounded facts."""
from dataclasses import dataclass
from uuid import UUID

from .controlled_recovery import _transient
from .failures import RULES
from .verification import key
from .work_adapters import READS, _CATEGORY


@dataclass(frozen=True)
class Rule:
    category: str
    envelope_category: str
    stage: str | tuple[str, ...]
    field: str | None = None


def _group(category, envelope, stage, codes):
    return {code: Rule(category, envelope, stage) for code in codes.split()}


_COMMON = {
    **_group("dispatch", "CAPABILITY", "dispatch", "DISPATCH_FAILED"),
    **_group("contract", "CAPABILITY", "capability_boundary",
             "UNKNOWN_CAPABILITY INVALID_CAPABILITY_ARGUMENTS CAPABILITY_HANDLER_FAILED"),
    **_group("approval", "CAPABILITY", "capability_boundary", "CAPABILITY_APPROVAL_REQUIRED"),
    **_group("resource", "RESOURCE_LIMIT", "execution", "MEMORY_EXHAUSTED"),
    **_group("dependency", "DEPENDENCY", "execution", "DEPENDENCY_UNAVAILABLE"),
}
_LOCAL = {
    **_group("access", "ACCESS_VALIDATION", "local_read", "UNSAFE_LOCAL_INPUT"),
    **_group("access", "IO", "local_read", "LOCAL_READ_DENIED"),
    **_group("resource", "RESOURCE_LIMIT", "local_read", "LOCAL_INPUT_TOO_LARGE"),
    **_group("io", "IO", "local_read", "UNSTABLE_LOCAL_INPUT"),
    **_group("input", "INPUT", "local_read", "INVALID_LOCAL_TEXT"),
}
_SPECIFIC = {
    ("software_engineering", "check_python_syntax", 1): {
        "PYTHON_SYNTAX_ERROR": Rule("syntax", "CODE_VALIDATION", "syntax", "source")},
    ("software_engineering", "inspect_module", 1): {
        "MODULE_SYNTAX_ERROR": Rule("syntax", "INPUT", "analysis", "module"),
        "MODULE_NOT_FOUND": Rule("input", "INPUT", "local_read", "module"),
        **_group("resource", "INPUT", "analysis", "MODULE_OUTLINE_LIMIT MODULE_PARSE_LIMIT")},
    ("research_assistant", "search_document", 1): {
        "QUERY_NOT_FOUND": Rule("input", "INPUT", "analysis", "query"),
        "DOCUMENT_NOT_FOUND": Rule("input", "INPUT", "local_read", "document"),
        "CITATION_LIMIT": Rule("resource", "INPUT", "analysis")},
    ("business_automation", "route_ticket", 1): {
        "UNKNOWN_TICKET_CATEGORY": Rule("input", "INPUT", "analysis", "category"),
        "INVALID_ROUTING_POLICY": Rule("configuration", "INPUT", "analysis"),
        "ROUTING_POLICY_MISSING": Rule("configuration", "INPUT", "local_read")},
}
_DS_GROUPS = {"DATA_VALIDATION": "input", "ACCESS_VALIDATION": "access",
              "RESOURCE_LIMIT": "resource", "CONFIGURATION": "configuration"}
_DATA = {
    **{code: Rule(_DS_GROUPS[group], group, stage)
       for code, group, stage, _ in RULES.values()},
    "INGESTION_FAILED": Rule("input", "DATA_VALIDATION", "ingestion", "file_name"),
    "DATASET_NOT_FOUND": Rule("input", "DATA_VALIDATION", "ingestion", "file_name"),
    "TARGET_NOT_FOUND": Rule("input", "DATA_VALIDATION", "preprocessing", "target"),
    "OUTPUT_EXISTS": Rule("conflict", "IO", "output"),
    **_group("input", "DATA_VALIDATION", "model_registry",
             "MODEL_SCHEMA_INVALID MODEL_NOT_FOUND PREDICTION_INVALID PREDICTION_SCHEMA_MISMATCH"),
    **_group("integrity", "DATA_VALIDATION", "model_registry", "MODEL_INTEGRITY_FAILED"),
    **_group("access", "DATA_VALIDATION", "model_registry", "MODEL_PATH_INVALID"),
    **_group("configuration", "DATA_VALIDATION", "model_registry", "MODEL_VERSION_UNSUPPORTED"),
    **_group("resource", "DATA_VALIDATION", "model_registry", "MODEL_RESOURCE_LIMIT"),
    **_group("input", "DATA_VALIDATION", "forecast_preparation",
             "TIME_COLUMN_INVALID TIME_INVALID TIME_DUPLICATE TIME_IRREGULAR TIME_RANGE_LIMIT FORECAST_TARGET_INVALID"),
    **_group("configuration", "CONFIGURATION", "forecast_preparation", "FORECAST_PARAMETERS FORECAST_WINDOW_LIMIT"),
    **_group("resource", "RESOURCE_LIMIT", "forecast_preparation", "FORECAST_ROW_LIMIT"),
    **_group("execution", "EXECUTION", "forecast_preparation", "FORECAST_UNSTABLE"),
    **_group("integrity", "DATA_VALIDATION", "reporting", "REPORT_ARTIFACT_INTEGRITY"),
    **_group("resource", "DATA_VALIDATION", "reporting", "REPORT_SIZE_LIMIT"),
    **_group("access", "DATA_VALIDATION", "reporting", "REPORT_PATH_INVALID"),
    **_group("input", "DATA_VALIDATION", "reporting", "REPORT_INVALID"),
    **_group("configuration", "CONFIGURATION", "visualization", "VISUALIZATION_INVALID"),
    **_group("access", "CONFIGURATION", "visualization", "ARTIFACT_PATH_INVALID"),
    **_group("resource", "CONFIGURATION", "visualization", "ARTIFACT_SIZE_LIMIT"),
}


# A code belonging to one operation must not be attributed to an unrelated tool.
_DATA_STAGES = {
    "forecast_preparation": {"forecast_series", "visualize_forecast"},
    "visualization": {"explain_model", "visualize_dataset", "visualize_forecast"},
    "model_registry": {"save_model", "predict_model", "inspect_model", "list_models"},
    "reporting": {"generate_report"},
    "model_selection": {"train_classifier", "train_regressor", "automl_search"},
    "search_configuration": {"automl_search"},
    "output": {"clean_dataset", "clean_advanced", "save_model", "generate_report",
               "explain_model", "visualize_forecast", "visualize_dataset"},
}


def rules_for(contract):
    """Additional trusted adapters can register a table for a new contract key."""
    domain, name, version = contract
    rules = dict(_COMMON)
    if domain == "data_science" and version == 1:
        rules.update({code: rule for code, rule in _DATA.items()
                      if rule.stage not in _DATA_STAGES or name in _DATA_STAGES[rule.stage]})
        if name in ("forecast_series", "visualize_forecast"):
            rules["UNKNOWN_MODEL"] = Rule("configuration", "CONFIGURATION", "forecast_preparation")
        if name == "predict_model":
            rules["PREDICTION_SCHEMA_MISMATCH"] = Rule("input", "DATA_VALIDATION", ("prediction", "model_registry"))
    if contract in {item.key for item in READS}:
        rules.update(_LOCAL)
    rules.update(_SPECIFIC.get(contract, {}))
    return rules


def _facts(code, field, args, evidence):
    value = args.get(field)
    if field and (type(value) is not str or not value):
        return None
    if code in ("MODULE_SYNTAX_ERROR", "PYTHON_SYNTAX_ERROR"):
        line = evidence.get("line")
        return {"line": line} if type(line) is int and 0 < line <= 2_000_000 else None
    if code == "TARGET_NOT_FOUND":
        columns, count = evidence.get("available_columns"), evidence.get("column_count")
        if (value == evidence.get("requested_target") and type(count) is int and 0 < count <= 100
                and type(columns) is list and len(columns) == count
                and all(type(c) is str for c in columns) and value not in columns):
            return {"column_count": count, "requested_present": False}
        return None
    if code in ("MODULE_NOT_FOUND", "DOCUMENT_NOT_FOUND", "QUERY_NOT_FOUND", "UNKNOWN_TICKET_CATEGORY"):
        if value != evidence.get("requested"):
            return None
        if code == "QUERY_NOT_FOUND":
            hits = evidence.get("matches")
            return {"matches": 0} if type(hits) is int and hits == 0 else None
        if code == "UNKNOWN_TICKET_CATEGORY":
            options = evidence.get("categories")
            if (type(options) is not list or not 1 <= len(options) <= 100
                    or not all(type(v) is str and _CATEGORY.fullmatch(v) for v in options)
                    or options != sorted(set(options)) or value in options):
                return None
            return {"category_count": len(options), "requested_present": False}
        return {"requested_file_matched": True}
    return {}


def classify(step, outcome, rules):
    """Never infer a cause from prose, a retry suggestion or an unknown code."""
    unknown = {"category": "unknown", "code": "unrecognized_failure"}
    invalid = {"category": "unknown", "code": "inconsistent_evidence"}
    if (type(outcome) is not dict or outcome.get("tool") != step["capability"]
            or outcome.get("status") != "tool_failed" or "result" in outcome
            or type(outcome.get("schema_version")) is not int or outcome["schema_version"] != 1
            or type(outcome.get("failure_code")) is not str or type(outcome.get("evidence")) is not dict
            or type(outcome.get("failure_id")) is not str):
        return invalid
    try:
        if str(UUID(outcome["failure_id"])) != outcome["failure_id"]:
            return invalid
    except ValueError:
        return invalid
    code = outcome["failure_code"]
    evidence = outcome["evidence"]
    if code == "TEMPORARY_EXECUTION":
        if not _transient(step, outcome):
            return invalid
        condition = evidence.get("io_condition", "unspecified")
        if condition not in ("read_timeout", "sharing_violation", "resource_busy", "unspecified"):
            return invalid
        return {"category": "transient", "code": code, "stage": "execution",
                "facts": {"io_condition": condition}}
    rule = rules[key(step)].get(code)
    if rule is None:
        return unknown
    stages = rule.stage if isinstance(rule.stage, tuple) else (rule.stage,)
    if (outcome.get("category") != rule.envelope_category or outcome.get("stage") not in stages
            or outcome.get("retryable") is not False):
        return invalid
    facts = _facts(code, rule.field, step["arguments"], evidence)
    if facts is None:
        return invalid
    item = {"category": rule.category, "code": code, "stage": outcome["stage"], "facts": facts}
    if rule.field:
        item["field"] = rule.field
    return item
