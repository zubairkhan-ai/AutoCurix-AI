"""Live Qwen planning and coordinated execution. All effects stay in pytest tmp_path."""
from dataclasses import replace
import os
from pathlib import Path

import pytest

from phoenix.config import Config
from phoenix.coordination_demo import build_coordinator
from phoenix.execution import ExecutionApproval
from phoenix.validation_demo import validate_request


@pytest.mark.parametrize("case", ["shared", "cross_domain", "missing_target", "missing_input"])
def test_live_coordination(case, tmp_path):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Run checks/verify_phase5a.py --live"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    data = tmp_path / "datasets"
    sample = (Path(__file__).resolve().parents[1] / "examples" / "customers.csv").read_text(encoding="utf-8")
    if case in ("shared", "missing_target"):
        request = ("Clean dataset orders.csv and save as cleaned_orders.csv and train a classifier "
                   "on cleaned_orders.csv with target purchased.")
        if case == "missing_target":
            sample = sample.replace("purchased", "actual_label", 1)
        (data / "orders.csv").write_text(sample, encoding="utf-8")
        expected = [("clean_dataset", {"file_name": "orders.csv", "output_name": "cleaned_orders.csv"}),
                    ("train_classifier", {"file_name": "cleaned_orders.csv", "target": "purchased"})]
        approved = ("task_1:clean_dataset",)
    else:
        request = "Train a classifier on leads.csv with target converted and then check Python syntax of y = 2."
        if case != "missing_input":
            (data / "leads.csv").write_text(sample.replace("purchased", "converted", 1), encoding="utf-8")
        expected = [("train_classifier", {"file_name": "leads.csv", "target": "converted"}),
                    ("check_python_syntax", {"source": "y = 2"})]
        approved = ()

    report = validate_request(request, config=config)
    assert report["status"] == "review_required" and report["execution_authorized"] is False, (
        f"preview={report['status']} reason={report.get('reason')} detail={report.get('detail')}"
    )
    plan = report["plan"]
    assert [(s["capability"], s["arguments"]) for s in plan["steps"]] == expected
    assert plan["steps"][1]["depends_on"] == [plan["steps"][0]["id"]]
    digest = report["plan_sha256"]
    service = build_coordinator(config)
    denied = service.execute(plan, objective=request, approval=ExecutionApproval(digest))
    assert denied["reason"] == "dependency_review_required" and denied["budget"]["calls_used"] == 0
    assert not (data / "cleaned_orders.csv").exists()
    assert not list((tmp_path / "logs").iterdir())
    result = service.execute(plan, objective=request, approval=ExecutionApproval(digest, approved, True))
    assert result["budget"]["retries_used"] == 0
    if case in ("missing_target", "missing_input"):
        assert result["status"] == "failed" and result["verified"] is False, result
        assert result["diagnosis"]["retry_authorized"] is False
        if case == "missing_target":
            assert result["route"] == "request_target_correction"
            assert result["steps"][0]["verification"]["status"] == "passed"
            assert (data / "cleaned_orders.csv").is_file()
        else:
            assert result["route"] == "request_dataset"
            assert result["steps"][1]["status"] == "skipped" and result["budget"]["calls_used"] == 1
    else:
        assert result["status"] == "succeeded" and result["verified"] is True, result
        assert result["route"] == "complete" and result["diagnosis"] is None
        assert result["budget"]["calls_used"] == 2
        assert all(r["verification"]["status"] == "passed" for r in result["steps"])
