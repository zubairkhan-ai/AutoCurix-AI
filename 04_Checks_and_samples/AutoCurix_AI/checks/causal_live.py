"""Use real Qwen plan extraction. Only the existing supervised workflow handles fixture approvals."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from phoenix.causal_evidence import CausalFlow, CausalHistory
from phoenix.config import Config
from phoenix.domains import preview_tasks


def _grant(flow, result, expected):
    assert not result["execution_authorized"] and result["status"] == "review_required"
    assert result["review"]["change"]["new"] == expected
    assert result["causal_evidence"]["counts"]["local_effect"] == 0
    return flow.resume(reviewed_sha256=result["review_sha256"])


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                         "late_delivery"), strict=True)),
                         ids=["data", "software", "research", "business"])
def test_live_attribution(tmp_path, pair, expected):
    cfg = Config(tmp_path)
    fixture = runtime(tmp_path, True)
    flow = CausalFlow(cfg)
    result = _begin(flow, plan(fixture, pair))
    if expected is None:
        assert result["reason"] == "manual_source_review" and result["calls"] == 1
        assert (tmp_path / "sources/router.py").read_text(encoding="utf-8") == "a = [1, 2"
    else:
        result = _grant(flow, result, expected)
        assert result["audit"]["status"] == "passed" and result["verified"] and result["calls"] == 2
    report = result["causal_evidence"]
    row, = report["incidents"]
    assert row["code"] == pair[3] and row["cause"] == pair[4]
    assert not report["execution_authorized"] and report["status"] == "checked"
    if expected is None:
        assert row["verdict"] == "withheld" and row["contrast"] is None
    else:
        assert row["verdict"] == "local_effect"
        assert row["contrast"]["original"] is False and row["contrast"]["revised"] is True
        assert row["contrast"]["proof"] == result["audit"]["checks"][0]["proof"]
    historical, = CausalHistory(cfg).explain(row["id"])["incidents"]
    assert historical["contrast"] is None and historical["verdict"] != "local_effect"


def test_live_chain(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def relay(t):\n    return t\n", encoding="utf-8")
    actions = []
    for i in (1, 2, 3, 0):
        step, = plan(fixture, PAIRS[i])["plan"]["steps"]
        actions.append(dict(source=("and then " if actions else "") + PAIRS[i][0],
                            capability=step["capability"], arguments=step["arguments"]))
    flow = CausalFlow(Config(tmp_path), max_replans=3)
    preview = preview_tasks(flow.service, " ".join(a["source"] for a in actions), actions)
    result = _begin(flow, preview)
    for expected in ("Payment   terms", "late_delivery", "Converted"):
        result = _grant(flow, result, expected)
    assert result["verified"] and result["calls"] == 7
    report = result["causal_evidence"]
    assert report["counts"]["local_effect"] == 3
    assert [row["contrast"]["field"] for row in report["incidents"]] == ["query", "category", "target"]
    assert [row["blocked_count"] for row in report["incidents"]] == [2, 1, 0]


def test_live_changed_policy(tmp_path):
    fixture = runtime(tmp_path, True)
    flow = CausalFlow(Config(tmp_path))
    current = _begin(flow, plan(fixture, PAIRS[3]))
    path = tmp_path / "business/routing.json"
    path.write_bytes(path.read_bytes() + b"\n")
    final = _grant(flow, current, "late_delivery")
    assert final["calls"] == 1 and final["reason"] == "artifact_changed" and not final["verified"]
    row, = final["causal_evidence"]["incidents"]
    assert row["verdict"] == "withheld" and row["reason"] == "resource_changed"
