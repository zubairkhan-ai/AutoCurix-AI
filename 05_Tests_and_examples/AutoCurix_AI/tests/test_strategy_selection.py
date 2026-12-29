"""Selection recommendations must be reproducible, scoped and powerless to execute."""
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from itertools import permutations
import json
import sqlite3

import pytest

from PhoenixAI_6F_6I_Demo import CASES, CODE, DATA, DOC, MODULE, TICKET, TIE, SCOPE, FIX
from PhoenixAI_7C_Demo import begin, fixtures, review, plan_for, inject_busy
from PhoenixAI_8B_Demo import exercise
from phoenix import strategy_policy as policy
from phoenix import strategy_selection as selection
from phoenix.causal_evidence import CausalFlow
from phoenix.coordination import RunBudget
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import GraphRecoveryFlow
from phoenix.failure_ontology import observe
from phoenix.graph_consolidation import ConsolidatedFlow
from phoenix.strategy_selection_cli import main
from phoenix.strategy_selection import StrategyFlow
from phoenix.strategy_view import render

SAMPLES = CASES[:4]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    config = fixtures(tmp_path / "practice")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(config.workspace))
    return config


def start(cfg, *tasks, **kwargs):
    return begin(cfg, tasks or [TICKET], flow_type=StrategyFlow, **kwargs)


def advice(result):
    report = result["strategy_selection"]
    assert report["execution_authorized"] is False
    assert report["workflow_verified"] is result["verified"] and report["calls"] == result["calls"]
    decision = report["advice"]
    assert decision["execution_authorized"] is False
    assert (decision["recommendation"] is not None) == (decision["route"] == "review_correction")
    return decision


def seed(cfg, sample=CASES[3], *, repeats=4, vary=True):
    for n in range(repeats):
        tasks = sample.actions + ((MODULE,) if vary and n == repeats - 1 else ())
        flow, pending = begin(cfg, tasks, flow_type=CausalFlow)
        assert review(flow, pending, sample.changes[0])["verified"]


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda sample: sample.name)
def test_from_no_history_to_corroborated_advice(cfg, sample):
    for n in range(5):
        tasks = sample.actions + ((MODULE,) if n == 3 else ())
        flow, current = start(cfg, *tasks)
        d = advice(current)
        assert d["domain"] == sample.name and d["code"] == sample.failure
        assert d["step"] == current["review"]["change"]["step_id"]
        assert d["history"]["current_verified"] == n
        assert d["history"]["matching_verified"] == (n if n < 3 else 0 if n == 3 else 3)
        assert d["local"]["field"] == sample.changes[0][0]
        assert d["local"]["proof_required"] == current["review"]["expected_proof"]
        assert d["local"]["required_calls"] == len(tasks)
        assert d["local"]["blocked_steps"] == len(tasks) - 1
        assert d["local"]["review_checks"]
        assert (d["route"] == "review_correction") == (n == 4)
        if n == 4:
            assert d["recommendation"]["option"] == current["review"]["option"]
            assert d["recommendation"]["separate_approval_required"] is True
            assert d["history"]["verified_contexts"] == 2
            assert d["history"]["support_score"] >= .50
        else:
            assert d["route"] == "inspect_candidate"
        final = review(flow, current, sample.changes[0])
        assert final["verified"] and final["calls"] == len(tasks) + 1
        assert advice(final)["route"] == "complete"
        assert final["strategy_selection"]["reviews"] == [d]
        assert final["strategy_selection"]["outcomes"][0]["verdict"] == "local_effect"


@pytest.mark.parametrize("capability,verb", [
    ("train_regressor", "Train a regression model on"),
    ("preprocess_dataset", "Preprocess dataset"),
    ("automl_search", "Run AutoML search on")])
