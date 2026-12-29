"""Integration checks for opt-in, local and historical causal evidence."""
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import json
import sqlite3

import pytest

from PhoenixAI_6F_6I_Demo import (CASES, CODE, DATA, DOC, FIX, MODULE, SCOPE, TICKET, TIE,
                                 fixtures, plan_for)
from PhoenixAI_7C_Demo import begin, review
from PhoenixAI_8A_Demo import exercise
from phoenix import causal_evidence as causal
from phoenix import causal_checks as pairs
from phoenix.causal_cli import main
from phoenix.causal_evidence import CausalFlow, CausalHistory
from phoenix.causal_view import render
from phoenix.failure_ontology import observe
from phoenix.graph_consolidation import ConsolidatedFlow
from phoenix.graph_store import FailureGraph
from phoenix.graph_reasoning import ReasoningFlow
from phoenix.execution import ExecutionApproval


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    cfg = fixtures(tmp_path / "active")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(cfg.workspace))
    return cfg


def start(cfg, *actions, **kwargs):
    return begin(cfg, actions, flow_type=CausalFlow, **kwargs)


def execute(cfg, sample=CASES[3]):
    flow, current = start(cfg, *sample.actions, limit=3)
    for expected in sample.changes:
        current = review(flow, current, expected)
    return flow, current


def one(result):
    report = result["causal_evidence"]
    assert report["status"] == "checked" and report["execution_authorized"] is False
    row, = report["incidents"]
    return row


@pytest.mark.parametrize("sample", CASES[:4], ids=lambda case: case.name)
def test_contrast_needs_verified_review(cfg, sample):
    flow, result = start(cfg, *sample.actions)
    pending = one(result)
    assert pending["verdict"] == "withheld" and pending["reason"] == "approval_pending"
    assert pending["contrast"] is None and pending["prior"]["current_workflows"] == 0
    assert not flow.graph.path.exists()
    final = review(flow, result, sample.changes[0])
    incident = one(final)
    assert incident["verdict"] == "local_effect" and final["verified"]
    assert incident["prior"] == pending["prior"]
    check = incident["contrast"]
    assert check["field"] == sample.changes[0][0] and check["other_arguments_unchanged"] is True
    assert check["original"] is False and check["revised"] is True
    assert check["control"] == ("same_static_parser" if sample.actions == (CODE,) else "same_resource_bytes")
    assert check["proof"] == final["audit"]["checks"][0]["proof"]
    assert final["calls"] == 2 and final["replans"] == 1 and final["retries"] == 0
    assert incident["id"] == final["graph"]["incident_ids"][0] == pending["id"]
    assert flow.resume(reviewed_sha256=result["review_sha256"])["status"] == "blocked"


@pytest.mark.parametrize("name,command,proof", [
    ("preprocess_dataset", "Preprocess dataset", "training_split"),
    ("train_regressor", "Train a regression model on", "regression_holdout"),
    ("automl_search", "Run AutoML search on", "search_holdout")])
def test_additional_tabular_contracts(cfg, name, command, proof):
    action = (command + " customers.csv with target PURCHASED", name,
              dict(file_name="customers.csv", target="PURCHASED"))
    flow, pending = start(cfg, action)
    row = one(review(flow, pending, FIX[2]))
    assert row["proof"] == proof and row["contrast"]["condition"] == "exact_target_present"


@pytest.mark.parametrize("sample", CASES[:4], ids=lambda case: case.name)
def test_history_is_observation_only_and_cannot_change_graph(cfg, sample):
    flow, result = execute(cfg, sample)
    current = one(result)
    reader = CausalHistory(cfg)
    raw = reader.graph.path.read_bytes()
    history = reader.explain(current["id"])
    assert history == reader.latest(domain=current["domain"], code=current["code"])
    row, = history["incidents"]
    assert history["source"] == "retained_graph" and not history["execution_authorized"]
    assert row["contrast"] is None and row["verdict"] == "association_only"
    assert row["classification"] == "verified" and row["prior"] is None and row["impact"] is None
    assert raw == flow.graph.path.read_bytes()


