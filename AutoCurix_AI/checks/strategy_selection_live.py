"""Live Qwen planning. All approvals and input changes are confined to temporary fixtures."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from phoenix.config import Config
from phoenix.domains import preview_tasks
from phoenix.strategy_selection import StrategyFlow


def _ordered(fixture, pairs, previews):
    tasks = []
    for pair, preview in zip(pairs, previews, strict=True):
        step, = preview["plan"]["steps"]
        tasks.append(dict(source=("and then " if tasks else "") + pair[0],
                          capability=step["capability"], arguments=step["arguments"]))
    return preview_tasks(fixture.service, " ".join(t["source"] for t in tasks), tasks)


def _approve(flow, current, expected):
    assert current["status"] == "review_required" and current["execution_authorized"] is False
    assert current["review"]["change"]["new"] == expected
    assert current["strategy_selection"]["advice"]["execution_authorized"] is False
    return flow.resume(reviewed_sha256=current["review_sha256"])


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                          "late_delivery"), strict=True)),
                         ids=["data", "software", "research", "business"])
def test_live_history_and_review(tmp_path, pair, expected):
    fixture = runtime(tmp_path, True)
    config = Config(tmp_path)
    preview = plan(fixture, pair)
    if expected is None:
        result = _begin(StrategyFlow(config), preview)
        assert result["strategy_selection"]["advice"]["route"] == "manual_source_review"
        assert result["calls"] == 1 and result["status"] == "stopped"
        assert (tmp_path / "sources/router.py").read_text(encoding="utf-8") == "a = [1, 2"
        return
    (tmp_path / "sources/router.py").write_text("def route(x):\n    return x\n", encoding="utf-8")
    module = plan(fixture, PAIRS[1])
    combined = _ordered(fixture, [pair, PAIRS[1]], [preview, module])
    for i in range(5):
        flow = StrategyFlow(config)
        current = _begin(flow, combined if i == 3 else preview)
        d = current["strategy_selection"]["advice"]
        assert d["history"]["current_verified"] == i
        assert d["route"] == ("review_correction" if i == 4 else "inspect_candidate")
        if i == 4:
            assert d["recommendation"]["separate_approval_required"] is True
            assert d["recommendation"]["option"] == current["review"]["option"]
            assert flow.resume(reviewed_sha256=preview["plan_sha256"])["status"] == "blocked"
        done = _approve(flow, current, expected)
        assert done["verified"] and done["calls"] == 2 + int(i == 3)
        assert done["causal_evidence"]["counts"]["local_effect"] == 1
        assert done["strategy_selection"]["reviews"] == [d]


def test_live_four_domains(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def load(x):\n    return x\n", encoding="utf-8")
    pairs = [PAIRS[i] for i in (1, 2, 3, 0)]
    preview = _ordered(fixture, pairs, [plan(fixture, pair) for pair in pairs])
    flow = StrategyFlow(Config(tmp_path), max_replans=3)
    current = _begin(flow, preview)
    for expected in ("Payment   terms", "late_delivery", "Converted"):
        assert current["strategy_selection"]["advice"]["route"] == "inspect_candidate"
        current = _approve(flow, current, expected)
    assert current["verified"] and current["calls"] == 7 and current["audit"]["reused"] == 3
    assert [r["local"]["blocked_steps"] for r in current["strategy_selection"]["reviews"]] == [2, 1, 0]
    assert current["causal_evidence"]["counts"]["local_effect"] == 3


def test_live_tradeoff(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "documents/playbook.md").write_text(
        "Payment  terms\nPayment   terms\nPayment   terms\n", encoding="utf-8")
    flow = StrategyFlow(Config(tmp_path))
    current = _begin(flow, plan(fixture, PAIRS[2]))
    d = current["strategy_selection"]["advice"]
    assert d["route"] == "clarify_choice" and d["recommendation"] is None
    assert flow.decline()["calls"] == 1


def test_live_policy_changed(tmp_path):
    fixture = runtime(tmp_path, True)
    flow = StrategyFlow(Config(tmp_path))
    current = _begin(flow, plan(fixture, PAIRS[3]))
    policy = tmp_path / "business/routing.json"
    policy.write_bytes(policy.read_bytes() + b"\n")
    result = _approve(flow, current, "late_delivery")
    assert result["strategy_selection"]["advice"]["reason"] == "resource_changed"
    assert result["calls"] == 1 and result["reason"] == "artifact_changed" and not result["verified"]