def test_additional_tabular_contracts(cfg, capability, verb):
    task = (verb + " customers.csv with target PURCHASED", capability,
            dict(file_name="customers.csv", target="PURCHASED"))
    flow, pending = start(cfg, task)
    d = advice(pending)
    assert d["local"]["check"] == "exact_target_present"
    assert d["capability"] == capability and d["local"]["review_checks"] == ["confirm_intended_target"]
    assert flow.decline()["calls"] == 1


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda sample: sample.name)
def test_repeated_observations_are_not_diversity(cfg, sample):
    seed(cfg, sample, vary=False)
    flow, pending = start(cfg, *sample.actions)
    d = advice(pending)
    assert d["history"]["current_verified"] == 4 and d["history"]["verified_contexts"] == 1
    assert d["reason"] == "limited_context_diversity"
    assert advice(flow.decline())["reason"] == "review_declined"


def test_no_cross_domain_or_capability_shortcut(cfg):
    seed(cfg)
    for task in [DATA, CODE, DOC]:
        _, current = start(cfg, task)
        d = advice(current)
        assert d["reason"] == "no_matching_history" and d["history"]["current_verified"] == 0


def test_new_downstream_context_gets_no_endorsement(cfg):
    seed(cfg)
    _, result = start(cfg, TICKET, DATA)
    d = advice(result)
    assert d["history"]["quality"] == "corroborated" and d["history"]["matching_verified"] == 0
    assert d["route"] == "check_context" and "review_dependent_steps" in d["local"]["review_checks"]


def test_different_facts_require_review_without_reusing_values(cfg):
    seed(cfg)
    path = cfg.workspace / "business/routing.json"
    policy_data = json.loads(path.read_text(encoding="utf-8"))
    policy_data["other"] = {"queue": "B", "response_hours": 1}
    path.write_text(json.dumps(policy_data), encoding="utf-8")
    flow, result = start(cfg)
    assert advice(result)["reason"] == "unseen_evidence_context"
    assert review(flow, result, FIX[1])["verified"]
    _, again = start(cfg)
    assert advice(again)["history"]["matching_verified"] == 1
    assert advice(again)["route"] == "review_correction"


def test_current_literals_come_from_local_input(cfg):
    seed(cfg)
    path = cfg.workspace / "business/routing.json"
    path.write_text('{"new_label":{"queue":"Other","response_hours":1}}', encoding="utf-8")
    task = ("Route ticket P-2 with category new-label", "route_ticket",
            {"ticket": "P-2", "category": "new-label"})
    flow, current = start(cfg, task)
    assert advice(current)["route"] == "review_correction"
    assert current["review"]["change"]["new"] == "new_label"
    assert "new_label" not in json.dumps(current["strategy_selection"])
    assert review(flow, current, ("category", "new_label"))["verified"]


def test_narrow_window_loses_support(cfg):
    seed(cfg)
    _, result = start(cfg, window=2)
    assert advice(result)["reason"] == "insufficient_history"
    assert advice(result)["history"]["current_verified"] == 2


def test_earlier_partial_recovery_vetoes_recent_support(cfg):
    flow, current = start(cfg, DOC, TICKET)
    assert review(flow, current, FIX[0])["reason"] == "replan_limit"
    seed(cfg, CASES[2])
    _, result = start(cfg, DOC, window=4)
    d = advice(result)
    assert d["history"]["current_verified"] == 4 and d["history"]["retained_inconclusive"] == 1
    assert d["route"] == "investigate_history" and d["recommendation"] is None


@pytest.mark.parametrize("ordering", [False, True])
def test_tradeoff_is_not_settled_by_good_history_or_ordinal(cfg, ordering):
    seed(cfg, CASES[2])
    lines = ["return  window", "return   window", "return   window"]
    if ordering:
        lines.reverse()
    (cfg.workspace / "documents/guide.md").write_text("\n".join(lines), encoding="utf-8")
    flow, current = start(cfg, DOC)
    d = advice(current)
    assert d["history"]["quality"] == "corroborated" and d["history"]["matching_verified"] == 3
    assert d["reason"] == "option_tradeoff"
    assert d["route"] == "clarify_choice"
    assert len(d["local"]["candidates"]) == 2 and current["calls"] == 1
    assert flow.decline()["status"] == "declined"


