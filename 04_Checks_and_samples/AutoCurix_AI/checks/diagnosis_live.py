"""Qwen selects the real plan. Local evidence alone determines the diagnosis."""
import json
import os

import pytest

from checks.evidence_live import CASES
from phoenix.config import Config
from phoenix.diagnostic_session import DiagnosticSession
from phoenix.domains import preview_request
from phoenix.execution import ExecutionApproval
from phoenix.hypotheses import HypothesisEngine
from phoenix.llm import OllamaClient
from phoenix.root_cause import RootCauseEngine


def fixtures(root, strong):
    config = Config(root)
    config.initialize()
    for folder in ("sources", "documents", "business"):
        (root / folder).mkdir()
    label = "Converted" if strong else "renewed"
    (root / "datasets/leads.csv").write_text(
        f"score,city,{label}\n1,Paris,0\n2,Lima,1\n", encoding="utf-8")
    (root / "sources/router.py").write_text("a = [1, 2" if strong else "if True\n    pass\n",
                                             encoding="utf-8")
    (root / "documents/playbook.md").write_text("Payment   terms" if strong else "Invoices",
                                                  encoding="utf-8")
    key = "late_delivery" if strong else "returns"
    (root / "business/routing.json").write_text(
        json.dumps({key: {"queue": "Team", "response_hours": 3}}), encoding="utf-8")
    return DiagnosticSession(config)


# Use the same objectives against two different workspaces. Neither the
# failure code nor the prompt alone can pass the positive/negative pair.
PAIRS = [
    (*CASES[0], "target_label_difference"),
    (*CASES[1], "incomplete_expression"),
    ("Search document playbook.md for payment terms", "search_document",
     {"document": "playbook.md", "query": "payment terms"}, "QUERY_NOT_FOUND", "phrase_difference"),
    ("Route ticket OP-530 with category late-delivery", "route_ticket",
     {"ticket": "OP-530", "category": "late-delivery"}, "UNKNOWN_TICKET_CATEGORY", "category_label_difference"),
]


@pytest.mark.parametrize("text,capability,args,code,key", PAIRS,
                         ids=["data_science", "software", "research", "business"])
def test_live_diagnosis(tmp_path, text, capability, args, code, key):
    config = Config.from_env()
    assert config.model == "qwen2.5:3b" and os.getenv("PHOENIX_LIVE_TEST") == "1"
    positive = fixtures(tmp_path / "positive", True)
    negative = fixtures(tmp_path / "negative", False)
    preview = preview_request(positive.service, text, OllamaClient(config))
    assert preview["status"] == "valid" and not preview["execution_authorized"], preview.get("reason")
    step, = preview["plan"]["steps"]
    assert (step["capability"], step["arguments"], step["permission"]) == (capability, args, "read")
    for session, strong in ((positive, True), (negative, False)):
        result = session.service.execute(preview["plan"], objective=text,
                                         approval=ExecutionApproval(preview["plan_sha256"]))
        assert result["status"] == "failed" and result["steps"][0]["attempts"] == 1
        session.record("execution", result, preview["plan"])
        registry = session.service.executor.validator.registry
        prior = HypothesisEngine(registry).generate(session.snapshot())
        assert not prior["diagnosis_confirmed"] and not prior["execution_authorized"]
        assert RootCauseEngine(registry).diagnose(session.snapshot(), prior)["summary"]["confirmed"] == 0
        report = session.diagnose(prior)
        case, = report["incidents"]
        assert report["execution_authorized"] is False and case["code"] == code
        assert case["diagnosis_confirmed"] is strong, case
        if strong:
            assert case["cause"]["key"] == key
        else:
            assert case["cause"] is None and case["status"] == "insufficient_evidence"


def test_live_verified_comparison(tmp_path):
    """A reviewed correction on the same local policy can resolve an uncertain cause."""
    from phoenix.domains import repair_session

    config = Config.from_env()
    assert config.model == "qwen2.5:3b" and os.getenv("PHOENIX_LIVE_TEST") == "1"
    session = fixtures(tmp_path, False)
    (tmp_path / "documents/playbook.md").write_text("Shipping policy", encoding="utf-8")
    text = "Search document playbook.md for shipping and then route ticket OP-53 with category parcel"
    preview = preview_request(session.service, text, OllamaClient(config))
    assert preview["status"] == "review_required" and not preview["execution_authorized"]
    plan = preview["plan"]
    first, second = plan["steps"]
    assert [(s["capability"], s["arguments"], s["permission"]) for s in plan["steps"]] == [
        ("search_document", {"document": "playbook.md", "query": "shipping"}, "read"),
        ("route_ticket", {"ticket": "OP-53", "category": "parcel"}, "read")]
    assert second["depends_on"] == [first["id"]]
    repair = repair_session(session.service)
    result = repair.start(plan, objective=text, approval=ExecutionApproval(
        preview["plan_sha256"], dependencies_reviewed=True))
    session.record("execution", result, plan)
    case, = session.diagnose()["incidents"]
    assert case["code"] == "UNKNOWN_TICKET_CATEGORY" and not case["diagnosis_confirmed"]
    revision = repair.propose("returns")
    assert revision["status"] == "review_required" and len(revision["reused"]) == 1
    assert not revision["execution_authorized"]
    session.record("repair_preview", revision)
    done = repair.resume(reviewed_sha256=revision["repair_sha256"])
    assert done["verified"] and done["steps"][0]["outcome"]["result"]["dispatched"] is False
    session.record("continuation", done, revision["remaining_plan"])
    report = session.diagnose()
    case, = report["incidents"]
    assert case["cause"]["mechanism"] == "reviewed_field_matched_identical_resource_bytes"
    assert case["follow_up"] == "verified_correction" and not report["execution_authorized"]
    assert any(a["key"] == "concurrent_revision" and a["verdict"] == "contradicted"
               for a in case["assessments"])
