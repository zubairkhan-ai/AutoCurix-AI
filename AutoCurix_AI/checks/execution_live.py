"""Opt-in live Qwen planning followed by local execution in isolated test workspaces."""
import os
from dataclasses import replace
from pathlib import Path

import pytest

from phoenix.config import Config
from phoenix.execution import ExecutionApproval
from phoenix.execution_demo import build_executor
from phoenix.validation_demo import validate_request


CASES = {
    "read": "List available dataset files.",
    "ordered": "Train a classifier on leads.csv with target converted and then check Python syntax of y = 2.",
    "shared": ("Clean dataset orders.csv and save as cleaned_orders.csv and train a classifier "
               "on cleaned_orders.csv with target purchased."),
    "unsupported": "Book a flight to Tokyo.",
}


@pytest.mark.parametrize("case", CASES)
def test_live_execution(case, tmp_path):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Enable PHOENIX_LIVE_TEST=1 first"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    data = tmp_path / "datasets"
    sample = Path(__file__).resolve().parents[1] / "examples" / "customers.csv"
    text = sample.read_text(encoding="utf-8")
    (data / "orders.csv").write_text(text, encoding="utf-8")
    (data / "leads.csv").write_text(text.replace("purchased", "converted", 1), encoding="utf-8")

    request = CASES[case]
    report = validate_request(request, config=config)
    assert report["execution_authorized"] is False and not (data / "cleaned_orders.csv").exists()
    if case == "unsupported":
        assert report["status"] == "blocked" and report["plan"] is None, report
        assert report["detail"].get("upstream_status") == "unsupported", report
        assert not list((tmp_path / "logs").iterdir())
        return

    assert report["status"] == ("valid" if case == "read" else "review_required"), (
        f"preview={report['status']} reason={report.get('reason')} detail={report.get('detail')}"
    )
    plan = report["plan"]
    expected = {
        "read": [("list_datasets", {})],
        "ordered": [("train_classifier", {"file_name": "leads.csv", "target": "converted"}),
                    ("check_python_syntax", {"source": "y = 2"})],
        "shared": [("clean_dataset", {"file_name": "orders.csv", "output_name": "cleaned_orders.csv"}),
                   ("train_classifier", {"file_name": "cleaned_orders.csv", "target": "purchased"})],
    }[case]
    assert [(s["capability"], s["arguments"]) for s in plan["steps"]] == expected
    engine = build_executor(config)
    digest = report["plan_sha256"]
    if len(expected) > 1:
        assert plan["steps"][1]["depends_on"] == [plan["steps"][0]["id"]]
        denied = engine.execute(plan, objective=request, approval=ExecutionApproval(digest))
        assert denied["reason"] == "dependency_review_required" and not list((tmp_path / "logs").iterdir())
    approved = ()
    if case == "shared":
        denied = engine.execute(plan, objective=request, approval=ExecutionApproval(digest, (), True))
        assert denied["reason"] == "approval_required" and not (data / "cleaned_orders.csv").exists()
        approved = ("task_1:clean_dataset",)
    result = engine.execute(plan, objective=request,
                            approval=ExecutionApproval(digest, approved, len(expected) > 1))
    assert result["status"] == "succeeded", result
    assert [s["capability"] for s in result["steps"]] == [name for name, _ in expected]
    payloads = [s["outcome"]["result"] for s in result["steps"]]
    if case == "read":
        assert {d["file"] for d in payloads[0]["datasets"]} == {"orders.csv", "leads.csv"}
    elif case == "ordered":
        assert 0 <= payloads[0]["accuracy"] <= 1 and payloads[1]["valid"] is True
    else:
        assert (data / "cleaned_orders.csv").is_file() and 0 <= payloads[1]["accuracy"] <= 1
        assert payloads[0]["rows"] == payloads[1]["train_rows"] + payloads[1]["test_rows"]
    assert (tmp_path / "logs" / f"execution_{result['run_id']}.jsonl").is_file()
