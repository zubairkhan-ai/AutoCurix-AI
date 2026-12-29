"""Exercise every shipped verifier with real outputs, then corrupt the evidence."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from phoenix.config import Config
from phoenix.coordination_demo import build_coordinator
from phoenix.verification import key
from phoenix.verification_adapters import outcome_checks

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DATA = {"file_name": "survey.csv"}
TRAIN = {**DATA, "target": "purchased"}
FORECAST = {"file_name": "series.csv", "time_column": "date", "target": "sales", "horizon": 3}
MODEL = {"file_name": "estates.csv", "target": "price", "model_id": "price_v1", "task": "regression"}
CASES = {
    "list_datasets": {},
    "list_models": {},
    "profile_dataset": DATA,
    "inspect_dataset": DATA,
    "analyze_dataset": TRAIN,
    "clean_dataset": {**DATA, "output_name": "dedup.csv"},
    "clean_advanced": {**DATA, "output_name": "normalized.csv", "normalize_text": True},
    "train_classifier": {**TRAIN, "seed": 71, "model": "decision_tree"},
    "preprocess_dataset": TRAIN,
    "train_regressor": {"file_name": "estates.csv", "target": "price", "model": "ridge"},
    "automl_search": {"file_name": "estates.csv", "target": "price", "task": "regression",
                      "method": "random", "budget": 2},
    "explore_clusters": DATA,
    "forecast_series": FORECAST,
    "visualize_dataset": {**DATA, "column": "age", "output_name": "age_plot.png"},
    "visualize_forecast": {**FORECAST, "output_name": "future.png"},
    "explain_model": {"file_name": "estates.csv", "task": "regression", "target": "price", "output_name": "explanation.png"},
    "generate_report": {**TRAIN, "output_name": "survey.json"},
    "save_model": MODEL,
    "predict_model": {"model_id": "price_v1", "record": {"area": 120}},
    "inspect_model": {"model_id": "price_v1"},
    "check_python_syntax": {"source": "while ready:\n    break"},
}


@pytest.fixture
def local(tmp_path):
    config = Config(tmp_path)
    config.initialize()
    for filename, example in [("survey.csv", "customers.csv"), ("estates.csv", "houses.csv"),
                              ("series.csv", "sales_series.csv")]:
        (tmp_path / "datasets" / filename).write_bytes((EXAMPLES / example).read_bytes())
    return config, build_coordinator(config)


def invoke(service, name, args):
    registry = service.executor.validator.registry
    contract = next(c for c in registry.discover() if c["name"] == name)
    step = {"domain": contract["domain"], "capability": name, "contract_version": contract["version"],
            "arguments": args}
    outcome = registry.invoke(name, args, approved=(name,))
    assert outcome["status"] == "ok", outcome
    return step, outcome["result"]


def test_adapter_keys_are_exact(local):
    config, service = local
    contracts = service.executor.validator.registry.discover()
    assert {(c["domain"], c["name"], c["version"]) for c in contracts} == set(outcome_checks(config))
    assert {c["name"] for c in contracts} == set(CASES)


@pytest.mark.parametrize("name", CASES)
def test_real_output_and_missing_fields(local, name):
    config, service = local
    if name in ("list_models", "inspect_model", "predict_model"):
        invoke(service, "save_model", MODEL)
    step, result = invoke(service, name, CASES[name])
    original = deepcopy(result)
    verdict, artifact = service.verifier.verify(step, result)
    assert verdict["status"] == "passed", (name, verdict)
    assert result == original
    assert service.verifier.verify(step, {})[0]["status"] == "failed"
    if artifact:
        assert artifact.unchanged()
        artifact.path.write_bytes(b"modified")
        assert not artifact.unchanged()
        assert service.verifier.verify(step, original)[0]["status"] == "failed"


@pytest.mark.parametrize("name,options", [
    ("generate_report", {**DATA, "output_name": "summary.html"}),
    ("clean_advanced", {**DATA, "dry_run": True}),
    ("automl_search", {**TRAIN, "method": "random", "budget": 2}),
    ("train_classifier", {**TRAIN, "balance": "over"}),
])
def test_optional_modes(local, name, options):
    config, service = local
    step, result = invoke(service, name, options)
    verdict, artifact = service.verifier.verify(step, result)
    assert verdict["status"] == "passed", verdict
    if options.get("dry_run"):
        assert artifact is None and not (config.workspace / "datasets" / "None").exists()


@pytest.mark.parametrize("name,field,wrong", [
    ("list_datasets", "datasets", []),
    ("train_regressor", "rmse", -1),
    ("train_regressor", "mse", float("inf")),
    ("train_classifier", "accuracy", float("nan")),
    ("preprocess_dataset", "feature_count", False),
    ("analyze_dataset", "profiles", {}),
    ("explore_clusters", "labels", []),
    ("forecast_series", "forecast", []),
    ("check_python_syntax", "valid", 1),
    ("generate_report", "artifact", "artifacts/other.json"),
    ("generate_report", "sha256", "0"*64),
])
def test_false_success_rejected(local, name, field, wrong):
    _, service = local
    step, result = invoke(service, name, CASES[name])
    result[field] = wrong
    verdict, _ = service.verifier.verify(step, result)
    assert verdict["status"] == "failed"
    json.dumps(verdict, allow_nan=False)


def test_unregistered_version_or_domain_blocked(local):
    config, service = local
    step, _ = invoke(service, "list_datasets", {})
    assert key(step) in outcome_checks(config)
    assert not service.verifier.supports({**step, "domain": "new_domain"})
    assert not service.verifier.supports({**step, "contract_version": 2})


def test_explicit_failure_report_vs_unintended_reporting_failure(local):
    _, service = local
    step, payload = invoke(service, "generate_report", {"output_name": "failure.json", "evidence": [
        {"status": "tool_failed", "tool": "profile_dataset", "failure_code": "DATASET_NOT_FOUND"}]})
    assert service.verifier.verify(step, payload)[0]["status"] == "passed"
    step, payload = invoke(service, "generate_report", {"output_name": "implicit.json", "file_name": "absent.csv"})
    assert service.verifier.verify(step, payload)[0]["code"] == "incomplete_report"
