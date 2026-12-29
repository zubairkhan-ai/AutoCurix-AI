"""7B integration tests with real Phase 6/7A sessions in temporary workspaces."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
import json
import re
import sqlite3

import pytest

from PhoenixAI_6F_6I_Demo import (DATA, CODE, DOC, TICKET, MODULE, SCOPE, TIE,
                                 fixtures, inject_busy, plan_for)
from PhoenixAI_7B_Demo import exercise
from phoenix import graph_reasoning as reasoning
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import GraphRecoveryFlow, main as run_cli
from phoenix.failure_ontology import identifier, observe
from phoenix.graph_reasoning import GraphReasoner, ReasoningFlow, main
from phoenix.reasoning_view import save_view
from phoenix.recovery_statistics import Comparison, support


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    config = fixtures(tmp_path / "project")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(config.workspace))
    return config


def start(flow, *tasks, faults=0):
    preview = plan_for(flow.service, tasks)
    retry = None
    if faults:
        inject_busy(flow.service, faults)
        retry = RecoveryPolicy((preview["plan"]["steps"][0]["id"],))
    return flow.start(preview["plan"], objective=preview["plan"]["objective"],
                      approval=ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True,
                                                 recovery=retry))


def approve(flow, pending):
    assert pending["status"] == "review_required"
    return flow.resume(reviewed_sha256=pending["review_sha256"])


def seed(cfg, task=TICKET):
    flow = GraphRecoveryFlow(cfg)
    result = approve(flow, start(flow, task))
    assert result["verified"] and result["graph"]["status"] == "recorded"
    event, = observe(flow._flow, result)
    return event


def pending(cfg, task=TICKET):
    flow = ReasoningFlow(cfg)
    review = start(flow, task)
    assert review["status"] == "review_required"
    return flow, review, review["graph"]["reasoning"]


def insert(cfg, base, **changes):
    graph = GraphReasoner(cfg).graph
    event = replace(base, workflow=identifier("fixture", graph.summary()["workflows"]), **changes)
    assert graph._record((event,)) == "recorded"
    return event


@pytest.mark.parametrize("task,expected", [(DATA, "use_observed_header"), (CODE, "close_inline_delimiters"),
                                           (DOC, "use_observed_phrase"), (TICKET, "use_observed_policy_key")])
def test_learns_from_legacy_records_without_changing_them(cfg, task, expected):
    reader = GraphReasoner(cfg)
    ids = [seed(cfg, task).id for _ in range(4)]
    path = reader.graph.path
    before = sha256(path.read_bytes()).hexdigest()
    flow, review, info = pending(cfg, task)
    assert info["assessment"]["advisory_strategy"] == expected
    assert info["assessment"]["status"] == "supported" and not info["execution_authorized"]
    assert info["comparable"]["counts"]["verified"] == 4
    assert info["comparable"]["verified_fraction"] == 1
    assert info["comparable"]["support_score"] == pytest.approx(.5101, abs=.0001)
    assert review["calls"] == 1 and not review["execution_authorized"]
    assert info["window"]["workflows"] == 4 and info["context"] == "pending_review"
    assert reader.explain(ids[0])["window"]["workflows"] == 0
    assert reader.explain(ids[3])["assessment"]["status"] == "withheld"
    assert sha256(path.read_bytes()).hexdigest() == before
    final = approve(flow, review)
    assert final["verified"] and final["calls"] == 2
    past = GraphReasoner(cfg).latest()
    assert past["context"] == "retrospective" and past["comparable"] == info["comparable"]
    assert past["subject"]["id"] == info["subject"]["id"]
    assert past["assessment"]["advisory_strategy"] is None
    assert past["paths"]["outcome"][-1]["kind"] == "verification"


@pytest.mark.parametrize("task", [DATA, CODE, DOC, TICKET])
def test_paths_are_actual_scoped_edges(cfg, task):
    case = seed(cfg, task)
    reader = GraphReasoner(cfg)
    report = reader.explain(case.id)
    edges = {(e["incident"], e["source"], e["relation"], e["target"])
             for e in reader.graph.trace(case.id)["edges"]}
    diagnosis = report["paths"]["diagnosis"]
    assert [n["kind"] for n in diagnosis] == ["failure", "incident", "cause", "mechanism"]
    assert [n["kind"] for n in report["paths"]["outcome"]] == [
        "strategy", "incident", "outcome", "verification"]
    for path in (diagnosis, report["paths"]["outcome"]):
        for a, b in zip(path, path[1:]):
            src, dst = (b, a) if b["reverse"] else (a, b)
            assert (case.id, src["id"], b["via"], dst["id"]) in edges
    assert not report["related"] and not report["paths"]["downstream"]


def test_analogy_path_is_evidence_not_permission(cfg):
    prior = [seed(cfg, DATA) for _ in range(4)]
    flow, review, report = pending(cfg)
    group, = report["related"]
    assert group["relation"] == "cross_domain" and group["counts"]["verified"] == 4
    example, = group["examples"]["verified"]
    path = example["shared_mechanism_path"]
    assert [n["kind"] for n in path] == ["incident", "cause", "mechanism", "cause",
                                         "incident", "capability", "domain"]
    assert path[0]["id"] == report["subject"]["id"]
    assert path[4]["id"] == prior[-1].id and path[-1]["label"] == "data_science"
    assert path[3]["reverse"] and path[4]["reverse"]
    assert report["comparable"]["support_score"] is None
    assert report["assessment"]["advisory_strategy"] is None
    assert report["assessment"]["status"] == "withheld"
    assert review["review"]["change"]["new"] == "item_return"
    assert flow.decline()["calls"] == 1


def test_only_earlier_workflows_unchanged_by_later_success(cfg):
    case = seed(cfg, CODE)
    reader = GraphReasoner(cfg)
    before = reader.explain(case.id)
    for i in range(7):
        seed(cfg, CODE)
    assert reader.explain(case.id) == before
    assert reader.latest()["comparable"]["counts"]["verified"] == 7


def test_replans_respect_original_identity_and_exclude_own_workflow(cfg):
    flow = ReasoningFlow(cfg, max_replans=3)
    result = start(flow, MODULE, DOC, TICKET, DATA)
    for index, task in enumerate((DOC, TICKET, DATA)):
        info = result["graph"]["reasoning"]
        assert info["subject"]["capability"] == task[1]
        assert info["window"]["workflows"] == 0
        assert len(info["paths"]["downstream"]) == 2-index
        assert not flow.graph.path.exists()
        result = approve(flow, result)
    assert result["verified"] and result["calls"] == 7
    assert flow.graph.summary()["workflows"] == 1
    for i, uid in enumerate(result["graph"]["incident_ids"]):
        historical = flow.reasoner.explain(uid)
        assert historical["window"]["workflows"] == 0 and historical["related"] == []
        assert "followed_by" not in json.dumps(historical)
        for path in historical["paths"]["downstream"]:
            assert [n["kind"] for n in path] == ["incident", "capability", "domain"]
            assert [n["via"] for n in path[1:]] == ["blocked_step", "in_domain"]
    assert flow.reasoner.latest()["subject"]["id"] == uid


def test_decline_is_not_a_failed_attempt_or_grant(cfg):
    for _ in range(4):
        seed(cfg)
    flow, review, info = pending(cfg)
    assert info["assessment"]["status"] == "supported"
    assert flow.resume(reviewed_sha256="bad")["reason"] == "revision_approval_required"
    stopped = flow.decline()
    assert stopped["status"] == "declined" and stopped["calls"] == 1
    assert approve(flow, review)["status"] == "blocked"
    _, _, next_report = pending(cfg)
    assert next_report["comparable"]["counts"]["declined"] == 1
    assert next_report["comparable"]["resolved_attempts"] == 4
    assert next_report["comparable"]["support_score"] == info["comparable"]["support_score"]


def test_prior_positive_evidence_does_not_bypass_stale_input_gate(cfg):
    for _ in range(4):
        seed(cfg, DOC)
    flow, review, info = pending(cfg, DOC)
    assert info["assessment"]["status"] == "supported"
    (cfg.workspace / "documents/guide.md").write_text("replacement", encoding="utf-8")
    stopped = approve(flow, review)
    assert stopped["reason"] == "artifact_changed" and stopped["calls"] == 1


def test_mutating_suggestion_does_not_modify_dispatch_or_storage(cfg):
    flow, review, info = pending(cfg, CODE)
    info["assessment"].update(advisory_strategy="invented", execution_authorized=True)
    info["subject"]["capability"] = "something_else"
    result = approve(flow, review)
    assert result["verified"]
    recorded = flow.reasoner.latest()
    assert recorded["subject"]["capability"] == CODE[1]
    assert "invented" not in json.dumps(recorded) and not recorded["execution_authorized"]


@pytest.mark.parametrize("task,reason", [(TIE, "no_grounded_strategy"), (SCOPE, "unconfirmed_cause"),
                                         (MODULE, "no_grounded_strategy")])
def test_ties_manual_sources_and_unknown_causes_stay_unresolved(cfg, task, reason):
    for _ in range(4):
        seed(cfg, DOC if task != MODULE else CODE)
    if task == MODULE:
        (cfg.workspace / "sources/intake.py").write_text("bad = [1", encoding="utf-8")
    flow = ReasoningFlow(cfg)
    result = start(flow, task)
    assert not result["verified"] and result["calls"] == 1
    report = flow.reasoner.latest()
    assert reason in report["assessment"]["reasons"]
    assert not report["assessment"]["advisory_strategy"] and not report["comparable"]["resolved_attempts"]
    if task == SCOPE:
        assert not report["paths"]["diagnosis"]
    if task == MODULE:
        assert report["related"][0]["relation"] == "related_capability"


def test_verified_prefix_never_useful_as_full_proof(cfg):
    for _ in range(4):
        seed(cfg, DOC)
    flow = ReasoningFlow(cfg, max_replans=1)
    result = approve(flow, start(flow, DOC, TICKET))
    assert result["reason"] == "replan_limit"
    _, _, info = pending(cfg, DOC)
    counts = info["comparable"]["counts"]
    assert counts["verified"] == 4 and counts["failed"] == 0 and counts["inconclusive"] == 1
    assert info["assessment"]["reasons"] == ["incomplete_verification"]
    assert not info["assessment"]["advisory_strategy"]


def test_hidden_older_failure_overrides_top_five_successes(cfg):
    flow = ReasoningFlow(cfg)
    failed = start(flow, MODULE, faults=2)
    assert failed["reason"] == "retry_budget_exhausted"
    for _ in range(6):
        last = start(ReasoningFlow(cfg), MODULE, faults=1)
    uid, = last["graph"]["incident_ids"]
    assert all(item["outcome"] == "verified_retry" for item in flow.graph.similar(uid))
    report = flow.reasoner.explain(uid)
    compare = report["comparable"]
    assert compare["counts"]["failed"] == 1 and compare["counts"]["verified"] == 5
    assert compare["resolved_attempts"] == 6 and compare["verified_fraction"] == pytest.approx(5/6)
    assert compare["examples"]["failed"][0]["failure_evidence"]["id"] == failed["graph"]["incident_ids"][1]
    assert report["assessment"]["reasons"] == ["mixed_outcomes", "weak_support"]
    budget = flow.reasoner.explain(failed["graph"]["incident_ids"][1])
    assert "outside_tool_scope" in budget["assessment"]["reasons"]


def test_retry_condition_mismatch_and_negative_history(cfg):
    flow = GraphRecoveryFlow(cfg)
    start(flow, MODULE, faults=2)
    _, _, first = pending(cfg)
    assert first["comparable"]["workflows"] == 0
    start(ReasoningFlow(cfg), MODULE, faults=1)
    reader = GraphReasoner(cfg)
    busy = reader.latest(code="TEMPORARY_EXECUTION")
    assert busy["comparable"]["counts"]["failed"] == 1
    assert "negative_history" in busy["assessment"]["reasons"]
    with reader.graph._connect() as db:
        base = reader.graph._get(db, busy["subject"]["id"])
    for condition in ("read_timeout", "unspecified"):
        changed = insert(cfg, base, condition=condition, facts=(("io_condition", condition),))
        res = reader.explain(changed.id)
        assert res["comparable"]["resolved_attempts"] == 0
        if condition == "unspecified":
            assert "unknown_condition" in res["assessment"]["reasons"]


@pytest.mark.parametrize("changes", [
    {"contract": identifier("next")}, {"version": 2}, {"category": "other"}, {"origin": "supervisor"},
    {"code": "OTHER_FAILURE", "facts": ()}, {"diagnosis": "insufficient_evidence", "cause": None,
                                            "mechanism": None},
])
def test_incompatible_history_does_not_inflate_score(cfg, changes):
    case = seed(cfg)
    insert(cfg, case, outcome="stopped", attempted=False, verification=None, **changes)
    _, _, info = pending(cfg)
    assert info["comparable"]["workflows"] == 1
    assert not info["related"] and info["window"]["conflicting_workflows"] == 0


@pytest.mark.parametrize("change", [
    {"diagnosis": "conflicting_evidence", "cause": None, "mechanism": None},
    {"diagnosis": "confounded", "cause": None, "mechanism": None},
    {"cause": "different_cause"}, {"mechanism": "different_mechanism"},
])
def test_competing_diagnosis_blocks_even_strong_history(cfg, change):
    case = seed(cfg)
    for _ in range(3):
        seed(cfg)
    insert(cfg, case, verification=None, attempted=False, outcome="stopped", strategy=None, **change)
    _, _, info = pending(cfg)
    assert info["comparable"]["counts"]["verified"] == 4
    assert info["window"]["conflicting_workflows"] == 1
    assert info["assessment"]["reasons"] == ["incompatible_diagnoses"]
    assert info["related"][0]["relation"] == "diagnostic_conflict"
    assert info["assessment"]["advisory_strategy"] is None


def test_failed_same_step_revision_requires_a_matching_later_failure(cfg):
    case = seed(cfg)
    graph = GraphReasoner(cfg).graph
    earlier = replace(case, workflow=identifier("w"), verification=None, outcome="unverified")
    later = replace(earlier, position=1, segment=1, references=("#/records/1/events/0",),
                    attempted=False, strategy=None, outcome="stopped")
    graph._record((earlier, later))
    _, _, info = pending(cfg)
    assert info["comparable"]["counts"]["failed"] == 1
    assert "mixed_outcomes" in info["assessment"]["reasons"]
    assert info["comparable"]["examples"]["failed"][0]["failure_evidence"]["id"] == later.id


def test_multiple_records_in_workflow_are_not_independent_trials(cfg):
    base = seed(cfg)
    first = replace(base, workflow=identifier("same"))
    graph = GraphReasoner(cfg).graph
    graph._record((first, replace(first, position=1, step="task_2:route_ticket")))
    _, _, item = pending(cfg)
    stats = item["comparable"]
    assert (stats["incidents"], stats["workflows"], stats["resolved_attempts"]) == (3, 2, 2)


def test_adapter_extension_uses_shared_mechanism_without_new_authority(cfg):
    base = seed(cfg)
    insert(cfg, base, domain="inventory", capability="lookup_part", contract=identifier("external"),
           step="task_1:lookup_part", code="PART_UNKNOWN", cause="part_key_mismatch", facts=(),
           outcome="stopped", verification=None, attempted=False, strategy=None)
    _, _, item = pending(cfg)
    group, = item["related"]
    assert group["context"]["domain"] == "inventory" and group["relation"] == "cross_domain"
    assert item["comparable"]["resolved_attempts"] == 1
    assert not item["assessment"]["advisory_strategy"]


@pytest.mark.parametrize("sql", [
    "UPDATE cases SET code='unrelated'", "UPDATE cases SET body='{}'",
    "UPDATE cases SET position=18", "UPDATE workflows SET digest='bad'",
    "DELETE FROM edges WHERE relation='verified_by'", "UPDATE nodes SET label='altered'",
    "DELETE FROM cases", "PRAGMA user_version=88",
])
def test_damaged_history_fails_closed_and_cannot_redispatch(cfg, sql):
    seed(cfg)
    reader = GraphReasoner(cfg)
    with closing(sqlite3.connect(reader.graph.path)) as db, db:
        db.execute(sql)
    flow, review, info = pending(cfg)
    assert info["status"] == "unavailable" and not info["execution_authorized"]
    assert info["assessment"]["reasons"] == ["history_unavailable"]
    assert review["calls"] == 1
    result = approve(flow, review)
    assert result["verified"] and result["calls"] == 2


@pytest.mark.parametrize("limit", ["_MAX_WORKFLOWS", "_MAX_INCIDENTS", "_MAX_GROUPS"])
def test_resource_cutoff_never_silently_samples_history(cfg, monkeypatch, limit):
    seed(cfg)
    seed(cfg, DATA)
    monkeypatch.setattr(reasoning, limit, 1)
    flow, review, info = pending(cfg)
    assert info["status"] == "unavailable" and not info["assessment"]["advisory_strategy"]
    assert review["calls"] == flow.decline()["calls"] == 1


def test_current_workflow_excludes_other_workspaces(cfg, tmp_path):
    seed(cfg)
    elsewhere = fixtures(tmp_path / "elsewhere")
    assert GraphReasoner(elsewhere).latest()["status"] == "no_matching_incident"
    assert pending(elsewhere)[2]["comparable"]["workflows"] == 0


def test_graph_inactive_on_healthy_or_denied_request(cfg):
    clean = ReasoningFlow(cfg)
    assert start(clean, MODULE)["graph"]["status"] == "no_incidents"
    plan = plan_for(clean.service, (DOC,))["plan"]
    denied = ReasoningFlow(cfg).start(plan, objective=plan["objective"])
    assert denied["status"] == "blocked" and not clean.graph.path.exists()


def test_redaction_including_cross_domain_witnesses(cfg):
    seed(cfg, DATA)
    seed(cfg, TICKET)
    _, _, info = pending(cfg)
    raw = json.dumps(info)
    for private in ("customers.csv", "item_return", "Q-8", "purchased", "Care", "item-return",
                    "approval_scope", "review_sha256", "Train a classifier", str(cfg.workspace)):
        assert private not in raw


@pytest.mark.parametrize("no,yes", [(0, 0), (1, 0), (1, 1), (2, 3), (18, 20), (0, 400)])
def test_support_bounds(no, yes):
    if no + yes == 0:
        assert support(yes, no) is None
    else:
        assert 0 <= support(yes, no) <= yes/(no+yes)
        assert support(yes, no) <= support(yes+1, no)
        assert support(yes, no) >= support(yes, no+1)


@pytest.mark.parametrize("wrong", [-1, True, None, 1.0, "3"])
def test_bad_trial_counts_rejected(wrong):
    with pytest.raises(ValueError):
        support(wrong, 1)


def test_inconsistent_workflow_cannot_receive_partial_credit():
    group = Comparison()
    group.add_workflow([("verified", dict(id=1)), ("failed", dict(id=2))])
    assert group.report()["counts"]["conflict"] == 1
    assert group.report()["resolved_attempts"] == 0
    assert group.report()["examples"]["conflict"] == [dict(id=2), dict(id=1)]


@pytest.mark.parametrize("enable,accept", [(False, True), (True, True), (True, False)])
def test_graph_cli_is_opt_in_and_approval_remains_separate(cfg, tmp_path, monkeypatch, capsys,
                                                          enable, accept):
    for _ in range(4):
        seed(cfg)
    preview = plan_for(GraphRecoveryFlow(cfg).service, (TICKET,))
    saved = tmp_path / "plan.json"
    saved.write_text(json.dumps(preview["plan"]), encoding="utf-8")

    def respond(prompt):
        pending_review = json.loads(capsys.readouterr().out)
        graph = pending_review["graph"]
        assert ("reasoning" in graph) == enable
        if enable:
            assert graph["reasoning"]["assessment"]["status"] == "supported"
        assert pending_review["review"]["change"]["new"] == "item_return"
        return pending_review["review_sha256"] if accept else ""

    monkeypatch.setattr("builtins.input", respond)
    cmd = ["run", preview["plan"]["objective"], "--plan-file", str(saved),
           "--expected-sha256", preview["plan_sha256"], "--execute"]
    if enable:
        cmd.append("--reasoning")
    assert run_cli(cmd) == (0 if accept else 2)
    result = json.loads(capsys.readouterr().out)
    assert result["verified"] is accept and result["calls"] == 1 + int(accept)
    assert result["graph"]["status"] == "recorded"


def test_cli_explain_and_latest_match(cfg, tmp_path, capsys):
    case = seed(cfg, CODE)
    seed(cfg, TICKET)
    json_path = tmp_path / "view.json"
    html_path = tmp_path / "view.html"
    args = ["latest", "--domain", case.domain, "--code", case.code, "--output", str(json_path),
            "--html", str(html_path)]
    assert main(args) == 0
    output = json.loads(capsys.readouterr().out)
    assert output["subject"]["id"] == case.id
    assert output == json.loads(json_path.read_text(encoding="utf-8"))
    assert case.id in html_path.read_text(encoding="utf-8")
    assert main(["explain", case.id]) == 0
    assert output == json.loads(capsys.readouterr().out)
    with pytest.raises(SystemExit):
        main(args)
    assert output == json.loads(json_path.read_text(encoding="utf-8"))


def test_empty_history_no_write(cfg, tmp_path, capsys):
    dst = tmp_path / "unused.json"
    assert main(["latest", "--output", str(dst)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "no_matching_incident"
    assert not dst.exists() and not GraphReasoner(cfg).graph.path.exists()


@pytest.mark.parametrize("args", [["latest", "--domain", "../data"], ["latest", "--code", "1 OR 1=1"],
                                  ["explain", "not-an-id"], ["explain", "a"*64]])
def test_cli_invalid_selection_rejected(cfg, args):
    with pytest.raises(SystemExit) as err:
        main(args)
    assert err.value.code == 2


@pytest.mark.parametrize("flag,name", [("--html", "inside.html"), ("--output", "inside.json")])
def test_export_cannot_write_to_workspace(cfg, flag, name):
    seed(cfg)
    path = cfg.workspace / name
    with pytest.raises(SystemExit):
        main(["latest", flag, str(path)])
    assert not path.exists()


def test_offline_report_includes_one_witness_for_unfavorable_outcomes(cfg, tmp_path):
    report = exercise(tmp_path / "demo")
    assert report["summary"]["workflows"] == 32 and report["summary"]["cases"] == 36
    assert not report["ollama"] and report["fixture_approvals"] and report["simulated_busy_reads"]
    assert len(report["examples"]) == 11 and not GraphReasoner(cfg).graph.path.exists()
    path = tmp_path / "review.html"
    items = [(e["title"], e["report"]) for e in report["examples"]]
    items[0] = ('<script>bad()</script>', items[0][1])
    save_view(path, cfg.workspace, items, demo=True)
    html = path.read_text(encoding="utf-8")
    assert "<script" not in html and "&lt;script&gt;" in html and "https://" not in html
    assert "default-src 'none'" in html
    assert "retry budget exhausted" in html and "Shared mechanism across incidents" in html
    assert "Support withheld" in html and "History supports review" in html
    anchors = set(re.findall('href="#([^"]+)"', html))
    destinations = set(re.findall('id="([^"]+)"', html))
    assert anchors == destinations and len(destinations) == 12
    with pytest.raises(FileExistsError):
        save_view(path, cfg.workspace, items, demo=True)


def test_failed_storage_never_hides_preview_or_creates_false_success(cfg):
    graph = GraphReasoner(cfg).graph
    graph.path.write_bytes(b"unusable")
    flow, review, report = pending(cfg)
    assert report["assessment"]["status"] == "withheld"
    assert report["status"] == "unavailable" and review["calls"] == 1
    outcome = flow.decline()
    assert not outcome["verified"] and outcome["graph"]["status"] == "unavailable"
    assert graph.path.read_bytes() == b"unusable"


def test_reasoning_layer_failure_does_not_stop_existing_recording(cfg, monkeypatch):
    def unavailable(self, case):
        raise sqlite3.DatabaseError("must not leak internal data")

    monkeypatch.setattr(GraphReasoner, "_pending", unavailable)
    flow, review, info = pending(cfg)
    assert "must not leak" not in json.dumps(info) and info["status"] == "unavailable"
    result = approve(flow, review)
    assert result["verified"] and result["calls"] == 2 and result["graph"]["status"] == "recorded"
    assert flow.graph.summary()["cases"] == 1


def test_graph_reports_do_not_enable_execution_on_their_own(cfg):
    info = pending(cfg)[2]
    assert GraphReasoner(cfg).graph.summary()["workflows"] == 0
    with pytest.raises(ValueError):
        GraphReasoner(cfg).explain(info)
    flow = ReasoningFlow(cfg)
    result = flow.start(info, objective="not approved")
    assert result["status"] == "blocked" and not result["execution_authorized"]
    assert not flow.graph.path.exists()
