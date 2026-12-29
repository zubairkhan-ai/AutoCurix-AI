"""Phase 6D regression and integration tests. No network or real user inputs."""
from copy import deepcopy
import errno
import json

import pytest

from checks.diagnosis_live import PAIRS, fixtures
from PhoenixAI_6B_Demo import exercise as old_demo
from PhoenixAI_6D_Demo import exercise
from phoenix import domains, local_inputs
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import RunBudget
from phoenix.diagnostic_checks import category_check, phrase_check, syntax_check, target_check
from phoenix.diagnostic_session import DiagnosticSession
from phoenix.execution import ExecutionApproval
from phoenix.hypotheses import HypothesisEngine, InvalidEvidence
from phoenix.plan_validation import MAX_BYTES
from phoenix.root_cause import RootCauseEngine, main


@pytest.fixture
def session(tmp_path, monkeypatch):
    root = tmp_path / "local"
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(root))
    obj = fixtures(root, True)
    obj.service.sleeper = lambda _: None
    return obj


@pytest.fixture(scope="module")
def previous(tmp_path_factory):
    return old_demo(tmp_path_factory.mktemp("previous")).snapshot()


def registry(session):
    return session.service.executor.validator.registry


def preview(session, *actions):
    tasks = [{"source": ("and then " if i else "") + text, "capability": name, "arguments": args}
             for i, (text, name, args, *_) in enumerate(actions)]
    objective = " ".join(item["source"] for item in tasks)
    result = domains.preview_tasks(session.service, objective, tasks)
    assert result["status"] in ("valid", "review_required"), result
    return result


def perform(session, *actions, approve=True, retries=0):
    report = preview(session, *actions)
    plan = report["plan"]
    approval = ExecutionApproval(report["plan_sha256"], dependencies_reviewed=True,
                                 recovery=RecoveryPolicy((plan["steps"][0]["id"],), retries) if retries else None)
    repair = domains.repair_session(session.service)
    result = repair.start(plan, objective=plan["objective"], approval=approval if approve else None)
    before = deepcopy(result)
    session.record("execution", result, plan)
    assert before == result
    return repair, result


def assess(case):
    return {a["key"]: a["verdict"] for a in case["assessments"]}


def test_demo_isolated(tmp_path):
    report = exercise(tmp_path)
    assert report["summary"] == dict(records=7, events=5, incidents=5, confirmed=4,
                                     insufficient_evidence=1, conflicting_evidence=0, confounded=0)
    assert report["execution_authorized"] is False
    assert len({i["domain"] for i in report["incidents"]}) == 4
    for private in ("Renewed", "late_delivery", "late-delivery", "P-18", "terms.md",
                    "delivery window", "total =", "Support", "sales.csv", str(tmp_path)):
        assert private not in json.dumps(report)


@pytest.mark.parametrize("pair", PAIRS, ids=[p[1] for p in PAIRS])
def test_same_failure_code_requires_real_discriminator(session, tmp_path, pair):
    no_proof = fixtures(tmp_path / "negative", False)
    for s, strong in ((session, True), (no_proof, False)):
        _, result = perform(s, pair)
        assert result["status"] == "failed" and result["steps"][0]["attempts"] == 1
        ordinary = s.snapshot()
        prior = HypothesisEngine(registry(s)).generate(ordinary)
        assert not RootCauseEngine(registry(s)).diagnose(ordinary, prior)["summary"]["confirmed"]
        report = s.diagnose(prior)
        case, = report["incidents"]
        assert case["code"] == pair[3] and case["diagnosis_confirmed"] is strong
        if strong:
            assert case["cause"]["key"] == pair[4]
        else:
            assert case["cause"] is None
        assert all(a["checks"] and a["check"] for a in case["assessments"])
        assert s.snapshot() == ordinary and not report["execution_authorized"]
        report["incidents"].clear()
        assert s.diagnose()["incidents"] == [case]


def test_saved_6b_is_not_private_source(session, previous):
    original = deepcopy(previous)
    engine = RootCauseEngine(registry(session))
    hypotheses = HypothesisEngine(registry(session)).generate(previous)
    report = engine.diagnose(previous, hypotheses)
    assert report == engine.diagnose(previous) and previous == original
    assert report["summary"]["insufficient_evidence"] == 4
    assert all(not c["diagnosis_confirmed"] and c["cause"] is None for c in report["incidents"])
    business = report["incidents"][-1]
    assert business["follow_up"] == "verified_correction"
    assert business["downstream_skips"] == ["task_4:train_classifier"]
    assert assess(business) == {"category_label_difference": "supported", "concurrent_revision": "unresolved"}
    assert all(c["checks"][0]["refs"] for i in report["incidents"] for c in i["assessments"])


