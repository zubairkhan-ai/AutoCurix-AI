"""Qwen plans only. Local data, history, review and proof remain independent."""
import pytest

from checks.autonomy_live import _args
from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from checks.strategy_selection_live import _ordered, _approve
from PhoenixAI_6F_6I_Demo import CASES, plan_for
from phoenix.adaptive_recovery import AdaptiveFlow
from phoenix.config import Config
from phoenix.execution import ExecutionApproval
from phoenix.experience import ExperienceSession


@pytest.mark.parametrize("index,expected", [(0, "Converted"), (1, "total = sum([2, 4])"),
                                             (2, "Payment   terms"), (3, "late_delivery")],
                         ids=["data", "software", "research", "business"])
def test_live_lesson(tmp_path, index, expected):
    fixture = runtime(tmp_path, True)
    cfg = Config(tmp_path)
    # Qwen plans the dependent module. The malformed inline expression is a
    # controlled local fixture, never supplied by a model or run as Python.
    module = plan(fixture, PAIRS[1])
    (tmp_path / "sources/router.py").write_text("def route(x): return x\n", encoding="utf-8")
    if index == 1:
        pair = CASES[1].actions[0]
        preview = plan_for(fixture.service, [pair])
    else:
        pair = PAIRS[index]
        preview = plan(fixture, pair)
    args = _args(preview)
    ordered = _ordered(fixture, [pair, PAIRS[1]], [preview, module])
    for n, training in enumerate((preview, preview, preview, ordered)):
        cold = ExperienceSession(cfg).preview(**args)
        assert cold["status"] == "withheld" and cold["experience"]["verified"] == n
        flow = AdaptiveFlow(cfg)
        assert _approve(flow, _begin(flow, training), expected)["verified"]
    f = ExperienceSession(cfg)
    proposal = f.preview(**args)
    assert not proposal["execution_authorized"] and proposal["experience"]["matched"] == 3
    scope = proposal["review"]
    assert scope["change"]["new"] == expected
    final = f.accept(reviewed_sha256=proposal["review_sha256"],
                     approval=ExecutionApproval(scope["revised_plan_sha256"]))
    assert final["status"] == "verified" and final["calls"] == 1
    assert final["workflow"]["audit"]["status"] == "passed"


def test_live_no_source_rewrite(tmp_path):
    fixture = runtime(tmp_path, True)
    result = ExperienceSession(Config(tmp_path)).preview(**_args(plan(fixture, PAIRS[1])))
    assert result["reason"] == "contract_not_enrolled"
    assert (tmp_path / "sources/router.py").read_text(encoding="utf-8") == "a = [1, 2"


def test_live_ambiguous(tmp_path):
    fixture = runtime(tmp_path, True)
    (tmp_path / "documents/playbook.md").write_text("Payment  terms\nPayment   terms\n", encoding="utf-8")
    result = ExperienceSession(Config(tmp_path)).preview(**_args(plan(fixture, PAIRS[2])))
    assert result["reason"] == "no_unique_edit" and "review" not in result