def test_unique_dominant_candidate_across_multiple_phrases(cfg):
    seed(cfg, CASES[2])
    flow, current = start(cfg, DOC)
    d = advice(current)
    assert len(d["local"]["candidates"]) == 2
    assert d["recommendation"]["option"] == 2
    assert review(flow, current, FIX[0])["audit"]["status"] == "passed"


@pytest.mark.parametrize("task,route", [(SCOPE, "collect_evidence"), (TIE, "clarify_choice")])
def test_no_revival_of_absent_or_tied_candidate(cfg, task, route):
    seed(cfg, CASES[2])
    _, result = start(cfg, task)
    assert result["status"] == "stopped" and result["calls"] == 1
    assert advice(result)["route"] == route and not result["strategy_selection"]["reviews"]


def test_manual_source_not_an_edit(cfg):
    path = cfg.workspace / "sources/intake.py"
    path.write_text("result = [1, 2", encoding="utf-8")
    _, result = start(cfg, MODULE)
    assert advice(result)["route"] == "manual_source_review"
    assert result["calls"] == 1 and path.read_text(encoding="utf-8") == "result = [1, 2"


@pytest.mark.parametrize("limit", (0, 1, 2, 3))
def test_four_domain_lineage_and_proof_reuse(cfg, limit):
    flow, current = start(cfg, *CASES[4].actions, limit=limit)
    previous = []
    for change in FIX[:limit]:
        d = advice(current)
        assert d["revision"] == len(previous) + 1
        assert d["step"].startswith(f"task_{len(previous)+2}:")
        assert d["local"]["blocked_steps"] == 2-len(previous)
        previous.append(d)
        current = review(flow, current, change)
    assert current["verified"] == (limit == 3)
    assert current["strategy_selection"]["reviews"] == previous
    assert current["calls"] == (7 if limit == 3 else 2+limit*2)
    if limit == 3:
        assert advice(current)["route"] == "complete" and current["audit"]["reused"] == 3
        assert [r["id"] for r in current["strategy_selection"]["outcomes"]] == [
            d["incident_id"] for d in previous]
    else:
        assert advice(current)["reason"] == "replan_limit"


@pytest.mark.parametrize("flow_type", (GraphRecoveryFlow, ConsolidatedFlow, CausalFlow))
def test_earlier_flows_unchanged(cfg, flow_type):
    flow, pending = begin(cfg, [TICKET], flow_type=flow_type)
    assert "strategy_selection" not in pending
    final = review(flow, pending, FIX[1])
    assert "strategy_selection" not in final and final["verified"] and final["calls"] == 2


def test_no_new_dispatch_or_ticket_side_effect(cfg, monkeypatch):
    flow = StrategyFlow(cfg, max_replans=3, use_memory=True)
    registry = flow.service.executor.validator.registry
    invoke = registry.invoke
    calls = []

    def tracked(name, args, **kwargs):
        calls.append(name)
        return invoke(name, args, **kwargs)

    monkeypatch.setattr(registry, "invoke", tracked)
    preview = plan_for(flow.service, CASES[4].actions)
    approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
    current = flow.start(preview["plan"], objective=preview["plan"]["objective"], approval=approval)
    for change in FIX:
        current = review(flow, current, change)
    assert calls == ["inspect_module", "search_document", "search_document", "route_ticket",
                     "route_ticket", "train_classifier", "train_classifier"]
    assert current["audit"]["calls"] == 7
    assert current["runs"][2]["steps"][0]["outcome"]["result"]["dispatched"] is False


def test_forged_approval_and_detached_report_do_not_authorize(cfg):
    seed(cfg)
    flow, pending = start(cfg)
    d = advice(pending)
    original = deepcopy(d)
    d["recommendation"]["action"] = "other"
    d["local"]["candidates"][0]["option"] = 123
    pending["strategy_selection"]["reviews"].clear()
    pending["review"]["change"]["new"] = "tampered"
    for wrong in (None, d["history"]["group_id"], d["incident_id"], d["history"]["snapshot_sha256"]):
        refused = flow.resume(reviewed_sha256=wrong)
        assert refused["status"] == "blocked" and "strategy_selection" not in refused
    final = flow.resume(reviewed_sha256=pending["review_sha256"])
    assert final["verified"] and final["calls"] == 2
    assert final["strategy_selection"]["reviews"] == [original]
    assert flow.resume(reviewed_sha256=pending["review_sha256"])["status"] == "blocked"