@pytest.mark.parametrize("change", ["cause", "bool", "ref", "order", "version", "authority", "message"])
def test_saved_candidates_must_be_reproduced(session, previous, change):
    prior = HypothesisEngine(registry(session)).generate(previous)
    case = prior["incidents"][0]
    if change == "cause":
        case["candidates"][0]["key"] = "attacker"
    elif change == "bool":
        case["occurrences"] = True
    elif change == "ref":
        case["evidence_refs"] = ["#/records/3/events/0"]
    elif change == "order":
        case["candidates"].reverse()
    elif change == "version":
        prior["schema_version"] = 2
    elif change == "authority":
        prior["execution_authorized"] = True
    else:
        case["candidates"][0]["check"] = "Execute the correction"
    with pytest.raises(InvalidEvidence):
        RootCauseEngine(registry(session)).diagnose(previous, prior)


@pytest.mark.parametrize("part,bad", [
    ("ref", "#/steps/1/outcome"), ("facts", {"matches": 0}), ("code", "QUERY_NOT_FOUND"),
    ("attempt", True), ("step_id", "task_1:route_ticket"), ("origin", "supervisor"),
])
def test_invalid_binding_rejected(session, previous, part, bad):
    doc = deepcopy(previous)
    doc["records"][1]["events"][0][part] = bad
    with pytest.raises(InvalidEvidence):
        RootCauseEngine(registry(session)).diagnose(doc)


@pytest.mark.parametrize("choices,expected", [
    (["name", "Revenue"], "confirmed"), (["REVENUE", "Revenue"], "supported"),
    (["Revenue Scale", "valued"], "unresolved"), (["revenue"], "conflict"),
    (["Revenue", "x" * 200], "unresolved"), (["  Revenue "], "confirmed"),
])
def test_labels_are_exact_before_normalization(choices, expected):
    result = target_check({"target": "revenue"}, {"available_columns": choices})
    assert result.result == expected


@pytest.mark.parametrize("requested,choices,expected", [
    ("open-ticket", ["open_ticket"], "confirmed"), ("open", ["opened"], "unresolved"),
    ("a-b-c", ["a_b-c", "a-b_c"], "supported"), ("foo", ["foo"], "conflict"),
])
def test_category_separator_scope(requested, choices, expected):
    assert category_check({"category": requested}, {"categories": choices}).result == expected


@pytest.mark.parametrize("text,query,expected", [
    ("cost  per  order", "cost per order", "confirmed"), ("seat\tcount", "seat count", "confirmed"),
    ("cafe\u0301", "café", "confirmed"), ("three\nwords", "three words", "unresolved"),
    ("shipping", "shipment", "unresolved"), ("HELLO", "hello", "conflict"),
    ("too  soon\ntoo soon", "too soon", "conflict"), ("x" * 262145, "hello", "unresolved"),
])
def test_search_does_not_broaden_scope(text, query, expected):
    assert phrase_check(text, query).result == expected


@pytest.mark.parametrize("source,line,expected", [
    ("value = (5", 1, "confirmed"), ("v = [1,\n2,", 1, "confirmed"),
    ("# (\ndata = {", 2, "confirmed"), ("data = {", 2, "conflict"),
    ("x = ')'", 1, "conflict"), ("print('[') # (", 1, "conflict"),
    ("x = [)", 1, "unresolved"), ("if True\n  pass", 1, "unresolved"),
    ("value = ", 1, "unresolved"), ("x" * 65537, 1, "unresolved"),
])
def test_syntax_requires_both_checks(source, line, expected):
    assert syntax_check(source, line).result == expected


def test_does_not_execute_snippet(tmp_path):
    marker = tmp_path / "ran"
    src = f"open({str(marker)!r}, 'w')\nvar = ["
    assert syntax_check(src, 2).result == "confirmed"
    assert syntax_check(src.splitlines()[0], 1).result == "conflict"
    assert not marker.exists()


def test_no_silent_replay_or_file_reopen(session, tmp_path, monkeypatch):
    perform(session, PAIRS[2])
    (tmp_path / "local/documents/playbook.md").unlink()
    def unexpected(*args, **kwargs):
        pytest.fail("Unexpected access")
    monkeypatch.setattr(session.service, "execute", unexpected)
    monkeypatch.setattr(local_inputs, "_read", unexpected)
    assert session.diagnose()["incidents"][0]["cause"]["key"] == "phrase_difference"
    assert not session._pending


