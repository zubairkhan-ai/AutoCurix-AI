"""Live Qwen selections with actual local recovery and reopened SQLite histories."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.strategies_live import plan, runtime
from phoenix.config import Config
from phoenix.domains import preview_tasks
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import FailureGraph, GraphRecoveryFlow


def _begin(flow, preview):
    return flow.start(preview["plan"], objective=preview["plan"]["objective"],
                      approval=ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True))


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                         "late_delivery"), strict=True)),
                         ids=["data_science", "software", "research", "business"])
def test_live_observation(tmp_path, pair, expected):
    fixture = runtime(tmp_path, True)
    preview = plan(fixture, pair)
    config = Config(tmp_path)
    flow = GraphRecoveryFlow(config)
    current = _begin(flow, preview)
    if expected is None:
        assert current["reason"] == "manual_source_review" and not current["verified"]
    else:
        assert current["status"] == "review_required" and not current["graph"]["matches"]
        assert current["review"]["change"]["new"] == expected
        assert not flow.graph.path.exists()
        current = flow.resume(reviewed_sha256=current["review_sha256"])
        assert current["verified"] and current["audit"]["status"] == "passed"
    assert current["graph"]["status"] == "recorded"
    graph = FailureGraph(config)
    incident, = graph.recent()
    assert (incident["code"], incident["cause"]) == (pair[3], pair[4])
    assert incident["outcome"] == ("stopped" if expected is None else "verified_revision")
    assert bool(incident["verification"]) == (expected is not None)
    assert graph.trace(incident["id"])["focus"] == incident["id"]
    if expected is not None:
        repeat = GraphRecoveryFlow(config)
        pending = _begin(repeat, preview)
        match, = pending["graph"]["matches"]
        assert match["id"] == incident["id"] and not match["execution_authorized"]
        assert pending["status"] == "review_required" and repeat.decline()["calls"] == 1


def test_live_cross_domain_graph(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def relay(t):\n    return t\n", encoding="utf-8")
    selections = [plan(fixture, pair) for pair in PAIRS]
    config = Config(tmp_path)
    # Seed one separately approved data case. Later business evidence shares
    # the mechanism but must retain its own strategy and exact approval.
    earlier = GraphRecoveryFlow(config)
    pending = _begin(earlier, selections[0])
    assert pending["review"]["change"]["new"] == "Converted"
    initial = earlier.resume(reviewed_sha256=pending["review_sha256"])
    assert initial["verified"]
    actions = []
    for i in (1, 2, 3, 0):
        step, = selections[i]["plan"]["steps"]
        actions.append(dict(source=("and then " if actions else "") + PAIRS[i][0],
                            capability=step["capability"], arguments=step["arguments"]))
    flow = GraphRecoveryFlow(config, max_replans=3)
    preview = preview_tasks(flow.service, " ".join(a["source"] for a in actions), actions)
    assert preview["status"] == "review_required"
    current = _begin(flow, preview)
    for replacement in ("Payment   terms", "late_delivery", "Converted"):
        assert current["status"] == "review_required"
        assert current["review"]["change"]["new"] == replacement
        if replacement == "late_delivery":
            match, = current["graph"]["matches"]
            assert match["cross_domain"] and match["matched_on"] == ["mechanism"]
            assert not match["execution_authorized"]
        current = flow.resume(reviewed_sha256=current["review_sha256"])
    assert current["verified"] and current["calls"] == 7
    cases = FailureGraph(config).trace(current["graph"]["incident_ids"][0])["incidents"]
    assert [case["code"] for case in cases] == [PAIRS[i][3] for i in (2, 3, 0)]
    assert all(c["outcome"] == "verified_revision" for c in cases)