def test_declined_supported_action_is_final(cfg):
    seed(cfg)
    flow, pending = start(cfg)
    assert advice(pending)["recommendation"]
    declined = flow.decline()
    assert declined["calls"] == 1 and advice(declined)["recommendation"] is None
    assert flow.resume(reviewed_sha256=pending["review_sha256"])["status"] == "blocked"


@pytest.mark.parametrize("sample,path", [(CASES[0], "datasets/customers.csv"),
                                         (CASES[2], "documents/guide.md"),
                                         (CASES[3], "business/routing.json")])
def test_change_after_selection_prevents_dispatch(cfg, sample, path):
    seed(cfg, sample)
    flow, current = start(cfg, *sample.actions)
    assert advice(current)["recommendation"]
    resource = cfg.workspace / path
    resource.write_bytes(resource.read_bytes() + b"\n")
    final = review(flow, current, sample.changes[0])
    assert final["reason"] == "artifact_changed" and final["calls"] == 1
    assert advice(final)["reason"] == "resource_changed" and not final["verified"]


def test_changed_input_during_assessment_withholds_advice(cfg, monkeypatch):
    seed(cfg)
    original = policy.history

    def race(*args):
        answer = original(*args)
        path = cfg.workspace / "business/routing.json"
        path.write_bytes(path.read_bytes() + b"\n")
        return answer

    monkeypatch.setattr(policy, "history", race)
    flow, pending = start(cfg)
    assert advice(pending)["reason"] == "resource_changed"
    assert review(flow, pending, FIX[1])["calls"] == 1


def test_no_approval_and_repeated_start(cfg):
    flow = StrategyFlow(cfg)
    preview = plan_for(flow.service, [TICKET])
    for _ in range(2):
        result = flow.start(preview["plan"], objective=preview["plan"]["objective"])
        assert result["status"] == "blocked" and not flow.graph.path.exists()
        assert not result.get("strategy_selection", {}).get("advice", {}).get("recommendation")


@pytest.mark.parametrize("limit", (1, 2))
def test_no_extra_calls_from_advisor(cfg, limit):
    flow, current = start(cfg, budget=RunBudget(limit, 60))
    if limit == 1:
        assert current["calls"] == 1 and advice(current)["reason"] == "call_budget_exceeded"
    else:
        assert "no_spare_calls" in advice(current)["local"]["review_checks"]
        assert review(flow, current, FIX[1])["calls"] == 2


@pytest.mark.parametrize("faults", [0, 1, 2])
def test_retry_budget_stays_separate(cfg, faults):
    _, final = start(cfg, MODULE, faults=faults)
    d = advice(final)
    assert final["calls"] == 1 + min(1, faults)
    assert final["verified"] is (faults < 2)
    assert d["route"] == ("complete" if faults < 2 else "stop")
    assert not final["strategy_selection"]["reviews"]
    if not faults:
        assert not final["strategy_selection"]["outcomes"]


@pytest.mark.parametrize("mixed", [False, True])
def test_no_retry_permission_and_prior_conflict(cfg, mixed):
    if mixed:
        for n in (1, 2):
            start(cfg, MODULE, faults=n)
    flow = StrategyFlow(cfg)
    inject_busy(flow.service, 1)
    preview = plan_for(flow.service, [MODULE])
    result = flow.start(preview["plan"], objective=preview["plan"]["objective"],
                        approval=ExecutionApproval(preview["plan_sha256"]))
    d = advice(result)
    assert d["route"] == ("investigate_history" if mixed else "check_resource")
    assert result["calls"] == 1 and result["retries"] == 0
    assert d["history"]["current_resolved"] == (2 if mixed else 0)


def test_retry_then_revision_has_no_endorsement(cfg):
    seed(cfg)
    flow, current = start(cfg, TICKET, faults=1)
    assert advice(current)["reason"] == "competing_attempts"
    assert review(flow, current, FIX[1])["causal_evidence"]["counts"]["association_only"] == 1