def test_success_is_not_a_diagnosis(session):
    _, result = perform(session, ("Search document playbook.md for terms", "search_document",
                                  {"document": "playbook.md", "query": "terms"}))
    assert result["verified"] is True
    assert session.diagnose()["incidents"] == []


def test_no_approval_no_probe(session, monkeypatch):
    monkeypatch.setattr(local_inputs, "_read", lambda *_: pytest.fail("Read without approval"))
    _, result = perform(session, PAIRS[2], approve=False)
    assert result["status"] == "blocked" and not session.diagnose()["summary"]["confirmed"]


def test_dependency_stops_propagate_separately(session):
    _, result = perform(session, PAIRS[2], PAIRS[1], PAIRS[3])
    case, = session.diagnose()["incidents"]
    assert case["downstream_skips"] == ["task_2:inspect_module", "task_3:route_ticket"]
    assert [row["attempts"] for row in result["steps"]] == [1, 0, 0]
    assert case["cause"]["key"] == "phrase_difference"


def test_observer_exception_is_nonfatal(tmp_path):
    root = tmp_path / "failure"
    config = Config(root)
    config.initialize()
    (root / "documents").mkdir()
    (root / "documents/doc.md").write_text("Not present", encoding="utf-8")
    def fail(*_):
        raise RuntimeError("private diagnostic exception")
    service = domains.build_coordinator(config, read_failure_observer=fail)
    req = "Search document doc.md for details"
    plan = domains.preview_tasks(service, req, [{"source": req, "capability": "search_document",
        "arguments": {"document": "doc.md", "query": "details"}}])
    outcome = service.execute(plan["plan"], objective=req, approval=ExecutionApproval(plan["plan_sha256"]))
    assert outcome["steps"][0]["outcome"]["failure_code"] == "QUERY_NOT_FOUND"
    assert "private diagnostic" not in json.dumps(outcome)


@pytest.mark.parametrize("mode,expected", [
    ("same", "confirmed"), ("changed", "confounded"), ("inconsistent", "conflicting_evidence")])
def test_verified_revision_respects_context(session, tmp_path, mode, expected):
    repair, _ = perform(session, PAIRS[3])
    revised = repair.propose("late_delivery")
    assert revised["status"] == "review_required" and not revised["execution_authorized"]
    session.record("repair_preview", revised)
    if mode == "changed":
        (tmp_path / "local/business/routing.json").write_text(
            '{"late_delivery":{"queue":"OtherTeam","response_hours":4}}', encoding="utf-8")
    done = repair.resume(reviewed_sha256=revised["repair_sha256"])
    assert done["verified"] and not done["steps"][0]["outcome"]["result"]["dispatched"]
    if mode == "inconsistent":
        done["steps"][0]["verification"]["sha256"] = "f" * 64
    session.record("continuation", done, revised["remaining_plan"])
    case, = session.diagnose()["incidents"]
    assert case["status"] == expected
    assert assess(case)["concurrent_revision"] == {
        "same": "contradicted", "changed": "supported", "inconsistent": "conflict"}[mode]
    assert case["diagnosis_confirmed"] == (mode == "same")
    assert case["follow_up_ref"] == "#/records/2/steps/0"
    assert case["assessments"][-1]["checks"][0]["refs"] == [
        "#/records/0/events/0", "#/records/2/steps/0"]


def test_failure_capture_matches_id_and_is_isolated(session, tmp_path):
    other = fixtures(tmp_path / "other", False)
    plan = preview(session, PAIRS[2])
    args = dict(objective=plan["plan"]["objective"], approval=ExecutionApproval(plan["plan_sha256"]))
    a = session.service.execute(plan["plan"], **args)
    b = other.service.execute(plan["plan"], **args)
    assert a["steps"][0]["outcome"]["failure_id"] != b["steps"][0]["outcome"]["failure_id"]
    session.record("execution", b, plan["plan"])
    other.record("execution", a, plan["plan"])
    assert not session.diagnose()["summary"]["confirmed"]
    assert not other.diagnose()["summary"]["confirmed"]


def test_tampered_plan_cannot_reuse_observation(session):
    report = preview(session, PAIRS[2])
    plan = report["plan"]
    result = session.service.execute(plan, objective=plan["objective"],
                                     approval=ExecutionApproval(report["plan_sha256"]))
    plan["steps"][0]["arguments"]["query"] = "changed"
    session.record("execution", result, plan)
    case, = session.diagnose()["incidents"]
    assert case["code"] == "inconsistent_record" and not case["diagnosis_confirmed"]


@pytest.mark.parametrize("number,persistent,first", [
    (errno.EBUSY, "persistent_contention", "resource_contention"),
    (errno.ETIMEDOUT, "persistent_latency", "read_latency")])
