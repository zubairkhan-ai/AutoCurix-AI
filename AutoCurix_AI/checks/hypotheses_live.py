"""Live local Qwen plans. Compare the same read under healthy and faulty inputs."""
from dataclasses import replace
import json
import os
from pathlib import Path

import pytest

from checks.evidence_live import CASES
from phoenix.config import Config
from phoenix.domains import build_coordinator, preview_request, repair_session
from phoenix.evidence import EvidenceRecorder
from phoenix.execution import ExecutionApproval
from phoenix.hypotheses import HypothesisEngine
from phoenix.llm import OllamaClient


def runtime(root, faulty):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Use python checks/verify_phase6c.py --live"
    config = replace(Config.from_env(), workspace=root)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    for folder in ("sources", "documents", "business"):
        (root / folder).mkdir()
    raw = (Path(__file__).resolve().parents[1] / "examples/customers.csv").read_text(encoding="utf-8")
    if not faulty:
        raw = raw.replace("purchased", "converted", 1)
    (root / "datasets/leads.csv").write_text(raw, encoding="utf-8")
    (root / "sources/router.py").write_text("def f(:\n" if faulty else "def f(): pass\n", encoding="utf-8")
    (root / "documents/playbook.md").write_text("Billing" if faulty else "Shipping", encoding="utf-8")
    key = "billing" if faulty else "shipping"
    (root / "business/routing.json").write_text(
        json.dumps({key: {"queue": "Team", "response_hours": 5}}), encoding="utf-8")
    return build_coordinator(config), OllamaClient(config)


@pytest.mark.parametrize("text,capability,arguments,code", CASES,
                         ids=["data_science", "software", "research", "business"])
def test_live_same_plan_different_observations(tmp_path, text, capability, arguments, code):
    healthy, client = runtime(tmp_path / "healthy", False)
    faulty, _ = runtime(tmp_path / "faulty", True)
    preview = preview_request(healthy, text, client)
    assert preview["status"] == "valid" and not preview["execution_authorized"], preview.get("reason")
    step, = preview["plan"]["steps"]
    assert (step["capability"], step["arguments"], step["permission"]) == (capability, arguments, "read")
    for service, expect_failure in ((healthy, False), (faulty, True)):
        registry = service.executor.validator.registry
        recorder = EvidenceRecorder(registry)
        recorder.record("preview", preview)
        result = service.execute(preview["plan"], objective=text, approval=ExecutionApproval(preview["plan_sha256"]))
        recorder.record("execution", result, preview["plan"])
        report = HypothesisEngine(registry).generate(recorder.snapshot())
        assert report["execution_authorized"] is False and report["diagnosis_confirmed"] is False
        if expect_failure:
            assert result["status"] == "failed", report
            case, = report["incidents"]
            assert case["code"] == code and case["domain"] == step["domain"], report
            assert case["evidence_refs"] == ["#/records/1/events/0"]
            assert len(case["candidates"]) >= 2 and all(c["check"] for c in case["candidates"])
        else:
            assert result["verified"] and not report["incidents"], report


def test_live_correction_scope(tmp_path):
    service, client = runtime(tmp_path, False)
    text = "Search document playbook.md for shipping and then route ticket OP-53 with category parcel"
    preview = preview_request(service, text, client)
    assert preview["status"] == "review_required" and not preview["execution_authorized"], preview.get("reason")
    first, second = preview["plan"]["steps"]
    assert [(s["capability"], s["permission"], s["arguments"]) for s in (first, second)] == [
        ("search_document", "read", {"document": "playbook.md", "query": "shipping"}),
        ("route_ticket", "read", {"ticket": "OP-53", "category": "parcel"})]
    assert second["depends_on"] == [first["id"]]
    registry = service.executor.validator.registry
    recorder = EvidenceRecorder(registry)
    engine = HypothesisEngine(registry)
    session = repair_session(service)
    approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
    result = session.start(preview["plan"], objective=text, approval=approval)
    recorder.record("execution", result, preview["plan"])
    case, = engine.generate(recorder.snapshot())["incidents"]
    assert case["code"] == "UNKNOWN_TICKET_CATEGORY" and case["follow_up"] == "none"
    revision = session.propose("shipping")
    assert revision["status"] == "review_required" and not revision["execution_authorized"]
    step, = revision["remaining_plan"]["steps"]
    assert (step["capability"], step["arguments"]) == ("route_ticket", {"ticket": "OP-53", "category": "shipping"})
    recorder.record("repair_preview", revision)
    done = session.resume(reviewed_sha256=revision["repair_sha256"])
    assert done["verified"] and done["steps"][0]["outcome"]["result"]["dispatched"] is False
    recorder.record("continuation", done, revision["remaining_plan"])
    report = engine.generate(recorder.snapshot())
    incident, = report["incidents"]
    assert incident["follow_up"] == "verified_correction" and incident["follow_up_ref"] == "#/records/2/steps/0"
    assert not report["diagnosis_confirmed"] and not report["execution_authorized"]
