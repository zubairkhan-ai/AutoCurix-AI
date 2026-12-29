"""Qwen plans, independent comparisons, real local evidence and isolated decisions."""
import pytest

from checks.autonomy_live import _args
from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from checks.strategy_selection_live import _ordered, _approve
from phoenix.config import Config
from phoenix.adaptive_recovery import AdaptiveFlow


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                            "late_delivery"), strict=True)),
                         ids=["data", "software", "research", "business"])
def test_live_domain(tmp_path, pair, expected):
    fixture = runtime(tmp_path, True)
    preview = plan(fixture, pair)
    flow = AdaptiveFlow(Config(tmp_path))
    pending = _begin(flow, preview)
    panel, = pending["alternatives"]["comparisons"]
    assert not panel["execution_authorized"] and pending["calls"] == 1
    if expected is None:
        assert panel["route"] == "manual_source_review" and pending["status"] == "stopped"
        assert not pending["local_options"]
        assert (tmp_path / "sources/router.py").read_text(encoding="utf-8") == "a = [1, 2"
        return
    assert panel["route"] == "inspect" and panel["frontier"] == [1]
    assert pending["local_options"][0]["value"] == expected
    assert not pending["local_options"][0]["execution_authorized"]
    final = _approve(flow, pending, expected)
    assert final["verified"] and final["calls"] == 2
    assert final["adaptive"]["verified_effects"] == 1
    # A fourth verified workflow with a dependent step supplies a second context.
    (tmp_path / "sources/router.py").write_text("def route(x): return x\n", encoding="utf-8")
    ordered = _ordered(fixture, [pair, PAIRS[1]], [preview, plan(fixture, PAIRS[1])])
    for sample in (preview, preview, ordered):
        training = AdaptiveFlow(Config(tmp_path))
        assert _approve(training, _begin(training, sample), expected)["verified"]
    warm = AdaptiveFlow(Config(tmp_path))
    args = _args(preview)
    proposal = warm.preview_grant(**args)
    assert proposal["scope"]["change"]["new"] == expected
    result = warm.start(**args, grant_sha256=proposal["grant_sha256"])
    assert result["adaptive"]["automatic_calls"] == 1 and result["verified"]
    assert result["adaptive"]["decisions"][0]["route"] == "eligible"
    assert final["alternatives"]["comparisons"][0]["outcome"] == "verified_local_effect"


def test_live_four_domains(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def route(x):\n    return x\n", encoding="utf-8")
    pairs = [PAIRS[i] for i in (1, 2, 3, 0)]
    preview = _ordered(fixture, pairs, [plan(fixture, p) for p in pairs])
    flow = AdaptiveFlow(Config(tmp_path), max_replans=3)
    current = _begin(flow, preview)
    for index, value in enumerate(("Payment   terms", "late_delivery", "Converted"), 1):
        panel = current["alternatives"]["comparisons"][-1]
        assert panel["prefix_checks"] == index and panel["options"][0]["calls"] == 4 - index
        current = _approve(flow, current, value)
    assert current["verified"] and current["calls"] == 7 and current["audit"]["reused"] == 3
    assert [p["outcome"] for p in current["alternatives"]["comparisons"]] == ["verified_local_effect"] * 3


def test_live_policy_drift(tmp_path):
    fixture = runtime(tmp_path, True)
    flow = AdaptiveFlow(Config(tmp_path))
    result = _begin(flow, plan(fixture, PAIRS[3]))
    assert result["alternatives"]["comparisons"][0]["options"][0]["facts"]["dispatched"] is False
    path = tmp_path / "business/routing.json"
    path.write_bytes(path.read_bytes() + b"\n")
    done = _approve(flow, result, "late_delivery")
    assert done["reason"] == "adaptive_evidence_changed" and done["calls"] == 1
    assert done["alternatives"]["comparisons"][0]["outcome"] == "not_verified"


def test_live_distinct_lines(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "documents/playbook.md").write_text("Payment  terms\nPayment   terms\n", encoding="utf-8")
    flow = AdaptiveFlow(Config(tmp_path))
    result = _begin(flow, plan(fixture, PAIRS[2]))
    panel, = result["alternatives"]["comparisons"]
    assert panel["route"] == "clarify" and panel["frontier"] == [1, 2]
    assert panel["pairs"][0]["shared"] == 0
    assert result["status"] == "stopped" and result["calls"] == 1
