"""Qwen produces the previews. History and controlled file faults stay in tmp_path."""
from dataclasses import replace
import errno
import os
from pathlib import Path

import pytest

from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination_demo import build_coordinator
from phoenix.execution import ExecutionApproval
from phoenix.validation_demo import validate_request


@pytest.fixture
def workspace(tmp_path):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Run checks/verify_phase5c.py --live"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    sample = (Path(__file__).resolve().parents[1] / "examples" / "customers.csv").read_bytes()
    (tmp_path / "datasets" / "customers.csv").write_bytes(sample)
    return config


def preview(config, target):
    request = f"Train a classification model on customers.csv with target {target}."
    report = validate_request(request, config=config)
    assert report["status"] == "valid" and report["execution_authorized"] is False, report
    plan = report["plan"]
    step, = plan["steps"]
    assert plan["objective"] == request and step["permission"] == "read"
    assert step["capability"] == "train_classifier"
    assert step["arguments"] == {"file_name": "customers.csv", "target": target}
    return plan, ExecutionApproval(report["plan_sha256"])


def test_live_retry_memory(workspace, monkeypatch):
    plan, approval = preview(workspace, "purchased")
    sid = plan["steps"][0]["id"]
    scoped = replace(approval, recovery=RecoveryPolicy((sid,), 2))
    original = Path.read_bytes
    delays = []

    def read(path):
        if path == workspace.workspace / "datasets" / "customers.csv" and sum(delays) < 0.35:
            raise OSError(errno.EBUSY, "Controlled busy file")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", read)
    for n in range(4):
        delays.clear()
        service = build_coordinator(workspace, use_memory=True)
        service.sleeper = delays.append  # deterministic virtual waits
        result = service.execute(plan, objective=plan["objective"], approval=scoped)
        assert result["verified"] and result["steps"][0]["verification"]["status"] == "passed"
        assert result["memory"]["timing"]["prior_runs"] == n
        assert delays == ([0.2, 0.4] if n < 3 else [0.4])
        assert result["budget"]["retries_used"] == len(delays)
    delays.clear()
    stop = build_coordinator(workspace, use_memory=True).execute(
        plan, objective=plan["objective"], approval=approval)
    assert not stop["verified"] and stop["budget"]["retries_used"] == 0


def test_live_reviewed_correction(workspace):
    wrong, first = preview(workspace, "converted")
    right, second = preview(workspace, "purchased")

    def execute(plan, approval, resolves=None):
        return build_coordinator(workspace, use_memory=True).execute(
            plan, objective=plan["objective"], approval=approval, resolves=resolves)

    initial = execute(wrong, first)
    assert initial["route"] == "request_target_correction"
    assert initial["memory"]["input"]["verified_corrections"] == 0
    corrected = execute(right, second, initial["run_id"])
    assert corrected["verified"] and corrected["memory"]["resolution"] == "linked"
    repeat = execute(wrong, first)
    assert repeat["memory"]["input"]["suggestion"] == {"action": "review_field", "field": "target"}
    assert not repeat["verified"] and repeat["route"] == "request_target_correction"
    assert repeat["budget"]["retries_used"] == 0