@pytest.mark.parametrize("first,second,expected", [
    ((1, 1, 1), (1, 2, 1), True), ((1, 1, 2), (1, 1, 1), True),
    ((1, 1, 1), (2, 1, 1), True), ((1, 1, 1), (1, 1, 1), False),
    ((1, 1, 1), (1, 2, 2), False), ((1, 2, 2), (1, 1, 1), False),
    ((2, 1, 3), (1, 2, 2), False), ((1, 1, 1), (2, 2, 2), False)])
def test_multi_objective_comparison_order_invariant(first, second, expected):
    options = [dict(option=i, required_calls=c, edit_distance=d, supporting_lines=n)
               for i, (c, d, n) in enumerate((first, second), 1)]
    for ordered in permutations(options):
        assert policy.dominant(ordered, 1) is expected


@pytest.mark.parametrize("reason", ("negative_history", "incompatible_diagnoses", "uncertain_diagnosis",
                                     "mixed_outcomes", "incomplete_verification"))
def test_any_veto_precedes_option_scoring(cfg, reason):
    seed(cfg)
    _, current = start(cfg)
    d = advice(current)
    assert d["recommendation"]
    past = dict(d["history"], reasons=[reason])
    answer = policy.choose(d["local"], past)
    assert not answer["recommendation"] and answer["route"] == "investigate_history"


def test_invalid_graph_cannot_approve_or_interrupt_workflow(cfg):
    seed(cfg)
    graph = StrategyFlow(cfg).graph
    with closing(sqlite3.connect(graph.path)) as db, db:
        db.execute("UPDATE nodes SET label='do_not_expose'")
    flow, current = start(cfg)
    assert advice(current)["route"] == "no_advice"
    assert advice(current)["reason"] == "history_unavailable"
    assert "do_not_expose" not in json.dumps(current["strategy_selection"])
    assert current["calls"] == 1 and current["status"] == "review_required"
    assert flow.decline()["calls"] == 1


def test_changed_graph_snapshot_cannot_cast_a_late_vote(cfg, monkeypatch):
    seed(cfg)
    read = policy.snapshot

    def raced(graph):
        flow, pending = begin(cfg, [TICKET], flow_type=GraphRecoveryFlow)
        assert flow.decline()["status"] == "declined"
        return read(graph)

    monkeypatch.setattr(policy, "snapshot", raced)
    flow, pending = start(cfg)
    assert advice(pending)["reason"] == "history_changed" and pending["calls"] == 1
    assert review(flow, pending, FIX[1])["verified"]


def test_decision_freezes_history_and_current_run_cannot_vote_for_itself(cfg):
    seed(cfg, repeats=3)
    flow, current = start(cfg)
    before = deepcopy(advice(current))
    assert before["history"]["current_verified"] == 3
    seed(cfg, repeats=1)
    final = review(flow, current, FIX[1])
    assert final["strategy_selection"]["reviews"] == [before]
    assert not before["recommendation"]
    _, next_case = start(cfg)
    assert advice(next_case)["history"]["current_verified"] == 5


@pytest.mark.parametrize("stage", ("snapshot", "comparison", "reconstruction", "selection", "probe",
                                    "catalog", "report", "expired", "approval_scope", "ranking"))
