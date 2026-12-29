"""Observe the original local tools, approvals and audits through a new workspace per test."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
import json
import os
import re
import sqlite3

import pytest

from PhoenixAI_6F_6I_Demo import (CODE, DATA, DOC, MODULE, SCOPE, TICKET, TIE,
                                 fixtures, inject_busy, plan_for)
from PhoenixAI_7A_Demo import exercise
from phoenix import graph_store
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import FailureGraph, GraphRecoveryFlow, main
from phoenix.failure_ontology import RELATIONS, identifier, observe
from phoenix.graph_view import save_view
from phoenix.recovery_flow import RecoveryFlow


@pytest.fixture
def config(tmp_path, monkeypatch):
    cfg = fixtures(tmp_path / "local")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(cfg.workspace))
    return cfg


def start(flow, *actions, retry=None):
    preview = plan_for(flow.service, actions)
    return flow.start(preview["plan"], objective=preview["plan"]["objective"],
                      approval=ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True,
                                                 recovery=retry))


def approve(flow, result):
    assert result["status"] == "review_required"
    return flow.resume(reviewed_sha256=result["review_sha256"])


def fixed(config, action=TICKET):
    flow = GraphRecoveryFlow(config)
    result = approve(flow, start(flow, action))
    assert result["verified"] and result["graph"]["status"] == "recorded"
    case, = observe(flow._flow, result)
    return flow.graph, case


@pytest.mark.parametrize("action,domain,strategy,proof", [
    (DATA, "data_science", "use_observed_header", "classification_holdout"),
    (CODE, "software_engineering", "close_inline_delimiters", "syntax_tree"),
    (DOC, "research_assistant", "use_observed_phrase", "local_line_citations"),
    (TICKET, "business_automation", "use_observed_policy_key", "ticket_policy_match"),
])
def test_verified_incident_is_retrievable(config, action, domain, strategy, proof):
    flow = GraphRecoveryFlow(config)
    pending = start(flow, action)
    assert pending["graph"]["status"] == "awaiting_review"
    assert not pending["graph"]["execution_authorized"] and not flow.graph.path.exists()
    result = approve(flow, pending)
    assert result["audit"]["status"] == "passed"
    graph = FailureGraph(config)
    uid, = result["graph"]["incident_ids"]
    event, = graph.recent(domain=domain)
    assert (event["id"], event["outcome"], event["strategy"], event["verification"]) == (
        uid, "verified_revision", strategy, proof)
    assert event["attempted"] and event["diagnosis"] == "confirmed"
    assert graph.recent(code=event["code"]) == [event]
    trace = graph.trace(uid)
    kinds = {n["id"]: n["kind"] for n in trace["nodes"]}
    for edge in trace["edges"]:
        assert edge["incident"] == uid
        assert (kinds[edge["source"]], kinds[edge["target"]]) == RELATIONS[edge["relation"]]
    assert {"attempted", "reported", "verified_by", "confirmed_cause", "demonstrated_by",
            "supported_by", "measured"} <= {e["relation"] for e in trace["edges"]}
    assert graph.summary()["domains"] == [dict(domain=domain, incidents=1, verified_recoveries=1)]
    assert graph.similar(uid) == []


def test_distinct_suffix_ids_and_timeline(config):
    flow = GraphRecoveryFlow(config, max_replans=3)
    result = start(flow, MODULE, DOC, TICKET, DATA)
    for expected in ("query", "category", "target"):
        assert result["review"]["change"]["field"] == expected
        assert not result["graph"]["matches"] and not flow.graph.path.exists()
        result = approve(flow, result)
    assert result["calls"] == 7 and result["verified"]
    ids = result["graph"]["incident_ids"]
    trace = flow.graph.trace(ids[-1])
    assert trace["focus"] == ids[-1]
    cases = trace["incidents"]
    assert [c["step"] for c in cases] == [
        "task_2:search_document", "task_3:route_ticket", "task_4:train_classifier"]
    assert [c["segment"] for c in cases] == [0, 1, 2]
    assert [len(c["blocked"]) for c in cases] == [2, 1, 0]
    assert all(c["verification"] for c in cases)
    assert [(e["source"], e["target"]) for e in trace["edges"] if e["relation"] == "followed_by"] == [
        (ids[0], ids[1]), (ids[1], ids[2])]
    assert all(not flow.graph.similar(i) for i in ids)


@pytest.mark.parametrize("decline", [True, False])
def test_no_partial_credit_before_end_to_end_audit(config, decline):
    flow = GraphRecoveryFlow(config, max_replans=2 if decline else 1)
    result = approve(flow, start(flow, DOC, TICKET))
    if decline:
        assert result["status"] == "review_required"
        result = flow.decline()
    assert not result["verified"]
    first, second = flow.graph.recent()
    assert first["outcome"] == "unverified" and first["attempted"]
    assert second["outcome"] == ("declined" if decline else "stopped")
    assert not first["verification"] and not second["verification"]
    assert all(d["verified_recoveries"] == 0 for d in flow.graph.summary()["domains"])


def test_legacy_flow_is_unchanged_and_does_not_write_graph(config):
    old = RecoveryFlow(config)
    old_result = approve(old, start(old, CODE))
    assert "graph" not in old_result and not FailureGraph(config).path.exists()
    new = GraphRecoveryFlow(config)
    current = approve(new, start(new, CODE))
    assert set(current) == set(old_result) | {"graph"}
    for key in ("status", "reason", "verified", "execution_authorized", "calls", "retries", "replans"):
        assert current[key] == old_result[key]


def test_read_only_or_healthy_creates_no_graph(tmp_path):
    missing = Config(tmp_path / "not-created")
    graph = FailureGraph(missing)
    assert graph.summary() == dict(workflows=0, cases=0, nodes=0, edges=0, domains=[])
    assert not graph.recent() and not missing.workspace.exists()
    flow = GraphRecoveryFlow(fixtures(tmp_path / "new"))
    r = start(flow, MODULE)
    assert r["verified"] and r["graph"]["status"] == "no_incidents"
    assert not flow.graph.path.exists()


def test_approval_required_for_first_run(config):
    flow = GraphRecoveryFlow(config)
    plan = plan_for(flow.service, (CODE,))["plan"]
    result = flow.start(plan, objective=plan["objective"])
    assert result["status"] == "blocked" and not flow.graph.path.exists()
    assert flow.decline()["status"] == "blocked"


def test_approval_mismatch_does_not_invalidate_review(config):
    flow = GraphRecoveryFlow(config)
    review = start(flow, CODE)
    assert flow.resume(reviewed_sha256="0"*64)["reason"] == "revision_approval_required"
    assert not flow.graph.path.exists()
    review["review"]["change"]["new"] = "print('mutated')"
    assert approve(flow, review)["verified"]
    assert flow.resume(reviewed_sha256=review["review_sha256"])["status"] == "blocked"
    assert flow.graph.summary()["cases"] == 1


def test_prior_verified_fix_does_not_change_approval(config):
    graph, old = fixed(config)
    flow = GraphRecoveryFlow(config, use_memory=True)
    review = start(flow, TICKET)
    match, = review["graph"]["matches"]
    assert (match["id"], match["verified_strategy"]) == (old.id, old.strategy)
    assert not match["execution_authorized"] and review["calls"] == 1
    result = flow.decline()
    assert result["status"] == "declined" and result["calls"] == 1
    assert flow.decline()["status"] == approve(flow, review)["status"] == "blocked"
    event, _ = graph.recent()
    assert not event["attempted"] and not event["verification"]
    assert "considered" in {e["relation"] for e in graph.trace(event["id"])["edges"]}
    assert graph.similar(old.id)[0]["verified_strategy"] is None


def test_changed_input_stops_revision(config):
    flow = GraphRecoveryFlow(config)
    review = start(flow, DOC)
    (config.workspace / "documents/guide.md").write_text("updated", encoding="utf-8")
    result = approve(flow, review)
    assert result["reason"] == "artifact_changed" and result["calls"] == 1
    event, = flow.graph.recent()
    assert event["outcome"] == "stopped" and not event["attempted"] and not event["verification"]


@pytest.mark.parametrize("action,cause", [(TIE, "phrase_difference"), (SCOPE, None),
                                          (MODULE, "incomplete_expression")])
def test_no_silent_substitution(config, action, cause):
    if action == MODULE:
        (config.workspace / "sources/intake.py").write_text("v = [1, 2", encoding="utf-8")
    flow = GraphRecoveryFlow(config)
    result = start(flow, action)
    assert result["status"] == "stopped" and result["calls"] == 1
    event, = flow.graph.recent()
    assert event["cause"] == cause and not event["strategy"] and not event["attempted"]
    links = {e["relation"] for e in flow.graph.trace(event["id"])["edges"]}
    assert ("confirmed_cause" in links) == bool(cause)
    assert not links.intersection({"attempted", "verified_by"})


@pytest.mark.parametrize("faults,allow", [(1, True), (2, True), (1, False)])
def test_retry_budget_and_proof(config, faults, allow):
    flow = GraphRecoveryFlow(config)
    inject_busy(flow.service, faults)
    policy = RecoveryPolicy(("task_1:inspect_module",)) if allow else None
    result = start(flow, MODULE, retry=policy)
    assert result["retries"] == int(allow)
    case, *others = flow.graph.recent()
    assert case["condition"] == "resource_busy" and case["attempted"] is allow
    if allow and faults == 1:
        assert case["outcome"] == "verified_retry" and case["verification"] == "static_python_outline"
    else:
        assert not case["verification"] and not result["verified"]
        if allow:
            assert others[0]["code"] == "retry_budget_exhausted"
            assert others[0]["origin"] == "supervisor" and not others[0]["strategy"]


def test_matches_explain_shared_mechanism_and_prefer_local_contract(config):
    graph, ticket = fixed(config)
    _, data = fixed(config, DATA)
    fixed(config, CODE)
    fixed(config, DOC)
    _, newest = fixed(config)
    local, cross = graph.similar(newest.id)
    assert local["id"] == ticket.id and "contract" in local["matched_on"]
    assert cross["id"] == data.id and cross["matched_on"] == ["mechanism"]
    assert graph.similar(newest.id, cross_domain=True) == [cross]
    assert graph.similar(newest.id, limit=1) == [local]
    assert not cross["execution_authorized"] and cross["verified_strategy"] == data.strategy
    assert not FailureGraph(Config(config.workspace.parent / "other")).recent()


def test_same_error_code_without_confirmed_cause_is_not_a_verified_match(config):
    graph, case = fixed(config, DOC)
    flow = GraphRecoveryFlow(config)
    start(flow, SCOPE)
    assert graph.similar(case.id) == []


def test_same_name_contract_drift_excluded(config):
    graph, case = fixed(config)
    other = replace(case, workflow=identifier("other"), contract=identifier("new signature"))
    graph._record((other,))
    assert not graph.similar(case.id)


def test_extensible_shared_mechanism_for_another_domain(config):
    graph, case = fixed(config)
    # Emulate an additional adapter at the projection boundary, without any new tool permissions.
    extra = replace(case, workflow=identifier("other"), domain="example_domain", capability="lookup_value",
                    step="task_1:lookup_value", contract=identifier("other contract"), cause="key_difference",
                    code="KEY_NOT_FOUND", facts=(),
                    strategy=None, attempted=False, verification=None, outcome="stopped")
    graph._record((extra,))
    match, = graph.similar(case.id)
    assert match["domain"] == "example_domain" and match["verified_strategy"] is None
    assert match["matched_on"] == ["mechanism"] and not match["execution_authorized"]


@pytest.mark.parametrize("invalid", [
    {"position": True}, {"step": "task_2:other"}, {"domain": "bad.txt"},
    {"workflow": "invalid"}, {"contract": "invalid"}, {"version": 0}, {"segment": -1},
    {"facts": (("private", "hidden"),)}, {"references": ("#/records/9/events/2",)},
    {"diagnosis": "insufficient_evidence"}, {"strategy": "unrelated"}, {"attempted": False},
    {"outcome": "verified_retry"}, {"verification": None}, {"mechanism": None},
    {"origin": "supervisor"}, {"blocked": (("domain", "name", True, "invalid"),)},
    {"condition": "sharing_violation"},
])
def test_inconsistent_projection_rejected(config, invalid):
    _, case = fixed(config, CODE)
    with pytest.raises(ValueError):
        replace(case, **invalid)


@pytest.mark.parametrize("query", [
    {"limit": 0}, {"limit": True}, {"limit": 1.5}, {"limit": 51},
    {"code": "X' OR 1=1"}, {"domain": ["data_science"]}, {"domain": "a" * 97},
])
def test_invalid_filters(config, query):
    with pytest.raises(ValueError):
        FailureGraph(config).recent(**query)


def test_no_external_report_ingestion_and_no_pending_writes(config):
    flow = GraphRecoveryFlow(config)
    result = start(flow, DOC)
    case, = observe(flow._flow, result)
    for items in ((case,), (case.public(),), (result,), (flow.evidence(),)):
        with pytest.raises(ValueError):
            flow.graph._record(items)
    assert not flow.graph.path.exists()


def test_duplicate_and_conflicting_workflow(config):
    graph, case = fixed(config)
    assert graph._record((case,)) == "already_recorded"
    with pytest.raises(ValueError):
        graph._record((replace(case, contract=identifier("modified")),))
    assert graph.summary()["workflows"] == 1
    assert graph.trace(case.id)["incidents"] == [case.public()]


def test_concurrent_writers_use_distinct_transactions(config):
    graph, case = fixed(config)
    copies = [replace(case, workflow=identifier(n)) for n in range(2)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda c: FailureGraph(config)._record((c,)), copies)) == [
            "recorded", "recorded"]
    assert graph.summary()["workflows"] == 3
    assert {c["id"] for c in graph.similar(case.id)} == {c.id for c in copies}


def test_bounded_retention_no_orphans(config, monkeypatch):
    monkeypatch.setattr(graph_store, "_LIMIT", 2)
    graph, case = fixed(config)
    first = graph.summary()
    for n in (1, 2):
        graph._record((replace(case, workflow=identifier(n)),))
    assert graph.summary()["workflows"] == 2
    assert graph.summary()["nodes"] < first["nodes"] * 2
    with pytest.raises(ValueError):
        graph.trace(case.id)
    for event in graph.recent():
        assert graph.trace(event["id"])["focus"] == event["id"]
    with closing(sqlite3.connect(graph.path)) as db:
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert not db.execute("SELECT id FROM nodes EXCEPT SELECT source FROM edges "
                              "EXCEPT SELECT target FROM edges").fetchall()


def test_rollback_on_second_insert_never_replays_tools(config, monkeypatch):
    graph, _ = fixed(config, CODE)
    before = graph.summary()
    original = FailureGraph._insert

    def fail(db, case, previous):
        original(db, case, previous)
        if previous:
            raise sqlite3.OperationalError("controlled disk error")

    monkeypatch.setattr(FailureGraph, "_insert", staticmethod(fail))
    flow = GraphRecoveryFlow(config, max_replans=2)
    run = approve(flow, approve(flow, start(flow, DOC, TICKET)))
    assert run["verified"] and run["calls"] == 4
    assert run["graph"]["status"] == "unavailable"
    assert graph.summary() == before


@pytest.mark.parametrize("sql", [
    "UPDATE cases SET digest = 'changed'", "UPDATE cases SET code = 'OTHER'",
    "UPDATE cases SET body = '{}'", "UPDATE nodes SET label = 'changed'",
    "DELETE FROM edges WHERE relation = 'verified_by'", "UPDATE workflows SET digest = 'changed'",
])
def test_trace_rejects_corrupt_history(config, sql):
    graph, case = fixed(config)
    with closing(sqlite3.connect(graph.path)) as db, db:
        db.execute(sql)
    with pytest.raises(ValueError):
        graph.trace(case.id)


@pytest.mark.parametrize("sql", ["PRAGMA user_version=22", "CREATE TABLE unexpected(x)"])
def test_foreign_schema_cannot_replace_execution_result(config, sql):
    graph, _ = fixed(config, CODE)
    with closing(sqlite3.connect(graph.path)) as db, db:
        db.execute(sql)
    before = graph.path.read_bytes()
    flow = GraphRecoveryFlow(config)
    result = start(flow, TICKET)
    assert result["graph"]["status"] == "unavailable"
    final = approve(flow, result)
    assert final["verified"] and final["calls"] == 2 and final["graph"]["status"] == "unavailable"
    assert graph.path.read_bytes() == before


def test_non_database_never_overwritten(config):
    graph = FailureGraph(config)
    graph.path.write_bytes(b"private contents")
    flow = GraphRecoveryFlow(config)
    final = approve(flow, start(flow, DOC))
    assert final["verified"] and final["graph"]["status"] == "unavailable"
    assert graph.path.read_bytes() == b"private contents"


@pytest.mark.parametrize("suffix", ["", "-journal", "-shm", "-wal"])
def test_rejects_unsafe_file_or_sidecar(config, suffix):
    graph = FailureGraph(config)
    graph.path.with_name(graph.path.name + suffix).mkdir()
    with pytest.raises(OSError):
        graph.recent()


def test_graph_rejects_hardlinks(config, tmp_path):
    graph, _ = fixed(config)
    other = tmp_path / "alias"
    try:
        os.link(graph.path, other)
    except OSError as exc:
        pytest.skip(f"Cannot create hard link on this filesystem ({exc.errno})")
    with pytest.raises(OSError):
        graph.recent()


def test_value_free_projection_including_storage(config):
    flow = GraphRecoveryFlow(config, max_replans=3)
    result = start(flow, MODULE, DOC, TICKET, DATA)
    for _ in range(3):
        result = approve(flow, result)
    graph = flow.graph
    output = json.dumps(graph.trace(result["graph"]["incident_ids"][0])).encode()
    for private in ("customers.csv", "Purchased", "purchased", "guide.md", "return  window",
                    "intake.py", "item_return", "Q-8", "Care", str(config.workspace),
                    *(r["run_id"] for r in result["runs"])):
        assert private.encode() not in output and private.encode() not in graph.path.read_bytes()


def test_cli_reports_and_export(config, tmp_path, capsys):
    graph, case = fixed(config)
    path = tmp_path / "trace.json"
    for args, key in ((["schema"], "relations"), (["summary"], "domains"),
                      (["recent", "--domain", case.domain], "incidents"),
                      (["trace", case.id, "--output", str(path)], "edges"),
                      (["similar", case.id, "--cross-domain"], "matches")):
        assert main(args) == 0
        result = json.loads(capsys.readouterr().out)
        assert not result["execution_authorized"] and key in result
    assert json.loads(path.read_text())["focus"] == case.id
    for file in (path, config.workspace / "trace.json", tmp_path / "trace.txt"):
        with pytest.raises(SystemExit):
            main(["trace", case.id, "--output", str(file)])
    assert not (config.workspace / "trace.json").exists()
    assert graph.summary()["workflows"] == 1


@pytest.mark.parametrize("token", ["approve", "decline", "wrong", "eof", "wrong_plan"])
def test_saved_plan_cli(config, token, capsys, tmp_path, monkeypatch):
    preview = plan_for(GraphRecoveryFlow(config).service, (TICKET,))
    file = tmp_path / "plan.json"
    file.write_text(json.dumps(preview["plan"]), encoding="utf-8")

    def respond(prompt):
        review = json.loads(capsys.readouterr().out)
        assert review["review"]["change"]["new"] == "item_return"
        if token == "eof":
            raise EOFError
        return {"approve": review["review_sha256"], "wrong": "bad token"}.get(token, "")

    monkeypatch.setattr("builtins.input", respond)
    digest = "0"*64 if token == "wrong_plan" else preview["plan_sha256"]
    code = main(["run", preview["plan"]["objective"], "--execute", "--plan-file", str(file),
                 "--expected-sha256", digest])
    result = json.loads(capsys.readouterr().out)
    if token == "wrong_plan":
        assert code == 1 and result["status"] == "blocked" and not FailureGraph(config).path.exists()
    elif token == "approve":
        assert code == 0 and result["verified"] and result["calls"] == 2
    else:
        assert code == 2 and result["status"] == "declined" and result["calls"] == 1


def test_cli_does_not_accept_run_without_digest_and_execute(config):
    with pytest.raises(SystemExit):
        main(["run", "example"])
    assert not FailureGraph(config).path.exists()


def test_standalone_html_links_and_isolation(config, tmp_path):
    data = exercise(tmp_path / "demo")
    assert not data["ollama"] and data["fixture_approvals"] and not data["execution_authorized"]
    assert not FailureGraph(config).path.exists()
    path = tmp_path / "view.html"
    data["workflows"][0]["label"] = "<script>alert(1)</script>"
    save_view(path, config.workspace, data)
    html = path.read_text(encoding="utf-8")
    assert "<script" not in html and "&lt;script&gt;" in html and "https://" not in html
    links = set(re.findall('href="#(case-[0-9]+)"', html))
    ids = set(re.findall('id="(case-[0-9]+)"', html))
    assert links and links <= ids and len(ids) == 13
    assert html.count("<details>") == 13 and "Cross-domain" in html
    with pytest.raises(FileExistsError):
        save_view(path, config.workspace, data)
    with pytest.raises(ValueError):
        save_view(config.workspace / "view.html", config.workspace, data)


def test_wrong_verifier_is_not_recoverable_evidence(config):
    _, case = fixed(config, CODE)
    with pytest.raises(ValueError):
        replace(case, verification="classification_holdout")


def test_missing_proof_link_cannot_be_suggested_or_block_current_review(config):
    graph, _ = fixed(config)
    with closing(sqlite3.connect(graph.path)) as db, db:
        db.execute("DELETE FROM edges WHERE relation='verified_by'")
    flow = GraphRecoveryFlow(config)
    review = start(flow, TICKET)
    assert review["status"] == "review_required"
    assert review["graph"]["status"] == "unavailable" and not review["graph"]["matches"]
    result = approve(flow, review)
    assert result["verified"] and result["calls"] == 2
    uid, = result["graph"]["incident_ids"]
    with pytest.raises(ValueError):
        graph.similar(uid)


def test_repeated_busy_reads_require_actual_retry_and_verification(config):
    flow = GraphRecoveryFlow(config)
    inject_busy(flow.service, 2)
    policy = RecoveryPolicy(("task_1:inspect_module",), max_retries=2)
    result = start(flow, MODULE, retry=policy)
    assert result["verified"] and result["retries"] == 2
    event, = flow.graph.recent()
    assert event["outcome"] == "verified_retry" and event["attempted"]
    assert event["verification"] == "static_python_outline"


def test_incomplete_final_audit_cannot_be_projected_as_a_success(config):
    flow = GraphRecoveryFlow(config)
    result = approve(flow, start(flow, TICKET))
    result["audit"]["checks"].clear()
    with pytest.raises(ValueError):
        observe(flow._flow, result)
