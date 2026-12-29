"""Live Qwen extraction followed by explicit local fixture decisions and graph queries."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from phoenix.config import Config
from phoenix.domains import preview_tasks
from phoenix.failure_graph import GraphRecoveryFlow
from phoenix.graph_reasoning import GraphReasoner, ReasoningFlow


def _grant(flow, result, expected):
    assert result["status"] == "review_required" and not result["execution_authorized"]
    assert result["review"]["change"]["new"] == expected
    return flow.resume(reviewed_sha256=result["review_sha256"])


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                         "late_delivery"), strict=True)),
                         ids=["data", "software", "research", "business"])
def test_live_history(tmp_path, pair, expected):
    fixture = runtime(tmp_path, True)
    cfg = Config(tmp_path)
    preview = plan(fixture, pair)
    for _ in range(4):
        old = GraphRecoveryFlow(cfg)
        result = _begin(old, preview)
        if expected is None:
            assert result["reason"] == "manual_source_review"
        else:
            assert _grant(old, result, expected)["verified"]
    # A new live extraction, using the same model and unchanged workspace.
    fresh = ReasoningFlow(cfg)
    current = _begin(fresh, plan(fixture, pair))
    if expected is None:
        assert current["reason"] == "manual_source_review" and current["calls"] == 1
        report = GraphReasoner(cfg).explain(current["graph"]["incident_ids"][0])
        assert report["comparable"]["counts"]["not_attempted"] == 4
        assert report["assessment"]["advisory_strategy"] is None
        assert "no_grounded_strategy" in report["assessment"]["reasons"]
    else:
        report = current["graph"]["reasoning"]
        assert report["assessment"]["status"] == "supported"
        assert report["assessment"]["advisory_strategy"] == report["subject"]["strategy"]
        assert report["comparable"]["counts"]["verified"] == 4
        assert current["review"]["change"]["new"] == expected
        assert fresh.decline()["calls"] == 1
    assert report["subject"]["code"] == pair[3] and report["subject"]["cause"] == pair[4]
    assert not report["execution_authorized"]
    assert report["window"]["workflows"] == 4


def test_live_analogy_does_not_transfer_approval(tmp_path):
    fixture = runtime(tmp_path, True)
    cfg = Config(tmp_path)
    data = plan(fixture, PAIRS[0])
    for _ in range(4):
        seed = GraphRecoveryFlow(cfg)
        assert _grant(seed, _begin(seed, data), "Converted")["verified"]
    flow = ReasoningFlow(cfg)
    pending = _begin(flow, plan(fixture, PAIRS[3]))
    report = pending["graph"]["reasoning"]
    group, = report["related"]
    assert group["relation"] == "cross_domain" and group["counts"]["verified"] == 4
    assert report["comparable"]["resolved_attempts"] == 0
    assert report["assessment"]["status"] == "withheld"
    assert _grant(flow, pending, "late_delivery")["verified"]


def test_live_revised_workflow_uses_original_steps(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def relay(t):\n    return t\n", encoding="utf-8")
    cfg = Config(tmp_path)
    actions = []
    for i in (1, 2, 3, 0):
        step, = plan(fixture, PAIRS[i])["plan"]["steps"]
        actions.append(dict(source=("and then " if actions else "") + PAIRS[i][0],
                            capability=step["capability"], arguments=step["arguments"]))
    flow = ReasoningFlow(cfg, max_replans=3)
    preview = preview_tasks(flow.service, " ".join(a["source"] for a in actions), actions)
    result = _begin(flow, preview)
    for index, value in enumerate(("Payment   terms", "late_delivery", "Converted")):
        current = result["graph"]["reasoning"]
        assert current["window"]["workflows"] == 0 and len(current["paths"]["downstream"]) == 2-index
        assert current["subject"]["capability"] == actions[index+1]["capability"]
        result = _grant(flow, result, value)
    assert result["verified"] and result["calls"] == 7 and result["audit"]["status"] == "passed"
    for uid in result["graph"]["incident_ids"]:
        report = GraphReasoner(cfg).explain(uid)
        assert report["window"]["workflows"] == 0
        assert report["paths"]["outcome"][-1]["kind"] == "verification"
