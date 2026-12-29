"""Qwen plan extraction, supervised local outcomes and fresh whole-graph audits."""
import json

import pytest

from checks.diagnosis_live import PAIRS
from checks.failure_graph_live import _begin
from checks.strategies_live import plan, runtime
from phoenix.config import Config
from phoenix.failure_graph import GraphRecoveryFlow
from phoenix.graph_consolidation import ConsolidatedFlow, GraphConsolidator
from phoenix.graph_maintenance import rebuild_copy


def _finish(cfg, preview, expected):
    flow = GraphRecoveryFlow(cfg)
    result = _begin(flow, preview)
    if expected is None:
        assert result["reason"] == "manual_source_review" and not result["verified"]
        return
    assert result["status"] == "review_required" and not result["execution_authorized"]
    assert result["review"]["change"]["new"] == expected
    final = flow.resume(reviewed_sha256=result["review_sha256"])
    assert final["verified"] and final["audit"]["status"] == "passed"


@pytest.mark.parametrize("pair,expected", tuple(zip(PAIRS, ("Converted", None, "Payment   terms",
                                                         "late_delivery"), strict=True)),
                         ids=["data", "software", "research", "business"])
def test_live_consolidation(tmp_path, pair, expected):
    fixture = runtime(tmp_path, True)
    cfg = Config(tmp_path)
    preview = plan(fixture, pair)
    for _ in range(4):
        _finish(cfg, preview, expected)
    audit = GraphConsolidator(cfg).audit()
    group, = audit["groups"]
    assert not audit["execution_authorized"] and audit["counts"]["repeated_observations"] == 3
    assert group["context"]["code"] == pair[3] and group["context"]["cause"] == pair[4]
    assert group["quality"] == "withheld" and group["current"]["workflows"] == 4
    if expected is None:
        assert group["current"]["counts"]["not_attempted"] == 4
        assert "no_grounded_strategy" in group["reasons"]
    else:
        assert group["current"]["counts"]["verified"] == 4
        assert group["reasons"] == ["limited_context_diversity"]
        fresh = ConsolidatedFlow(cfg)
        pending = _begin(fresh, preview)
        assert pending["graph"]["consolidation"]["quality"] == "withheld"
        assert pending["review"]["change"]["new"] == expected
        assert fresh.decline()["calls"] == 1


def test_live_shared_mechanism_and_copy(tmp_path):
    cfg = Config(tmp_path / "source")
    fixture = runtime(cfg.workspace, True)
    _finish(cfg, plan(fixture, PAIRS[0]), "Converted")
    _finish(cfg, plan(fixture, PAIRS[3]), "late_delivery")
    audit = GraphConsolidator(cfg).audit()
    link, = audit["related_patterns"]
    assert set(link["domains"]) == {"data_science", "business_automation"}
    assert not link["transfer_allowed"] and all(g["quality"] == "withheld" for g in audit["groups"])
    dest = tmp_path / "separate"
    rebuild_copy(cfg, dest, expected_sha256=audit["snapshot_sha256"])
    assert GraphConsolidator(Config(dest)).audit() == audit
    assert not GraphConsolidator(cfg).audit(window=1)["related_patterns"]


def test_live_review_still_required(tmp_path):
    cfg = Config(tmp_path)
    fixture = runtime(tmp_path, True)
    preview = plan(fixture, PAIRS[3])
    for _ in range(3):
        _finish(cfg, preview, "late_delivery")
    policy = tmp_path / "business/routing.json"
    rules = json.loads(policy.read_text(encoding="utf-8"))
    rules["billing"] = {"queue": "Finance", "response_hours": 12}
    policy.write_text(json.dumps(rules), encoding="utf-8")
    _finish(cfg, preview, "late_delivery")
    fresh = ConsolidatedFlow(cfg)
    current = _begin(fresh, plan(fixture, PAIRS[3]))
    quality = current["graph"]["consolidation"]
    assert quality["quality"] == "corroborated" and quality["verified_contexts"] == 2
    assert current["status"] == "review_required" and current["calls"] == 1
    assert not current["execution_authorized"] and not quality["execution_authorized"]
    assert fresh.decline()["status"] == "declined"