def test_advisor_faults_never_retry_or_change_the_original_proposal(cfg, stage, monkeypatch):
    seed(cfg)

    def fail(*a, **kw):
        raise RuntimeError("private observer error")

    if stage in ("snapshot", "comparison", "reconstruction", "selection"):
        name = {"snapshot": "snapshot", "comparison": "_support", "reconstruction": "_remaining",
                "selection": "choose"}[stage]
        monkeypatch.setattr(policy, name, fail)
    elif stage == "probe":
        monkeypatch.setattr(policy, "PROBES", {})
    elif stage == "catalog":
        monkeypatch.setattr(policy, "_REVIEW", {})
    elif stage == "report":
        monkeypatch.setattr(selection, "observe", fail)
    else:
        original = policy._binding

        def broken(flow, case, review):
            if stage == "approval_scope":
                review["expected_proof"] = "unrelated"
            elif stage == "ranking":
                monkeypatch.setitem(flow._rankings[-1]["options"][0], "edit_distance", 300)
            else:
                monkeypatch.setattr(flow, "_available", fail)
            return original(flow, case, review)
        monkeypatch.setattr(policy, "_binding", broken)

    flow, pending = start(cfg)
    assert pending["status"] == "review_required" and pending["calls"] == 1
    assert advice(pending)["route"] == "no_advice"
    assert "private observer error" not in json.dumps(pending["strategy_selection"])
    monkeypatch.undo()
    final = flow.resume(reviewed_sha256=pending["review_sha256"])
    assert final["verified"] and final["calls"] == 2
    assert final["audit"]["status"] == "passed" and final["graph"]["status"] == "recorded"


@pytest.mark.parametrize("field", ["risk", "hits", "field", "contract", "calls", "pin", "key",
                                   "unapproved", "selection", "prior", "literal", "policy"])
def test_untrusted_evidence_does_not_produce_a_recommendation(cfg, field):
    flow, pending = start(cfg)
    evaluator = flow._flow
    case, = observe(evaluator, pending)
    review_data = pending["review"]
    ranking = evaluator._rankings[-1]
    option = ranking["options"][0]
    prior = pending["graph"]["consolidation"]
    if field == "risk":
        option["risk"] = "untrusted"
    elif field == "hits":
        option["supporting_lines"] = 99
    elif field == "field":
        ranking["field"] = "ticket"
    elif field == "contract":
        case = replace(case, contract="0"*64)
    elif field == "calls":
        option["required_calls"] += 1
    elif field == "pin":
        evaluator._pins.clear()
    elif field == "key":
        evaluator._observations.fingerprints.clear()
    elif field == "unapproved":
        evaluator._runs[0]["execution_authorized"] = False
    elif field == "selection":
        option["option"] = True
    elif field == "prior":
        prior["quality"] = "corroborated"
    elif field == "literal":
        review_data["change"]["new"] = "private"
    elif field == "policy":
        prior["policy"]["min_resolved_workflows"] = 0
    with pytest.raises((ValueError, KeyError)):
        policy.pending(flow, case, review_data, prior)


