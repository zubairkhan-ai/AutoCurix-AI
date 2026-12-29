"""Live Qwen planning and local Phase 6E checks. No production approvals."""
import json
import os
from pathlib import Path

import pytest

from checks.diagnosis_live import PAIRS
from phoenix.config import Config
from phoenix.domains import preview_request, preview_tasks, repair_session
from phoenix.execution import ExecutionApproval
from phoenix.llm import OllamaClient
from phoenix.recovery_strategies import StrategySession


def runtime(root, strong):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1" and Config.from_env().model == "qwen2.5:3b"
    config = Config(root)
    config.initialize()
    for folder in ("sources", "documents", "business"):
        (root / folder).mkdir()
    raw = (Path(__file__).resolve().parents[1] / "examples/customers.csv").read_text(encoding="utf-8")
    if strong:
        raw = raw.replace("purchased", "Converted", 1)
    (root / "datasets/leads.csv").write_text(raw, encoding="utf-8")
    (root / "sources/router.py").write_text("a = [1, 2" if strong else "if True\n    pass\n",
                                             encoding="utf-8")
    (root / "documents/playbook.md").write_text("Payment   terms" if strong else "No such policy",
                                                  encoding="utf-8")
    key = "late_delivery" if strong else "technical"
    (root / "business/routing.json").write_text(
        json.dumps({key: {"queue": "Team", "response_hours": 5}}), encoding="utf-8")
    return StrategySession(config)


def plan(session, pair):
    text, capability, arguments, _, _ = pair
    preview = preview_request(session.service, text, OllamaClient(Config.from_env()))
    assert preview["status"] == "valid" and preview["execution_authorized"] is False, preview.get("reason")
    step, = preview["plan"]["steps"]
    assert (step["capability"], step["arguments"], step["permission"]) == (capability, arguments, "read")
    return preview


def start(session, preview):
    repair = repair_session(session.service)
    result = repair.start(preview["plan"], objective=preview["plan"]["objective"],
                          approval=ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True))
    assert result["status"] == "failed"
    session.record("execution", result, preview["plan"])
    advice = session.strategies(include_values=True)
    case, = advice["incidents"]
    assert advice["execution_authorized"] is False
    assert "proposed_value" not in json.dumps(session.strategies())
    return repair, case


@pytest.mark.parametrize("pair,expected", list(zip(PAIRS, ["Converted", "]", "Payment   terms", "late_delivery"])),
                         ids=["data_science", "software", "research", "business"])
def test_live_dynamic_options(tmp_path, pair, expected):
    positive = runtime(tmp_path / "matched", True)
    negative = runtime(tmp_path / "ambiguous", False)
    preview = plan(positive, pair)
    repair, case = start(positive, preview)
    _, other = start(negative, preview)
    assert case["code"] == other["code"] == pair[3]
    assert other["status"] == "withheld" and other["options"] == []
    option, = case["options"]
    assert option["review_required"] is True and option["execution_authorized"] is False
    if pair[1] == "inspect_module":
        assert option["mode"] == "manual_source_review" and option["suggested_suffix"] == expected
        assert "proposed_value" not in option and repair.propose(expected)["status"] == "blocked"
        assert (tmp_path / "matched/sources/router.py").read_text(encoding="utf-8") == "a = [1, 2"
        return
    assert option["proposed_value"] == expected
    revision = repair.propose(option["proposed_value"])
    assert revision["status"] == "review_required" and revision["execution_authorized"] is False
    assert repair.resume(reviewed_sha256=preview["plan_sha256"])["reason"] == "repair_approval_required"
    positive.record("repair_preview", revision)
    final = repair.resume(reviewed_sha256=revision["repair_sha256"])
    assert final["verified"]
    if pair[1] == "route_ticket":
        assert final["steps"][0]["outcome"]["result"]["dispatched"] is False
    positive.record("continuation", final, revision["remaining_plan"])
    assert positive.strategies()["summary"]["resolved"] == 1
    assert positive.strategies()["summary"]["options"] == 0


def test_live_cross_domain_advice(tmp_path):
    session = runtime(tmp_path, True)
    (tmp_path / "documents/playbook.md").write_text("Payment terms", encoding="utf-8")
    # Each read is selected by Qwen. The host explicitly supplies their order.
    actions = []
    for pair in PAIRS[2:]:
        step, = plan(session, pair)["plan"]["steps"]
        actions.append({"source": ("and then " if actions else "") + pair[0],
                        "capability": step["capability"], "arguments": step["arguments"]})
    preview = preview_tasks(session.service, " ".join(t["source"] for t in actions), actions)
    assert preview["status"] == "review_required" and not preview["execution_authorized"]
    repair, case = start(session, preview)
    assert case["review_context"]["prior_steps_to_reverify"] == ["task_1:search_document"]
    assert case["review_context"]["remaining_reads_if_approved"] == ["task_2:route_ticket"]
    assert case["options"][0]["proposed_value"] == "late_delivery"
    (tmp_path / "documents/playbook.md").write_text("Different terms", encoding="utf-8")
    stopped = repair.propose(case["options"][0]["proposed_value"])
    assert stopped["status"] == "blocked" and stopped["reason"] == "artifact_changed"
