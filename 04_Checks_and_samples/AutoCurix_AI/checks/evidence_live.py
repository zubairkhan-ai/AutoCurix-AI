"""Qwen plans the work. Local fixtures produce real, deterministic failures."""
from dataclasses import replace
import json
import os

import pytest

from phoenix.config import Config
from phoenix.domains import build_coordinator, preview_request
from phoenix.evidence import EvidenceRecorder
from phoenix.execution import ExecutionApproval
from phoenix.llm import OllamaClient


CASES = [
    ("Train a classifier on leads.csv with target converted.", "train_classifier",
     {"file_name": "leads.csv", "target": "converted"}, "TARGET_NOT_FOUND"),
    ("Inspect module router.py", "inspect_module", {"module": "router.py"}, "MODULE_SYNTAX_ERROR"),
    ("Search document playbook.md for shipping", "search_document",
     {"document": "playbook.md", "query": "shipping"}, "QUERY_NOT_FOUND"),
    ("Route ticket OP-530 with category shipping", "route_ticket",
     {"ticket": "OP-530", "category": "shipping"}, "UNKNOWN_TICKET_CATEGORY"),
]


@pytest.mark.parametrize("text,capability,arguments,code", CASES,
                         ids=["data_science", "software", "research", "business"])
def test_live_failure_evidence(tmp_path, text, capability, arguments, code):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Run python checks/verify_phase6b.py --live"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    config.initialize()
    for folder in ("documents", "business", "sources"):
        (tmp_path / folder).mkdir()
    (tmp_path / "datasets/leads.csv").write_text("id,label\n1,yes\n2,no\n", encoding="utf-8")
    (tmp_path / "sources/router.py").write_text("def missing_bracket(:\n", encoding="utf-8")
    (tmp_path / "documents/playbook.md").write_text("Billing instructions", encoding="utf-8")
    (tmp_path / "business/routing.json").write_text(
        json.dumps({"account": {"queue": "Support", "response_hours": 3}}), encoding="utf-8")
    service = build_coordinator(config)
    recorder = EvidenceRecorder(service.executor.validator.registry)
    preview = preview_request(service, text, OllamaClient(config))
    recorder.record("preview", preview)
    assert preview["status"] == "valid" and preview["execution_authorized"] is False, recorder.snapshot()
    step, = preview["plan"]["steps"]
    assert (step["capability"], step["arguments"], step["permission"]) == (capability, arguments, "read")
    result = service.execute(preview["plan"], objective=text, approval=ExecutionApproval(preview["plan_sha256"]))
    recorder.record("execution", result, preview["plan"])
    snapshot = recorder.snapshot()
    assert result["status"] == "failed" and result["verified"] is False, snapshot
    event, = snapshot["records"][-1]["events"]
    assert (event["origin"], event["code"], event["attempt"]) == ("tool", code, 1), snapshot
    assert event["category"] in {"input", "syntax"}
    assert snapshot["execution_authorized"] is False
    assert not any(v in json.dumps(snapshot) for v in arguments.values())