@pytest.mark.parametrize("limit", (0, 1, 2, 3))
def test_original_revision_limit_still_controls_chain(cfg, limit):
    flow, current = start(cfg, MODULE, DOC, TICKET, DATA, limit=limit)
    for expected in FIX[:limit]:
        assert not current["causal_evidence"]["counts"]["local_effect"]
        current = review(flow, current, expected)
    report = current["causal_evidence"]
    assert report["status"] == "checked"
    assert current["verified"] == (limit == 3)
    assert report["counts"]["local_effect"] == (3 if limit == 3 else 0)
    if limit < 3:
        assert current["reason"] == "replan_limit"
        assert all(r["contrast"] is None for r in report["incidents"])


def test_step_lineage_and_actual_dispatch_count(cfg, monkeypatch):
    flow = CausalFlow(cfg, max_replans=3, use_memory=True)
    registry = flow.service.executor.validator.registry
    actual = registry.invoke
    calls = []

    def tracked(name, args, **kwargs):
        calls.append(name)
        return actual(name, args, **kwargs)

    monkeypatch.setattr(registry, "invoke", tracked)
    preview = plan_for(flow.service, (MODULE, DOC, TICKET, DATA))
    current = flow.start(preview["plan"], objective=preview["plan"]["objective"],
                         approval=ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True))
    for expected in FIX:
        current = review(flow, current, expected)
    assert calls == ["inspect_module", "search_document", "search_document", "route_ticket",
                     "route_ticket", "train_classifier", "train_classifier"]
    assert current["audit"]["calls"] == len(calls)
    rows = current["causal_evidence"]["incidents"]
    assert [r["step"] for r in rows] == [s["id"] for s in preview["plan"]["steps"][1:]]
    assert [r["contrast"]["revision"] for r in rows] == [1, 2, 3]
    assert rows[0]["impact"][1]["path"] == [r["step"] for r in rows]
    assert [i["relation"] for i in rows[0]["impact"]] == ["direct", "transitive"]
    assert rows[1]["impact"][0]["path"] == [r["step"] for r in rows[1:]]
    assert rows[2]["impact"] == []


def test_detached_report_cannot_select_action_or_rewrite_prior(cfg):
    flow, result = start(cfg, TICKET)
    original = deepcopy(one(result)["prior"])
    one(result)["prior"]["quality"] = "invented"
    result["graph"]["consolidation"]["quality"] = "invented"
    result["review"]["change"]["new"] = "bogus"
    assert flow.resume(reviewed_sha256="forged")["reason"] == "revision_approval_required"
    done = flow.resume(reviewed_sha256=result["review_sha256"])
    assert one(done)["prior"] == original
    actual = done["runs"][-1]["steps"][0]["outcome"]["result"]
    assert actual["category"] == "item_return" and actual["dispatched"] is False


def test_history_does_not_substitute_for_approval(cfg):
    for _ in range(3):
        execute(cfg)
    policy = cfg.workspace / "business/routing.json"
    rules = json.loads(policy.read_text(encoding="utf-8"))
    rules["delivery"] = {"queue": "Ops", "response_hours": 12}
    policy.write_text(json.dumps(rules), encoding="utf-8")
    execute(cfg)
    flow, pending = start(cfg, TICKET)
    assert one(pending)["prior"]["quality"] == "corroborated"
    assert one(pending)["contrast"] is None
    denied = flow.decline()
    assert denied["calls"] == 1 and one(denied)["reason"] == "review_declined"
    assert one(denied)["prior"]["current_workflows"] == 4


@pytest.mark.parametrize("sample", CASES[:4], ids=lambda case: case.name)
def test_unchanged_default_flow_and_old_observers(cfg, sample):
    for cls in (ConsolidatedFlow, ReasoningFlow):
        flow, result = begin(cfg, sample.actions, flow_type=cls)
        assert "causal_evidence" not in result
        verified = review(flow, result, sample.changes[0])
        assert "causal_evidence" not in verified and verified["verified"] and verified["calls"] == 2
    _, final = execute(cfg, sample)
    assert final["verified"] and one(final)["prior"]["current_workflows"] == 2


@pytest.mark.parametrize("action,path", [(DATA, "datasets/customers.csv"), (TICKET, "business/routing.json"),
                                         (DOC, "documents/guide.md")])
def test_before_approval_resource_change(cfg, action, path):
    flow, pending = start(cfg, action)
    resource = cfg.workspace / path
    resource.write_bytes(resource.read_bytes() + b"\n")
    result = flow.resume(reviewed_sha256=pending["review_sha256"])
    assert result["calls"] == 1 and result["reason"] == "artifact_changed"
    assert one(result)["reason"] == "resource_changed" and one(result)["contrast"] is None


