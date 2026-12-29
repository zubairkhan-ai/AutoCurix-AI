"""Fresh Qwen preview and a real missing column. No production data or simulated model."""
from dataclasses import replace
import json
import os
from pathlib import Path

import pytest

from phoenix.config import Config
from phoenix.coordination import RunBudget
from phoenix.execution import ExecutionApproval
from phoenix.repair_demo import build_session
from phoenix.validation_demo import validate_request


@pytest.mark.parametrize("modified", [False, True], ids=["reuse", "changed_artifact"])
def test_live_corrected_read(tmp_path, modified):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Run checks/verify_phase6a.py --live"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    folder = tmp_path / "datasets"
    sample = (Path(__file__).resolve().parents[1] / "examples" / "customers.csv").read_bytes()
    (folder / "orders.csv").write_bytes(sample.replace(b"purchased", b"converted", 1))
    objective = ("Clean dataset orders.csv and save as cleaned_orders.csv and train a classifier "
                 "on cleaned_orders.csv with target purchased.")
    report = validate_request(objective, config=config)
    assert report["status"] == "review_required" and report["execution_authorized"] is False, report
    plan = report["plan"]
    clean, train = plan["steps"]
    assert clean["capability"] == "clean_dataset" and clean["permission"] == "write"
    assert clean["arguments"] == {"file_name": "orders.csv", "output_name": "cleaned_orders.csv"}
    assert train["capability"] == "train_classifier" and train["depends_on"] == [clean["id"]]
    assert train["arguments"] == {"file_name": "cleaned_orders.csv", "target": "purchased"}
    session = build_session(config, budget=RunBudget(3), use_memory=True)
    initial = session.start(plan, objective=objective,
                            approval=ExecutionApproval(report["plan_sha256"], (clean["id"],), True))
    assert initial["route"] == "request_target_correction" and not initial["verified"]
    review = session.propose("converted")
    assert review["status"] == "review_required" and not review["execution_authorized"], review
    last, = review["remaining_plan"]["steps"]
    assert last["capability"] == "train_classifier" and last["permission"] == "read"
    assert last["arguments"] == {"file_name": "cleaned_orders.csv", "target": "converted"}
    path = folder / "cleaned_orders.csv"
    original = path.read_bytes()
    if modified:
        path.write_bytes(original + b"\n")
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    if modified:
        assert result["reason"] == "artifact_changed" and not result["execution_authorized"]
    else:
        assert result["verified"] and result["repair"]["total_calls"] == 3
        assert result["memory"]["resolution"] == "linked"
        assert result["steps"][0]["verification"]["code"] == "classification_holdout"
        assert path.read_bytes() == original
    logs = [json.loads(line) for p in (tmp_path / "logs").glob("execution_*.jsonl")
            for line in p.read_bytes().splitlines()]
    calls = [entry["capability"] for entry in logs if entry["event"] == "step_started"]
    assert calls.count("clean_dataset") == 1
    assert calls.count("train_classifier") == (1 if modified else 2)