def test_unsupported_source_cannot_run(cfg, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    snippet = 'open("should_never_run", "w"'
    task = ("Check Python syntax of " + snippet, "check_python_syntax", {"source": snippet})
    flow, pending = start(cfg, task)
    assert advice(pending)["local"]["check"] == "static_parse_succeeds"
    assert review(flow, pending, ("source", snippet + ")"))["verified"]
    assert not (tmp_path / "should_never_run").exists()


def _command(cfg, tmp_path):
    preview = plan_for(StrategyFlow(cfg).service, [TICKET])
    plan = tmp_path / "saved plan.json"
    plan.write_text(json.dumps(preview["plan"]), encoding="utf-8")
    return [preview["plan"]["objective"], "--plan-file", str(plan), "--expected-sha256",
            preview["plan_sha256"], "--execute"]


@pytest.mark.parametrize("decision", ("accept", "empty", "wrong", "eof", "interrupt"))
def test_operator_decision_is_separate(cfg, tmp_path, capsys, monkeypatch, decision):
    seed(cfg)
    cmd = _command(cfg, tmp_path)
    raw, page = tmp_path / "result.json", tmp_path / "result.html"

    def answer(prompt):
        pending = json.loads(capsys.readouterr().out)
        assert pending["advice"]["recommendation"]["separate_approval_required"]
        if decision == "eof":
            raise EOFError
        if decision == "interrupt":
            raise KeyboardInterrupt
        return dict(accept=pending["review_sha256"], empty="", wrong=cmd[4])[decision]

    monkeypatch.setattr("builtins.input", answer)
    assert main(cmd + ["--report", str(raw), "--html", str(page)]) == (0 if decision == "accept" else 2)
    terminal = json.loads(capsys.readouterr().out)
    report = json.loads(raw.read_text(encoding="utf-8"))
    assert terminal["strategy_selection"] == report and report["calls"] == 1 + int(decision == "accept")
    assert report["advice"]["recommendation"] is None
    assert "item_return" not in json.dumps(report) and "review_sha256" not in page.read_text(encoding="utf-8")


@pytest.mark.parametrize("what", ["--execute", "--expected-sha256", "--plan-file", "invalid_hash",
                                  "retry_limit", "window", "max_replans", "abbreviation"])
def test_cli_invalid_authority_and_limits(cfg, tmp_path, what):
    cmd = _command(cfg, tmp_path)
    if what.startswith("--"):
        i = cmd.index(what)
        del cmd[i:i + (1 if what == "--execute" else 2)]
    elif what == "abbreviation":
        cmd[-1] = "--exe"
    elif what == "invalid_hash":
        cmd[4] = "0"*64
    else:
        cmd += {"retry_limit": ["--max-retries", "2"], "window": ["--window", "0"],
                "max_replans": ["--max-replans", "4"]}[what]
    if what == "invalid_hash":
        assert main(cmd) == 1
    else:
        with pytest.raises(SystemExit):
            main(cmd)
    assert not StrategyFlow(cfg).graph.path.exists()


@pytest.mark.parametrize("option", ("--report", "--html"))
@pytest.mark.parametrize("scenario", ("inside", "exists", "wrong_extension", "missing_parent"))
def test_unsafe_export_fails_before_first_call(cfg, tmp_path, option, scenario):
    path = tmp_path / ("tmp.json" if option == "--report" else "tmp.html")
    if scenario == "inside":
        path = cfg.workspace / path.name
    elif scenario == "exists":
        path.write_bytes(b"private")
    elif scenario == "missing_parent":
        path = tmp_path / "missing" / path.name
    else:
        path = path.with_suffix(".txt")
    with pytest.raises(SystemExit):
        main(_command(cfg, tmp_path) + [option, str(path)])
    assert not StrategyFlow(cfg).graph.path.exists()
    if scenario == "exists":
        assert path.read_bytes() == b"private"
    else:
        assert not path.exists()


def test_export_failure_does_not_repeat_action(cfg, tmp_path, capsys, monkeypatch):
    from phoenix import strategy_selection_cli

    def fail(*a):
        raise OSError("private")

    monkeypatch.setattr(strategy_selection_cli, "write", fail)
    monkeypatch.setattr("builtins.input", lambda prompt: json.loads(capsys.readouterr().out)["review_sha256"])
    with pytest.raises(SystemExit) as exc:
        main(_command(cfg, tmp_path) + ["--report", str(tmp_path / "case.json")])
    assert exc.value.code == 3
    data = json.loads(capsys.readouterr().out)["strategy_selection"]
    assert data["calls"] == 2 and data["workflow_verified"]
    assert StrategyFlow(cfg).graph.summary()["workflows"] == 1


def test_view_escapes_and_preserves_zeroes(cfg):
    flow, _ = start(cfg)
    final = flow.decline()["strategy_selection"]
    final["reviews"][0]["code"] = "<script>secret()</script>"
    html = render(final)
    assert "<script" not in html and "&lt;script&gt;" in html
    assert "Prior verified</small><b>0</b>" in html


def test_isolated_demo_and_reports(cfg, tmp_path):
    result = exercise(tmp_path / "demo")
    assert not StrategyFlow(cfg).graph.path.exists()
    assert result["recorded_workflows"] == 36
    assert len(result["examples"]) == 18
    html = render(result)
    assert html.count("<article ") == 18 and "<script" not in html and "default-src 'none'" in html
    for secret in ("customers.csv", "purchased", "total = sum", "item_return", "Q-8", "intake.py",
                   "return  window", "routing.json", "review_sha256", "plan_sha256", str(tmp_path)):
        assert secret not in html and secret not in json.dumps(result)


def test_original_strategy_command_is_independent():
    from phoenix import strategy_cli, strategy_selection_cli
    assert callable(strategy_cli.run_with_strategies)
    assert strategy_selection_cli.main is main
    assert strategy_cli is not strategy_selection_cli
