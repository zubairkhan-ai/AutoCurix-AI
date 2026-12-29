"""Qwen generates plans. Separate fixture approvals and real local tools exercise the policy."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from checks.strategy_selection_live import _ordered, _approve
from phoenix.causal_evidence import CausalFlow
from phoenix.config import Config
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.execution import ExecutionApproval


def _args(preview):
    p = preview["plan"]
    return dict(plan=p, objective=p["objective"], approval=ExecutionApproval(preview["plan_sha256"]))


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                            "late_delivery"), strict=True)),
                         ids=["data", "software_file", "research", "business"])
def test_live_scope(tmp_path, pair, expected):
    fixture = runtime(tmp_path, True)
    cfg = Config(tmp_path)
    preview = plan(fixture, pair)
    args = _args(preview)
    flow = AutonomyFlow(cfg)
    proposal = flow.preview_grant(**args)
    path = tmp_path / "sources/router.py"
    if expected is None:
        assert proposal["reason"] == "contract_not_enrolled"
        current = flow.start(**args)
        assert current["reason"] == "manual_source_review" and current["calls"] == 1
        assert path.read_text(encoding="utf-8") == "a = [1, 2"
        return
    assert proposal["scope"]["change"]["new"] == expected
    current = flow.start(**args, grant_sha256=proposal["grant_sha256"])
    assert current["autonomy"]["mode"] == "manual" and current["calls"] == 1
    assert _approve(flow, current, expected)["verified"]
    path.write_text("def route(x):\n    return x\n", encoding="utf-8")
    module = plan(fixture, PAIRS[1])
    ordered = _ordered(fixture, [pair, PAIRS[1]], [preview, module])
    for sample in (preview, preview, ordered):
        training = CausalFlow(cfg)
        pending = _begin(training, sample)
        assert pending["review"]["change"]["new"] == expected
        assert training.resume(reviewed_sha256=pending["review_sha256"])["verified"]
    flow = AutonomyFlow(cfg)
    grant = flow.preview_grant(**args)
    assert grant["scope"]["change"]["new"] == expected
    final = flow.start(**args, grant_sha256=grant["grant_sha256"])
    assert final["autonomy"]["mode"] == "automatic" and final["audit"]["status"] == "passed"
    assert final["calls"] == 2 and final["autonomy"]["contexts"] == 2
    assert final["causal_evidence"]["counts"]["local_effect"] == 1
    assert final["runs"][-1]["steps"][0]["outcome"]["result"].get("dispatched", False) is False


def test_live_four_domains(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def route(x):\n    return x\n", encoding="utf-8")
    pairs = [PAIRS[i] for i in (1, 2, 3, 0)]
    preview = _ordered(fixture, pairs, [plan(fixture, p) for p in pairs])
    flow = AutonomyFlow(Config(tmp_path), max_replans=3)
    assert flow.preview_grant(**_args(preview))["status"] == "blocked"
    current = _begin(flow, preview)
    for literal in ("Payment   terms", "late_delivery", "Converted"):
        assert current["autonomy"]["mode"] == "manual"
        current = _approve(flow, current, literal)
    assert current["verified"] and current["calls"] == 7 and current["audit"]["reused"] == 3
    assert current["autonomy"]["automatic_calls"] == 0


def test_live_changed_policy(tmp_path):
    fixture = runtime(tmp_path, True)
    args = _args(plan(fixture, PAIRS[3]))
    flow = AutonomyFlow(Config(tmp_path))
    proposal = flow.preview_grant(**args)
    path = tmp_path / "business/routing.json"
    path.write_bytes(path.read_bytes() + b"\n")
    result = flow.start(**args, grant_sha256=proposal["grant_sha256"])
    assert result["reason"] == "input_changed" and result["autonomy"]["calls"] == 0


def test_live_multiple_options(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "documents/playbook.md").write_text("Payment  terms\nPayment   terms\n", encoding="utf-8")
    args = _args(plan(fixture, PAIRS[2]))
    flow = AutonomyFlow(Config(tmp_path))
    assert flow.preview_grant(**args)["reason"] == "no_unique_edit"
    result = flow.start(**args)
    assert result["status"] == "review_required" and result["autonomy"]["automatic_calls"] == 0
    assert flow.decline()["calls"] == 1
