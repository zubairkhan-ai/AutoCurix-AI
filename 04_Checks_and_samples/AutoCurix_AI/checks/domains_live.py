"""Use Qwen for natural-language planning. Only dispatch exact, checked local test actions."""
from dataclasses import replace
import json
import os

import pytest

from phoenix.config import Config
from phoenix.domains import build_coordinator, preview_request, repair_session
from phoenix.execution import ExecutionApproval
from phoenix.llm import OllamaClient


def _diagnostic(report):
    # Compact enough for pytest --tb=short. Do not print source text or arguments.
    return json.dumps({"reason": report.get("reason"), "detail": report.get("detail"),
                       "status": report.get("status")}, separators=(",", ":"))


@pytest.fixture
def runtime(tmp_path):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Run python checks/verify_domains.py --live"
    config = replace(Config.from_env(), workspace=tmp_path)
    assert config.model == "qwen2.5:3b"
    for folder in ("documents", "business", "sources"):
        (tmp_path / folder).mkdir()
    (tmp_path / "sources/router.py").write_text("def split(): pass\n", encoding="utf-8")
    (tmp_path / "documents/playbook.md").write_text("Escalation\nShipping concerns", encoding="utf-8")
    (tmp_path / "business/routing.json").write_text(
        json.dumps({"shipping": {"queue": "Dispatch", "response_hours": 3}}), encoding="utf-8")
    return build_coordinator(config, use_memory=True), OllamaClient(config)


@pytest.mark.parametrize("request_text,capability,arguments,proof", [
    ("Inspect module router.py", "inspect_module", {"module": "router.py"}, "static_python_outline"),
    ("Search document playbook.md for shipping", "search_document",
     {"document": "playbook.md", "query": "shipping"}, "local_line_citations"),
    ("Route ticket OP-530 with category shipping", "route_ticket",
     {"ticket": "OP-530", "category": "shipping"}, "ticket_policy_match"),
    ("Check Python syntax of total = 8.", "check_python_syntax", {"source": "total = 8"}, "syntax_tree"),
    ("List available dataset files.", "list_datasets", {}, "workspace_listing"),
], ids=["software", "research", "business", "previous_syntax", "previous_data_science"])
def test_live_domain(runtime, request_text, capability, arguments, proof):
    service, model = runtime
    report = preview_request(service, request_text, model)
    assert report["status"] == "valid" and not report["execution_authorized"], _diagnostic(report)
    step, = report["plan"]["steps"]
    assert (step["capability"], step["arguments"], step["permission"]) == (capability, arguments, "read")
    result = service.execute(report["plan"], objective=request_text,
                             approval=ExecutionApproval(report["plan_sha256"]))
    assert result["verified"], result
    assert result["steps"][0]["verification"]["code"] == proof


def test_live_cross_domain_correction(runtime):
    service, model = runtime
    text = "Search document playbook.md for shipping and then route ticket OP-53 with category parcel"
    report = preview_request(service, text, model)
    assert report["status"] == "review_required" and not report["execution_authorized"], _diagnostic(report)
    first, second = report["plan"]["steps"]
    assert [(s["capability"], s["arguments"], s["permission"]) for s in (first, second)] == [
        ("search_document", {"document": "playbook.md", "query": "shipping"}, "read"),
        ("route_ticket", {"ticket": "OP-53", "category": "parcel"}, "read")]
    assert second["depends_on"] == [first["id"]]
    session = repair_session(service)
    failed = session.start(report["plan"], objective=text,
                           approval=ExecutionApproval(report["plan_sha256"], dependencies_reviewed=True))
    assert not failed["verified"] and failed["route"] == "request_ticket_category", failed
    review = session.propose("shipping")
    assert review["status"] == "review_required" and not review["execution_authorized"]
    assert review["reused"] == [{"step_id": first["id"], "sha256": failed["steps"][0]["verification"]["sha256"]}]
    done = session.resume(reviewed_sha256=review["repair_sha256"])
    assert done["verified"] and done["repair"]["total_calls"] == 3 and done["memory"]["resolution"] == "linked"
    result = done["steps"][0]["outcome"]["result"]
    assert result["queue"] == "Dispatch" and result["dispatched"] is False