@pytest.mark.parametrize("sample,path", [(CASES[0], "datasets/customers.csv"),
                                         (CASES[2], "documents/guide.md"), (CASES[3], "business/routing.json")])
def test_change_after_audit_prevents_local_claim_without_replay(cfg, monkeypatch, sample, path):
    original = causal.paired_check

    def raced(flow, case):
        resource = cfg.workspace / path
        resource.write_bytes(resource.read_bytes() + b"\n")
        return original(flow, case)

    monkeypatch.setattr(causal, "paired_check", raced)
    _, final = execute(cfg, sample)
    assert final["calls"] == 2 and final["verified"]
    assert one(final)["reason"] == "comparison_unavailable" and one(final)["contrast"] is None


@pytest.mark.parametrize("sample", CASES[:4], ids=lambda case: case.name)
def test_probe_fault_has_no_effect_on_execution(cfg, sample, monkeypatch):
    def broken(*args):
        raise OSError("secret content")

    monkeypatch.setattr(causal, "paired_check", broken)
    _, result = execute(cfg, sample)
    assert result["calls"] == 2 and result["verified"] and result["audit"]["status"] == "passed"
    assert one(result)["reason"] == "comparison_unavailable"
    assert "secret content" not in json.dumps(result)


@pytest.mark.parametrize("action,expected", [(TIE, "ambiguous_ranking"), (SCOPE, "insufficient_diagnosis")])
def test_ambiguity_and_absence(cfg, action, expected):
    _, result = start(cfg, action)
    row = one(result)
    assert result["calls"] == 1 and row["verdict"] == "withheld" and row["reason"] == expected


def test_retry_success_does_not_prove_cause(cfg):
    _, done = start(cfg, MODULE, faults=1)
    row = one(done)
    assert row["reason"] == "elapsed_time_uncontrolled" and row["verdict"] == "association_only"
    assert done["verified"] and done["retries"] == 1 and row["contrast"] is None


def test_exhausted_retry_keeps_control_event_separate(cfg):
    _, done = start(cfg, MODULE, faults=2)
    rows = done["causal_evidence"]["incidents"]
    assert [r["reason"] for r in rows] == ["no_verified_retry", "control_event"]
    assert done["retries"] == 1 and done["calls"] == 2
    observation, = CausalHistory(cfg).explain(rows[0]["id"])["incidents"]
    assert observation["classification"] == "failed" and observation["witness"] == rows[1]["id"]


