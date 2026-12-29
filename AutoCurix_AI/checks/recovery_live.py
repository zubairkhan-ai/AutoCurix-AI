"""Real Qwen previews. Controlled I/O interruptions in an isolated workspace."""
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


@pytest.mark.parametrize("case", ["transient", "persistent", "missing_input", "write_then_read"])
def test_live_recovery(case, tmp_path, monkeypatch):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Run checks/verify_phase5b.py --live"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    sample = (Path(__file__).resolve().parents[1] / "examples" / "customers.csv").read_text(encoding="utf-8")
    folder = tmp_path / "datasets"
    shared = case == "write_then_read"
    if shared:
        request = ("Clean dataset orders.csv and save as cleaned_orders.csv and train a classifier "
                   "on cleaned_orders.csv with target purchased.")
        (folder / "orders.csv").write_text(sample, encoding="utf-8")
        source = folder / "cleaned_orders.csv"
        expected = [("clean_dataset", {"file_name": "orders.csv", "output_name": source.name}),
                    ("train_classifier", {"file_name": source.name, "target": "purchased"})]
        writes = ("task_1:clean_dataset",)
        sid = "task_2:train_classifier"
    else:
        request = "Train a classifier on leads.csv with target converted and then check Python syntax of y = 2."
        source = folder / "leads.csv"
        if case != "missing_input":
            source.write_text(sample.replace("purchased", "converted", 1), encoding="utf-8")
        expected = [("train_classifier", {"file_name": source.name, "target": "converted"}),
                    ("check_python_syntax", {"source": "y = 2"})]
        writes = ()
        sid = "task_1:train_classifier"

    report = validate_request(request, config=config)
    assert report["status"] == "review_required" and not report["execution_authorized"], (
        report.get("reason"), report.get("detail"))
    plan = report["plan"]
    assert [(s["capability"], s["arguments"]) for s in plan["steps"]] == expected
    assert plan["steps"][1]["depends_on"] == [plan["steps"][0]["id"]]
    # Inject only the read fault. Qwen, the planner, tools and verifier all run normally.
    read_bytes = Path.read_bytes
    attempts = []

    def read(file):
        if file == source:
            attempts.append(file)
            if case == "persistent" or len(attempts) == 1:
                raise OSError(errno.EBUSY, "Controlled busy-file simulation")
        return read_bytes(file)

    monkeypatch.setattr(Path, "read_bytes", read)
    approval = ExecutionApproval(report["plan_sha256"], writes, True, RecoveryPolicy((sid,), 1))
    result = build_coordinator(config).execute(plan, objective=request, approval=approval)
    first, second = result["steps"]
    assert result["budget"]["retries_used"] == int(case != "missing_input")
    if case in ("persistent", "missing_input"):
        assert not result["verified"] and result["recovery"]["status"] == "escalated"
        assert result["route"] == ("review_budget" if case == "persistent" else "request_dataset")
        assert second["attempts"] == 0 and second["status"] == "skipped"
        assert len(attempts) == (2 if case == "persistent" else 0)
    else:
        assert result["verified"] and result["recovery"]["recovered_steps"] == [sid]
        assert result["budget"]["calls_used"] == 3 and len(attempts) == 3
        assert [first["attempts"], second["attempts"]] == ([1, 2] if shared else [2, 1])
        assert all(r["verification"]["status"] == "passed" for r in result["steps"])
