"""Exercise public workflows against temporary workspaces, including real correction failures."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest

from PhoenixAI_8EF_Demo import (CASES, DOC, TICKET, approved, begin, enroll, fixtures, prepare,
                                render, review, setup, single_class)
from phoenix import adaptive_recovery as policy
from phoenix.adaptive_recovery import AdaptiveFlow
from phoenix.recovery_alternatives import AlternativeFlow


@pytest.fixture
def cfg(tmp_path):
    return setup(tmp_path / "space with spaces")


domains = pytest.mark.parametrize("case", CASES[:4], ids=lambda c: c.name)


@domains
def test_prior_is_not_permission(cfg, case):
    flow, pending = approved(AdaptiveFlow, cfg, case)
    assert pending["status"] == "review_required"
    row, = pending["adaptive"]["decisions"]
    assert (row["route"], row["verified_history"], row["outcome"]) == ("review", 0, "pending")
    assert flow.decline()["adaptive"]["verified_effects"] == 0
    enroll(cfg, case)
    flow, result = approved(AdaptiveFlow, cfg, case)
    data = result["adaptive"]
    assert data["mode"] == "automatic" and data["automatic_calls"] == data["verified_effects"] == 1
    assert data["audit"] == "passed" and data["decisions"][0]["route"] == "eligible"
    assert data["decisions"][0]["matches"] == 3
    assert result["graph"]["status"] == "recorded"
    flow, pending = begin(cfg, case.actions, flow_type=AdaptiveFlow)
    assert pending["status"] == "review_required" and pending["adaptive"]["automatic_calls"] == 0
    assert flow.decline()["calls"] == 1


@domains
def test_private_review_and_once_only(cfg, case):
    flow, pending = begin(cfg, case.actions, flow_type=AdaptiveFlow)
    token = pending["review_sha256"]
    pending["review"]["change"]["new"] = "secret"
    pending["alternatives"]["comparisons"].clear()
    pending["adaptive"]["decisions"][0]["route"] = "eligible"
    for wrong in (None, False, "", "not approved"):
        assert flow.resume(reviewed_sha256=wrong)["status"] == "blocked"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: flow.resume(reviewed_sha256=token), range(2)))
    assert sorted(r["status"] for r in results) == ["blocked", "verified"]
    final, = (r for r in results if r["verified"])
    assert final["calls"] == 2 and final["adaptive"]["mode"] == "manual"
    assert final["adaptive"]["decisions"][0]["route"] == "review"
    text = json.dumps(final["adaptive"])
    for value in (case.changes[0][1], token, "secret", "plan_sha256", str(cfg.workspace)):
        assert value not in text


@domains
def test_grant_is_scoped(cfg, case):
    flow = AdaptiveFlow(cfg)
    args = prepare(flow, case.actions)
    grant = flow.preview_grant(**args)["grant_sha256"]
    replay = AdaptiveFlow(cfg).start(**args, grant_sha256=grant)
    assert replay["reason"] == "invalid_grant" and replay["adaptive"]["calls"] == 0
    assert flow.revoke()
    assert flow.start(**args, grant_sha256=grant)["status"] == "blocked"


@domains
def test_history_change_stops_revision(cfg, case):
    flow, pending = begin(cfg, case.actions, flow_type=AdaptiveFlow)
    other, req = begin(cfg, [TICKET], flow_type=AdaptiveFlow)
    assert other.decline()["graph"]["status"] == "recorded"
    final = review(flow, pending, case.changes[0])
    assert final["reason"] == "adaptive_evidence_changed" and final["calls"] == 1
    assert final["graph"]["status"] == "recorded" and not final["verified"]
    assert flow.resume(reviewed_sha256=pending["review_sha256"])["status"] == "blocked"


@domains
def test_comparison_failure_before_review(cfg, case, monkeypatch):
    def unavailable(*_):
        raise OSError("private-path")
    monkeypatch.setattr("phoenix.recovery_alternatives.evaluate", unavailable)
    _, stopped = begin(cfg, case.actions, flow_type=AdaptiveFlow)
    assert stopped["reason"] == "adaptive_comparison_unavailable"
    assert stopped["calls"] == 1 and "review_sha256" not in stopped
    assert "private-path" not in json.dumps(stopped["adaptive"])


@domains
def test_comparison_failure_after_review(cfg, case, monkeypatch):
    flow, pending = begin(cfg, case.actions, flow_type=AdaptiveFlow)
    monkeypatch.setattr(policy, "evaluate", lambda *_: ({}, []))
    stopped = review(flow, pending, case.changes[0])
    assert stopped["reason"] == "adaptive_evidence_changed"
    assert stopped["calls"] == 1 and stopped["adaptive"]["verified_effects"] == 0


def test_new_veto_does_not_change_previous_behavior(cfg):
    single_class(cfg)
    actions = CASES[0].actions
    old, pending = begin(cfg, actions, flow_type=AlternativeFlow)
    assert pending["status"] == "review_required"
    assert old.decline()["status"] == "declined"
    flow, stopped = begin(cfg, actions, flow_type=AdaptiveFlow)
    assert stopped["reason"] == "adaptive_no_viable_option"
    assert stopped["adaptive"]["decisions"][0]["vetoes"] == ["insufficient_classes"]
    assert stopped["replans"] == 0 and stopped["calls"] == 1
    assert flow.resume(reviewed_sha256=pending["review_sha256"])["status"] == "blocked"


def test_non_dominated_lines_require_new_intent(tmp_path):
    cfg = fixtures(tmp_path / "isolated")
    flow, result = begin(cfg, [DOC], flow_type=AdaptiveFlow)
    assert result["reason"] == "adaptive_clarify" and "review" not in result
    assert result["adaptive"]["decisions"][0]["remaining"] == 2
    assert result["graph"]["status"] == "recorded"
    assert flow.decline()["status"] == "blocked"


def test_four_domain_final_audit(cfg):
    chain = CASES[4]
    flow, current = begin(cfg, chain.actions, flow_type=AdaptiveFlow, limit=3)
    for i, change in enumerate(chain.changes):
        assert current["adaptive"]["verified_effects"] == 0
        assert current["alternatives"]["comparisons"][-1]["prefix_checks"] == i + 1
        current = review(flow, current, change)
    assert current["adaptive"]["verified_effects"] == 3
    assert current["audit"]["reused"] == 3 and current["calls"] == 7
    assert current["adaptive"]["automatic_calls"] == 0


@pytest.mark.parametrize("field,value", [("verified_contexts", 1), ("matching_verified", 0),
                                         ("current_verified", 3), ("retained_failures", 1),
                                         ("retained_conflicts", 1), ("retained_inconclusive", 1)])
def test_eligibility_floor(field, value):
    past = dict(current_verified=4, matching_verified=1, verified_contexts=2,
                retained_failures=0, retained_conflicts=0, retained_inconclusive=0,
                advice="review_correction")
    panel = dict(prior=past, status="compared", frontier=[1], original_offer=1,
                 options=[dict(option=1, status="feasible")], route="supported_review")
    assert policy._route(panel) == "eligible"
    past[field] = value
    assert policy._route(panel) == "review"


@pytest.mark.parametrize("choice", ["manual", "grant", "cancel", "decline"])
def test_cli(cfg, tmp_path, choice, monkeypatch, capsys):
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(cfg.workspace))
    args = prepare(AdaptiveFlow(cfg), [TICKET])
    path = tmp_path / "saved.json"
    path.write_text(json.dumps(args["plan"]), encoding="utf-8")
    cli = [args["objective"], "--plan-file", str(path), "--expected-sha256",
           args["approval"].plan_sha256, "--execute"]
    if choice in ("grant", "cancel"):
        cli.append("--preapprove")
    if choice == "grant":
        enroll(cfg, CASES[3])

    def reply(prompt):
        view = json.loads(capsys.readouterr().out)
        if choice == "grant":
            return view["grant_sha256"]
        return view["review_sha256"] if choice == "manual" else ""

    monkeypatch.setattr("builtins.input", reply)
    assert policy.main(cli) == (0 if choice in ("grant", "manual") else 2)
    assert "item_return" not in capsys.readouterr().out


def test_html_escapes_fixture_text():
    item = dict(workflow_verified=False, workflow_status="stopped", reason="<script>",
                calls=0, automatic_calls=0, decisions=[])
    text = render(dict(paired_cases=1, verified=0, calls=dict(baseline=0, adaptive=0),
                       cases=[dict(case="<script>", baseline=item, adaptive=item)]))
    assert "<script>" not in text and "&lt;script&gt;" in text and "default-src 'none'" in text