def test_no_execution_of_static_source(cfg, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    source = 'open("must_not_exist", "w"'
    action = ("Check Python syntax of " + source, "check_python_syntax", dict(source=source))
    flow, pending = start(cfg, action)
    row = one(review(flow, pending, ("source", source + ")")))
    assert row["contrast"]["condition"] == "static_parse_succeeds" and not (tmp_path / "must_not_exist").exists()


def test_manual_file_is_not_a_syntax_edit(cfg):
    path = cfg.workspace / "sources/intake.py"
    path.write_text("unfinished = [3", encoding="utf-8")
    _, result = start(cfg, MODULE)
    assert one(result)["reason"] == "manual_source_review" and one(result)["contrast"] is None
    assert path.read_text(encoding="utf-8") == "unfinished = [3"


def test_unseen_unicode_in_document(cfg):
    (cfg.workspace / "documents/brief.txt").write_text("The café   hours changed.\n", encoding="utf-8")
    req = ("Search document brief.txt for café hours", "search_document",
           dict(document="brief.txt", query="café hours"))
    flow, pending = start(cfg, req)
    row = one(review(flow, pending, ("query", "café   hours")))
    assert row["contrast"]["condition"] == "literal_line_found"


def test_no_failure_no_claim(cfg):
    _, result = start(cfg, MODULE)
    assert result["verified"] and result["causal_evidence"]["status"] == "no_incidents"
    assert not result["causal_evidence"]["incidents"] and not FailureGraph(cfg).path.exists()


def test_approval_required_before_any_comparison(cfg):
    flow = CausalFlow(cfg)
    preview = plan_for(flow.service, (TICKET,))
    blocked = flow.start(preview["plan"], objective=preview["plan"]["objective"])
    assert blocked["status"] == "blocked" and not flow.graph.path.exists()
    assert not blocked.get("causal_evidence", {}).get("incidents")


@pytest.mark.parametrize("action", [DATA, DOC, TICKET], ids=["training", "search", "routing"])
def test_mixed_retry_and_correction_is_only_association(cfg, action):
    flow, pending = start(cfg, action, faults=1)
    final = flow.resume(reviewed_sha256=pending["review_sha256"])
    assert final["calls"] == 3 and final["verified"]
    transient, correction = final["causal_evidence"]["incidents"]
    assert transient["verdict"] == "withheld"
    assert correction["verdict"] == "association_only" and correction["reason"] == "other_attempts_present"


@pytest.mark.parametrize("fault", [
    "proof", "approval", "field", "before_value", "new_value", "non_target_argument", "lookup",
    "failure", "identifier", "contract", "hash", "cause", "position", "strategy", "version",
    "approval_scope", "witness", "content", "no_probe", "unrelated_field", "output", "before_passes",
    "after_fails", "wrong_option", "previous_run", "attempt_missing",
])
def test_evidence_tampering_prevents_effect(cfg, monkeypatch, fault):
    flow, verified = execute(cfg)
    session = flow._flow
    c, = observe(session, verified)
    rev = session._changes[0]
    failed = session._runs[0]["steps"][0]
    proof = session._proofs[0]
    signature = (c.domain, c.capability, c.version, c.code)
    if fault == "proof":
        proof.record["verification"]["code"] = "wrong"
    elif fault == "approval":
        session._approved[0] = "a"*64
    elif fault == "field":
        rev["change"]["field"] = "ticket"
    elif fault == "before_value":
        rev["change"]["old"] = "unknown"
    elif fault == "new_value":
        rev["change"]["new"] = "unknown"
    elif fault == "non_target_argument":
        rev["revised_plan"]["steps"][0]["arguments"]["ticket"] = "Q-9"
    elif fault == "lookup":
        rev["step_mapping"].clear()
    elif fault == "failure":
        failed["outcome"]["failure_code"] = "different"
    elif fault == "identifier":
        c = replace(c, step="task_2:route_ticket")
    elif fault == "contract":
        c = replace(c, contract="0"*64)
    elif fault == "hash":
        rev["input_sha256"] = "0"*64
    elif fault == "cause":
        monkeypatch.setitem(pairs.RULES, signature, replace(pairs.RULES[signature], cause="unsupported"))
    elif fault == "position":
        rev["index"] = 1
    elif fault == "strategy":
        monkeypatch.setitem(pairs.RULES, signature, replace(pairs.RULES[signature], action="wrong"))
    elif fault == "version":
        session._original["steps"][0]["contract_version"] = 2
    elif fault == "approval_scope":
        session._runs[0]["execution_authorized"] = False
    elif fault == "witness":
        failed["outcome"]["evidence"]["categories"].append("extra")
    elif fault == "content":
        session._observations.fingerprints.clear()
    elif fault == "no_probe":
        monkeypatch.delitem(pairs.PROBES, signature)
    elif fault == "unrelated_field":
        session._original["steps"][0]["arguments"]["ticket"] = "Q-9"
    elif fault == "output":
        proof.record["outcome"]["result"]["dispatched"] = True
    elif fault in ("before_passes", "after_fails"):
        monkeypatch.setitem(pairs.PROBES, signature,
                            replace(pairs.PROBES[signature], accepts=lambda *a: fault == "before_passes"))
    elif fault == "wrong_option":
        monkeypatch.setitem(pairs.RULES, signature, replace(pairs.RULES[signature], generate=lambda *a: ()))
    elif fault == "previous_run":
        session._runs[0]["run_id"] = "wrong"
    elif fault == "attempt_missing":
        proof.record["attempts"] = 0
    row = causal._explain(session, c, verified, {})
    assert row["verdict"] != "local_effect" and row["contrast"] is None


@pytest.mark.parametrize("invalid", ["", "../private", 7, True, "g"*64, "A"*64, "a"*63])
def test_bad_history_id_rejected(cfg, invalid):
    with pytest.raises(ValueError):
        CausalHistory(cfg).explain(invalid)
    assert not FailureGraph(cfg).path.exists()


def test_cli_fail_closed_on_corrupt_history(cfg, tmp_path, capsys):
    flow, done = execute(cfg)
    uid = one(done)["id"]
    with closing(sqlite3.connect(flow.graph.path)) as db, db:
        db.execute("UPDATE nodes SET label='sensitive_text'")
    with pytest.raises(ValueError):
        CausalHistory(cfg).explain(uid)
    dest = tmp_path / "never.json"
    with pytest.raises(SystemExit):
        main(["latest", "--report", str(dest)])
    output = capsys.readouterr()
    assert not output.out and not dest.exists() and "sensitive_text" not in output.err


def test_history_does_not_consume_external_files_or_trigger_comparison(cfg, monkeypatch):
    _, result = execute(cfg, CASES[2])
    (cfg.workspace / "documents/guide.md").unlink()
    monkeypatch.setattr(causal, "paired_check", lambda *a: pytest.fail("attempted replay"))
    history = CausalHistory(cfg)
    assert history.explain(one(result)["id"])["incidents"][0]["verdict"] == "association_only"
    assert history.latest(domain="no_domain")["status"] == "no_matching_incident"


def test_cli_different_incidents_and_conditions(cfg, capsys, tmp_path):
    _, old = execute(cfg, CASES[1])
    execute(cfg)
    path = tmp_path / "report.json"
    assert main(["latest", "--domain", "software_engineering", "--report", str(path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report == json.loads(path.read_text(encoding="utf-8"))
    assert main(["explain", one(old)["id"]]) == 0
    assert json.loads(capsys.readouterr().out) == report
    assert main(["latest", "--code", "not_present"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "no_matching_incident"


def _command(cfg, tmp_path):
    preview = plan_for(CausalFlow(cfg).service, (TICKET,))
    saved = tmp_path / "plan.json"
    saved.write_text(json.dumps(preview["plan"]), encoding="utf-8")
    return ["run", preview["plan"]["objective"], "--plan-file", str(saved),
            "--expected-sha256", preview["plan_sha256"], "--execute"]


@pytest.mark.parametrize("decision", ["allow", "decline", "eof", "wrong_token"])
def test_real_cli_approval_and_detached_export(cfg, tmp_path, monkeypatch, capsys, decision):
    report = tmp_path / "final.json"
    page = tmp_path / "final.html"

    def answer(_prompt):
        preview = json.loads(capsys.readouterr().out)
        assert preview["causal_evidence"]["counts"]["local_effect"] == 0
        assert preview["review"]["change"]["new"] == "item_return"
        if decision == "eof":
            raise EOFError
        if decision == "allow":
            return preview["review_sha256"]
        return "" if decision == "decline" else preview["review"]["original_plan_sha256"]

    monkeypatch.setattr("builtins.input", answer)
    code = main(_command(cfg, tmp_path) + ["--report", str(report), "--html", str(page)])
    approved = decision == "allow"
    assert code == (0 if approved else 2)
    output = json.loads(capsys.readouterr().out)
    data = json.loads(report.read_text(encoding="utf-8"))
    assert output["causal_evidence"] == data and data["workflow_verified"] is approved
    assert data["counts"]["local_effect"] == int(approved) and data["calls"] == 1 + int(approved)
    assert data["incidents"][0]["id"] in page.read_text(encoding="utf-8")
    assert not data["execution_authorized"] and "review_sha256" not in json.dumps(data)


@pytest.mark.parametrize("option", ["--execute", "--expected-sha256", "--plan-file"])
def test_cli_no_implicit_execution(cfg, option, tmp_path):
    cmd = _command(cfg, tmp_path)
    i = cmd.index(option)
    del cmd[i:i+(1 if option == "--execute" else 2)]
    with pytest.raises(SystemExit):
        main(cmd)
    assert not FailureGraph(cfg).path.exists()


def test_saved_plan_digest_mismatch(cfg, tmp_path):
    cmd = _command(cfg, tmp_path)
    cmd[5] = "0"*64
    assert main(cmd) == 1
    assert not FailureGraph(cfg).path.exists()


@pytest.mark.parametrize("keyword", ["--report", "--html"])
@pytest.mark.parametrize("scenario", ["exists", "inside", "wrong_suffix", "absent_parent"])
def test_bad_output_path_stops_before_dispatch(cfg, tmp_path, keyword, scenario):
    path = tmp_path / ("reserved.json" if keyword == "--report" else "reserved.html")
    if scenario == "inside":
        path = cfg.workspace / path.name
    if scenario == "wrong_suffix":
        path = tmp_path / "wrong.txt"
    if scenario == "exists":
        path.write_bytes(b"private")
    if scenario == "absent_parent":
        path = tmp_path / "absent" / path.name
    with pytest.raises(SystemExit):
        main(_command(cfg, tmp_path) + [keyword, str(path)])
    assert not FailureGraph(cfg).path.exists()
    if scenario == "exists":
        assert path.read_bytes() == b"private"
    else:
        assert not path.exists()


def test_failed_observer_never_repeats_dispatch(cfg, monkeypatch):
    def broken(*args):
        raise RuntimeError("private")

    monkeypatch.setattr(causal, "observe", broken)
    flow, pending = start(cfg, TICKET)
    assert pending["causal_evidence"]["status"] == "unavailable"
    done = review(flow, pending, FIX[1])
    assert done["verified"] and done["calls"] == 2
    assert done["causal_evidence"]["status"] == "unavailable"
    assert "private" not in json.dumps(done["causal_evidence"])


def test_graph_absence_cannot_claim_a_failed_action(cfg):
    report = CausalHistory(cfg).latest()
    assert report["status"] == "no_matching_incident" and not report["incidents"]
    assert not FailureGraph(cfg).path.exists()
    assert "No matching incident" in render(report)


def test_html_escapes_report_fields(cfg):
    _, done = execute(cfg)
    report = done["causal_evidence"]
    report["incidents"][0]["code"] = "<script>alert(7)</script>"
    html = render(report)
    assert "<script" not in html and "&lt;script&gt;" in html


def test_demo_isolated_and_value_free(cfg, tmp_path):
    report = exercise(tmp_path / "demo")
    assert len(report["examples"]) == 13 and not FailureGraph(cfg).path.exists()
    html = render(report)
    assert html.count("<article ") == len(report["examples"])
    assert "default-src 'none'" in html and "<script" not in html
    for secret in ("customers.csv", "purchased", "guide.md", "item_return", "Q-8", "return  window",
                   "total = sum", "routing.json", "review_sha256", "input_sha256", "plan_sha256",
                   "intake.py", str(tmp_path)):
        assert secret not in html and secret not in json.dumps(report)


def test_custom_predicate_does_not_require_a_new_reasoning_engine():
    # A pure adapter contract can be tested without installing a tool or granting authority.
    evidence = ("open", "closed")
    seen = []

    def accepts(state, context):
        seen.append(context)
        return state in context

    probe = pairs.Probe("valid_state", "inline", accepts)
    assert probe.compare("undefined", "open", evidence) == (False, True)
    assert len(seen) == 2 and all(item is evidence for item in seen)


@pytest.mark.parametrize("before,after", [(False, False), (True, True), (True, False), (0, 1), (None, True)])
def test_only_strict_failure_to_pass_contrast(before, after):
    values = {"a": before, "b": after}
    probe = pairs.Probe("test", "inline", lambda value, context: context[value])
    with pytest.raises(ValueError):
        probe.compare("a", "b", values)


def test_cli_invalid_retry_authorization_stops_before_access(cfg, tmp_path):
    with pytest.raises(SystemExit):
        main(_command(cfg, tmp_path) + ["--max-retries", "1"])
    assert not FailureGraph(cfg).path.exists()


def test_script_observer_outage_does_not_repeat_verified_calls(cfg, tmp_path, monkeypatch, capsys):
    from phoenix import causal_cli
    def approve(prompt):
        return json.loads(capsys.readouterr().out)["review_sha256"]

    def fail_export(*args):
        raise OSError("private path")

    monkeypatch.setattr("builtins.input", approve)
    monkeypatch.setattr(causal_cli, "write", fail_export)
    with pytest.raises(SystemExit) as exc:
        main(_command(cfg, tmp_path) + ["--report", str(tmp_path / "export.json")])
    assert exc.value.code == 3
    result = json.loads(capsys.readouterr().out)
    assert result["verified"] and result["causal_evidence"]["calls"] == 2
    assert FailureGraph(cfg).summary()["workflows"] == 1