@pytest.mark.parametrize("fault_count", [1, 2])
def test_transient_symptoms_do_not_prove_a_lock_holder(session, monkeypatch, number, persistent, first, fault_count):
    read = local_inputs._read
    remaining = iter(range(fault_count))
    def simulate(*args):
        if next(remaining, None) is not None:
            raise OSError(number, "private fault")
        return read(*args)
    monkeypatch.setattr(local_inputs, "_read", simulate)
    _, result = perform(session, ("Search document playbook.md for terms", "search_document",
                                  {"document": "playbook.md", "query": "terms"}), retries=1)
    incident, *others = session.diagnose()["incidents"]
    assert not incident["diagnosis_confirmed"] and assess(incident)[first] == "supported"
    if fault_count == 2:
        assert assess(incident)[persistent] == "supported"
        stop, = others
        assert stop["cause"]["key"] == "retry_cap" and stop["cause"]["scope"] == "supervisor_stop"
        assert stop["preceding_event_ref"] == incident["evidence_refs"][-1]
        assert result["verified"] is False
    else:
        assert not others and result["verified"]
        assert assess(incident)["short_lived_obstruction"] == "supported"


@pytest.mark.parametrize("allowed,verdict", [(0, "confirmed"), (1, "supported")])
def test_insufficient_budget_is_distinct_from_consumption(session, allowed, verdict):
    session.service.budget = RunBudget(allowed)
    perform(session, PAIRS[3], PAIRS[1])
    case, = session.diagnose()["incidents"]
    assert case["budget"]["calls_used"] == 0 and assess(case)["call_capacity"] == verdict


def test_saved_cli_real_reports(tmp_path, previous, session, capsys):
    a, b, out = (tmp_path / name for name in ("6b.json", "6c.json", "6d.json"))
    a.write_text(json.dumps(previous), encoding="utf-8")
    b.write_text(json.dumps(HypothesisEngine(registry(session)).generate(previous)), encoding="utf-8")
    assert main([str(a), "--hypotheses", str(b), "--output", str(out)]) == 0
    assert json.loads(capsys.readouterr().out) == json.loads(out.read_text(encoding="utf-8"))
    before = out.read_bytes()
    for dest in (a, b, out, tmp_path / "local/inside.json", tmp_path / "wrong.txt"):
        with pytest.raises(SystemExit, match="2"):
            main([str(a), "--output", str(dest)])
    assert out.read_bytes() == before


@pytest.mark.parametrize("bad", ["null", "[]", '{"x":1,"x":1}', "NaN", '{"secret":true}', " " * (MAX_BYTES + 1)])
def test_saved_inputs_reject_invalid_json(tmp_path, previous, bad, capsys):
    a, b = tmp_path / "good.json", tmp_path / "other.json"
    a.write_text(json.dumps(previous), encoding="utf-8")
    b.write_text(bad, encoding="utf-8")
    for argv in ([str(a), "--hypotheses", str(b)], [str(b)]):
        with pytest.raises(SystemExit, match="2"):
            main(argv)
        assert "secret" not in capsys.readouterr().err


def dispatch_args(tmp_path, capsys):
    text, name, args, *_ = PAIRS[2]
    path, saved = tmp_path / "tasks.json", tmp_path / "saved.json"
    path.write_text(json.dumps([dict(source=text, capability=name, arguments=args)]), encoding="utf-8")
    assert domains.main([text, "--tasks-file", str(path), "--save-plan", str(saved)]) == 0
    report = json.loads(capsys.readouterr().out)
    return [text, "--plan-file", str(saved), "--execute", "--expected-sha256", report["plan_sha256"]]


def test_domain_cli_opt_in_preserves_execution_and_both_reports(session, tmp_path, capsys):
    args = dispatch_args(tmp_path, capsys)
    assert domains.main(args) == 2
    original = json.loads(capsys.readouterr().out)
    evidence, diagnosis = tmp_path / "history.json", tmp_path / "causes.json"
    assert domains.main(args + ["--diagnosis-file", str(diagnosis), "--evidence-file", str(evidence)]) == 2
    actual = json.loads(capsys.readouterr().out)
    for k in ("reason", "verified", "plan_sha256", "status", "failed_step_id"):
        assert actual[k] == original[k]
    assert actual["steps"][0]["attempts"] == 1 and original.keys() == actual.keys()
    current = json.loads(diagnosis.read_text(encoding="utf-8"))
    assert current["incidents"][0]["cause"]["key"] == "phrase_difference"
    assert current["incidents"][0]["evidence_refs"] == ["#/records/1/events/0"]
    redacted = json.loads(evidence.read_text(encoding="utf-8"))
    assert redacted["records"][1]["run_id"] == actual["run_id"]
    assert not RootCauseEngine(registry(session)).diagnose(redacted)["summary"]["confirmed"]


def test_diagnosis_destination_checked_before_dispatch(session, tmp_path, capsys, monkeypatch):
    args = dispatch_args(tmp_path, capsys)
    monkeypatch.setattr(domains, "_run", lambda *_: pytest.fail("dispatched before checking destination"))
    for name in ("saved.json", "local/bad.json", "bad.out"):
        with pytest.raises(SystemExit, match="2"):
            domains.main(args + ["--diagnosis-file", str(tmp_path / name)])
    same = str(tmp_path / "same.json")
    with pytest.raises(SystemExit, match="2"):
        domains.main(args + ["--diagnosis-file", same, "--evidence-file", same])


def test_diagnostic_export_failure_never_redispatches(session, tmp_path, capsys, monkeypatch):
    args = dispatch_args(tmp_path, capsys)
    def fail(*_):
        raise ValueError("sensitive")
    monkeypatch.setattr(DiagnosticSession, "diagnose", fail)
    assert domains.main(args + ["--diagnosis-file", str(tmp_path / "export.json")]) == 2
    output = capsys.readouterr()
    assert "export failed" in output.err and "sensitive" not in output.err
    assert json.loads(output.out)["steps"][0]["attempts"] == 1
    assert len(list((tmp_path / "local/logs").iterdir())) == 1


@pytest.mark.parametrize("idx,corrected", [(2, "Invoices"), (3, "returns")])
def test_verified_controlled_field_change_can_supply_the_missing_evidence(tmp_path, idx, corrected):
    session = fixtures(tmp_path / "work", False)
    repair, _ = perform(session, PAIRS[idx])
    assert not session.diagnose()["summary"]["confirmed"]
    revised = repair.propose(corrected)
    assert revised["status"] == "review_required"
    session.record("repair_preview", revised)
    done = repair.resume(reviewed_sha256=revised["repair_sha256"])
    assert done["verified"]
    session.record("continuation", done, revised["remaining_plan"])
    case, = session.diagnose()["incidents"]
    assert case["cause"]["mechanism"] == "reviewed_field_matched_identical_resource_bytes"
    assert assess(case)["concurrent_revision"] == "contradicted"
    assert corrected not in json.dumps(case)
    assert not RootCauseEngine(registry(session)).diagnose(session.snapshot())["summary"]["confirmed"]


def test_non_supervisor_report_cannot_prove_exhaustion(session):
    session.record("preview", {"schema_version": 1, "status": "blocked", "reason": "call_budget_exceeded",
                               "budget": {"max_calls": 0, "calls_used": 0, "retries_used": 0, "max_retries": 0}})
    case, = session.diagnose()["incidents"]
    assert not case["diagnosis_confirmed"]


def test_syntax_failure_disagreement_prevents_confirmation(session):
    text = "Check Python syntax of total = (3"
    report = preview(session, (text, "check_python_syntax", {"source": "total = (3"}))
    plan = report["plan"]
    result = session.service.execute(plan, objective=text, approval=ExecutionApproval(report["plan_sha256"]))
    result["steps"][0]["outcome"]["evidence"]["line"] = 9
    session.record("execution", result, plan)
    case, = session.diagnose()["incidents"]
    assert case["status"] == "conflicting_evidence" and case["cause"] is None
    assert assess(case)["incomplete_expression"] == "conflict"


def test_local_probes_are_distinguished_from_importable_evidence(session):
    perform(session, PAIRS[0])
    case, = session.diagnose()["incidents"]
    a, b = case["assessments"]
    assert a["checks"][0]["source"] == "local_check"
    assert b["checks"][0]["source"] == "timeline"
    with pytest.raises(InvalidEvidence):
        RootCauseEngine(registry(session)).diagnose(session.diagnose())


def test_no_partial_diagnosis_if_evidence_exists(session, tmp_path, capsys):
    args = dispatch_args(tmp_path, capsys)
    old = tmp_path / "old.json"
    old.write_text("existing evidence", encoding="utf-8")
    fresh = tmp_path / "fresh.json"
    with pytest.raises(SystemExit, match="2"):
        domains.main(args + ["--evidence-file", str(old), "--diagnosis-file", str(fresh)])
    assert old.read_text(encoding="utf-8") == "existing evidence" and not fresh.exists()
    assert not list((tmp_path / "local/logs").iterdir())
