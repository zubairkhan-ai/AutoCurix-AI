"""Exercise the observer using real plans, tools, approvals and verifier decisions."""
from copy import deepcopy
from dataclasses import replace
import errno
import json
from uuid import uuid4

import pytest

from PhoenixAI_6B_Demo import exercise
from phoenix import domains, evidence, local_inputs
from phoenix.capabilities import Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import RunBudget
from phoenix.evidence import EvidenceRecorder
from phoenix.evidence_rules import Rule, classify, rules_for
from phoenix.execution import ExecutionApproval


def task(name, text, **args):
    return {"source": text, "capability": name, "arguments": args}


CODE = task("inspect_module", "Inspect module private.py", module="private.py")
SEARCH = task("search_document", "Search document brief.md for stock", document="brief.md", query="stock")
ROUTE = task("route_ticket", "Route ticket ZZ-314 with category lostparcel", ticket="ZZ-314", category="lostparcel")
TRAIN = task("train_classifier", "Train a classifier on stock.csv with target hiddenlabel",
             file_name="stock.csv", target="hiddenlabel")


@pytest.fixture
def config(tmp_path, monkeypatch):
    root = tmp_path / "agent"
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(root))
    cfg = Config(root)
    cfg.initialize()
    for folder in ("documents", "sources", "business"):
        (root / folder).mkdir()
    (root / "sources/private.py").write_text("class SecretSymbol: pass", encoding="utf-8")
    (root / "documents/brief.md").write_text("SecretText stock", encoding="utf-8")
    (root / "business/routing.json").write_text(
        json.dumps({"dispatch": {"queue": "SecretQueue", "response_hours": 5}}), encoding="utf-8")
    (root / "datasets/stock.csv").write_text("index,privatevalue\n1,0\n2,1\n", encoding="utf-8")
    return cfg


@pytest.fixture
def service(config):
    return domains.build_coordinator(config, use_memory=True)


def planned(service, *tasks, connector="and then "):
    actions = [{**t, "source": (connector if i else "") + t["source"]} for i, t in enumerate(tasks)]
    objective = " ".join(a["source"] for a in actions)
    report = domains.preview_tasks(service, objective, actions)
    assert report["status"] in ("valid", "review_required"), report
    return report["plan"], ExecutionApproval(report["plan_sha256"], dependencies_reviewed=len(tasks) > 1)


def result_for(service, *tasks, retry=False, connector="and then "):
    plan, approval = planned(service, *tasks, connector=connector)
    if retry:
        approval = replace(approval, recovery=RecoveryPolicy((plan["steps"][0]["id"],)))
    return plan, service.execute(plan, objective=plan["objective"], approval=approval)


def observe(service, plan, result):
    before = deepcopy((plan, result))
    observer = EvidenceRecorder(service.executor.validator.registry)
    observer.record("execution", result, plan)
    assert before == (plan, result)
    exported = observer.snapshot()
    assert exported["execution_authorized"] is False
    record, = exported["records"]
    return record


def test_four_domain_demo_preserves_original_after_correction(tmp_path):
    observer = exercise(tmp_path)
    report = observer.snapshot()
    assert report["event_counts"] == {"input": 3, "syntax": 1}
    first, review, done = report["records"][-3:]
    assert [s["domain"] for s in first["steps"]] == [
        "software_engineering", "research_assistant", "business_automation", "data_science"]
    assert [s["artifact_verified"] for s in first["steps"]] == [True, True, False, False]
    assert first["steps"][-1]["impact"] == "downstream"
    assert review["reused_count"] == done["reused_count"] == 2
    assert review["original_run_id"] == done["original_run_id"] == first["run_id"]
    assert done["resolution"] == "verified_correction"
    assert first["events"][0]["code"] == "UNKNOWN_TICKET_CATEGORY"
    assert first["history"] == {"prior_failures": 0, "verified_corrections": 0}
    assert not any(w in json.dumps(report) for w in (
        "intake.py", "retuns", "returns", "purchased", "handbook", "CustomerCare", "CX-208", "total ="))
    first["events"].clear()
    assert observer.snapshot()["records"][-3]["events"]


@pytest.mark.parametrize("action,category,code,field", [
    (TRAIN, "input", "TARGET_NOT_FOUND", "target"),
    (ROUTE, "input", "UNKNOWN_TICKET_CATEGORY", "category"),
    (task("search_document", "Search document brief.md for deficit", document="brief.md", query="deficit"),
     "input", "QUERY_NOT_FOUND", "query"),
    (task("inspect_module", "Inspect module absent.py", module="absent.py"), "input", "MODULE_NOT_FOUND", "module"),
    (task("check_python_syntax", "Check Python syntax of private =", source="private ="),
     "syntax", "PYTHON_SYNTAX_ERROR", "source"),
    (task("train_regressor", "Train a regressor on absent.csv with target price",
          file_name="absent.csv", target="price"), "input", "DATASET_NOT_FOUND", "file_name"),
    (task("search_document", "Search document absent.md for key", document="absent.md", query="key"),
     "input", "DOCUMENT_NOT_FOUND", "document"),
])
def test_real_permanent_failures(service, action, category, code, field):
    plan, result = result_for(service, action)
    report = observe(service, plan, result)
    event, = report["events"]
    assert report["status"] == "failed" and not report["verified"]
    assert (event["category"], event["code"], event["field"]) == (category, code, field)
    assert event["attempt"] == 1 and event["ref"] == "#/steps/0/outcome"
    assert event["step_id"] == plan["steps"][0]["id"]
    assert not any(v in json.dumps(report) for v in action["arguments"].values())


@pytest.mark.parametrize("payload,expected", [(None, "ROUTING_POLICY_MISSING"), ("{", "INVALID_ROUTING_POLICY")])
def test_configuration_is_not_user_error(config, service, payload, expected):
    policy = config.workspace / "business/routing.json"
    if payload is None:
        policy.unlink()
    else:
        policy.write_text(payload, encoding="utf-8")
    event, = observe(service, *result_for(service, ROUTE))["events"]
    assert (event["category"], event["code"]) == ("configuration", expected)


@pytest.mark.parametrize("granted,busy,codes,verified", [
    (False, 1, ["TEMPORARY_EXECUTION"], False),
    (True, 1, ["TEMPORARY_EXECUTION"], True),
    (True, 2, ["TEMPORARY_EXECUTION", "TEMPORARY_EXECUTION", "retry_budget_exhausted"], False),
])
def test_transient_history_kept_even_after_recovery(service, monkeypatch, granted, busy, codes, verified):
    waits = []
    service.sleeper = waits.append
    read = local_inputs._read

    def inject(*args):
        nonlocal busy
        if busy:
            busy -= 1
            raise OSError(errno.EBUSY, "private diagnostic")
        return read(*args)

    monkeypatch.setattr(local_inputs, "_read", inject)
    r = observe(service, *result_for(service, SEARCH, retry=granted))
    assert [e["code"] for e in r["events"]] == codes
    assert r["verified"] is verified
    assert r["events"][0]["facts"] == {"io_condition": "resource_busy"}
    assert r["budget"]["retries_used"] == int(granted)
    assert waits == [0.2] * int(granted)
    assert r["steps"][0]["attempts"] == int(granted) + 1
    assert r["events"][0]["ref"] == ("#/steps/0/prior_failures/0" if granted else "#/steps/0/outcome")
    if verified:
        assert r["resolution"] == "recovered_after_retry"
    elif granted:
        assert r["events"][-1]["category"] == "budget" and r["events"][1]["attempt"] == 2
    assert "private" not in json.dumps(r)


def test_verifier_rejection_is_not_a_tool_failure(service, monkeypatch):
    reg = service.executor.validator.registry
    invoke = reg.invoke

    def fake(*args, **kwargs):
        result = invoke(*args, **kwargs)
        result["result"]["matching_lines"] = 999
        return result

    monkeypatch.setattr(reg, "invoke", fake)
    r = observe(service, *result_for(service, SEARCH))
    event, = r["events"]
    assert (event["origin"], event["category"], event["code"]) == ("verifier", "verification", "result_mismatch")
    assert event["ref"] == "#/steps/0/verification"
    assert not r["verified"] and not r["steps"][0]["artifact_verified"]


def test_no_implicit_authority_and_no_dispatch(config, service):
    plan, _ = planned(service, SEARCH)
    result = service.execute(plan, objective=plan["objective"])
    r = observe(service, plan, result)
    assert r["status"] == "blocked" and r["events"][0]["category"] == "approval"
    assert not r["steps"] and not list((config.workspace / "logs").iterdir())


@pytest.mark.parametrize("budget,stop", [(RunBudget(0), "call_budget_exceeded"),
                                         (RunBudget(max_seconds=0), "time_budget_exhausted")])
def test_preflight_limit_records_no_tool_attempt(config, budget, stop):
    service = domains.build_coordinator(config, budget=budget)
    r = observe(service, *result_for(service, CODE))
    event, = r["events"]
    assert (event["category"], event["code"]) == ("budget", stop)
    assert r["steps"] == []


def test_success_does_not_create_incidents_or_disclose_outputs(service):
    r = observe(service, *result_for(service, SEARCH, CODE))
    assert r["events"] == [] and r["resolution"] == "verified"
    assert all(s["verified"] and s["artifact_verified"] for s in r["steps"])
    assert not any(word in json.dumps(r) for word in (
        "brief.md", "SecretText", "stock", "private.py", "SecretSymbol", "sha256", "arguments", "objective"))


def test_transitive_impact_and_no_false_dependency(service):
    chained = observe(service, *result_for(service, ROUTE, SEARCH, CODE))
    assert [s.get("impact") for s in chained["steps"]] == [None, "downstream", "downstream"]
    # Two independent operations within a single validated task have no parent edge.
    plan, _ = planned(service, ROUTE, SEARCH, connector="and ")
    plan["tasks"] = [dict(plan["tasks"][0], source=plan["objective"])]
    plan["steps"][1].update(task_id="task_1", id="task_1:search_document")
    plan["unresolved_dependency_boundaries"] = []
    preview = service.executor.validator.validate(plan, objective=plan["objective"])
    assert preview["reviews"] == [{"code": "dependency_review"}]
    approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
    result = service.execute(plan, objective=plan["objective"], approval=approval)
    assert observe(service, plan, result)["steps"][1]["impact"] == "not_reached"
    unresolved = observe(service, *result_for(service, ROUTE, SEARCH, connector="and "))
    assert not unresolved["steps"] and unresolved["events"][0]["code"] == "unresolved_review"


@pytest.mark.parametrize("bad", [
    {"category": "EXECUTION"}, {"stage": "dispatch"}, {"schema_version": True}, {"retryable": True},
    {"tool": "search_document"}, {"failure_id": "invalid"}, {"evidence": {}}, {"result": {}},
    {"evidence": {"requested": "lostparcel", "categories": ["lostparcel"]}},
    {"evidence": {"requested": "lostparcel", "categories": ["new", "new"]}},
    {"evidence": {"requested": "other", "categories": ["dispatch"]}},
])
def test_conflicting_evidence_never_confidently_classified(service, bad):
    plan, result = result_for(service, ROUTE)
    result["steps"][0]["outcome"].update(bad)
    r = observe(service, plan, result)
    event, = r["events"]
    assert event["category"] == "unknown" and event["code"] == "inconsistent_evidence"
    assert "lostparcel" not in json.dumps(r)


def test_private_unknown_failures_and_nested_raw_fields_are_not_exported(service):
    plan, result = result_for(service, TRAIN)
    outcome = result["steps"][0]["outcome"]
    secret = "SECRET_DIAGNOSTIC"
    outcome.update(failure_code=secret, error=secret, recovery_candidates=[secret], evidence={"path": secret})
    result.update(diagnosis={"next_action": secret}, other=secret)
    record = observe(service, plan, result)
    assert record["events"][0]["code"] == "unrecognized_failure"
    assert secret not in json.dumps(record)


@pytest.mark.parametrize("update", [
    {"column_count": True}, {"available_columns": ["index", "hiddenlabel"]},
    {"column_count": 1234}, {"requested_target": "different"},
])
def test_no_false_missing_target_from_partial_or_contradictory_columns(service, update):
    plan, result = result_for(service, TRAIN)
    result["steps"][0]["outcome"]["evidence"].update(update)
    assert observe(service, plan, result)["events"][0]["category"] == "unknown"


@pytest.mark.parametrize("part", ["plan", "row", "proof", "run", "attempts", "contract", "version"])
def test_no_verified_claim_from_unbound_result(service, part):
    plan, result = result_for(service, CODE)
    if part == "plan":
        plan["steps"][0]["arguments"]["module"] = "secretname"
    elif part == "row":
        result["steps"][0]["step_id"] = "secretname"
    elif part == "proof":
        result["steps"][0].pop("verification")
    elif part == "run":
        result["run_id"] = "secretname"
    elif part == "attempts":
        result["steps"][0]["attempts"] = True
    elif part == "contract":
        result["steps"][0]["domain"] = "secretname"
    else:
        result["schema_version"] = 2
    r = observe(service, plan, result)
    assert not r["verified"] and r["status"] == "incomplete"
    assert "secretname" not in json.dumps(r)


def test_upstream_uses_only_known_categories_and_stages(service):
    recorder = EvidenceRecorder(service.executor.validator.registry)
    for status, stage in [("invalid_llm_response", "extraction:route_ticket"), ("secretname", "secretname")]:
        recorder.record("preview", domains.blocked("upstream_blocked", upstream_status=status, stage=stage,
                                                  validation_reason="secretname"))
    a, b = recorder.snapshot()["records"]
    assert a["events"][0]["category"] == "model_response"
    assert a["events"][0]["stage"] == "extraction:route_ticket"
    assert "secretname" not in json.dumps([a, b])


def test_extra_contract_requires_explicit_versioned_rules():
    reg = CapabilityRegistry()
    reg.register(Capability(name="count_items", domain="inventory", arguments={}, description="Count items"),
                 lambda *_: pytest.fail("observer dispatched"))
    key = ("inventory", "count_items", 1)
    rule = Rule("input", "INPUT", "analysis")
    extra = {key: {"EMPTY_SHELF": rule}}
    custom = EvidenceRecorder(reg, extra_rules=extra)
    failure = dict(status="tool_failed", failure_code="EMPTY_SHELF", category="INPUT",
                   stage="analysis", failure_id=str(uuid4()), evidence={}, schema_version=1,
                   retryable=False, tool="count_items")
    step = dict(capability="count_items", domain="inventory", contract_version=1, arguments={})
    assert classify(step, failure, {key: rules_for(key)})["category"] == "unknown"
    assert classify(step, failure, custom._rules)["category"] == "input"
    with pytest.raises(ValueError):
        EvidenceRecorder(reg, extra_rules={("inventory", "count_items", 2): extra[key]})
    with pytest.raises(ValueError):
        EvidenceRecorder(reg, extra_rules={key: {"TEMPORARY_EXECUTION": rule}})


def cli_args(tmp_path, action, capsys):
    tasks, plan_file = tmp_path / "tasks.json", tmp_path / "plan.json"
    tasks.write_text(json.dumps([action]), encoding="utf-8")
    assert domains.main([action["source"], "--tasks-file", str(tasks), "--save-plan", str(plan_file)]) == 0
    report = json.loads(capsys.readouterr().out)
    return [action["source"], "--plan-file", str(plan_file), "--execute",
            "--expected-sha256", report["plan_sha256"]]


def test_cli_opt_in_keeps_original_exit_and_execution_output(config, tmp_path, capsys):
    args = cli_args(tmp_path, TRAIN, capsys)
    assert domains.main(args) == 2
    ordinary = json.loads(capsys.readouterr().out)
    assert not (tmp_path / "evidence.json").exists()
    path = tmp_path / "evidence.json"
    assert domains.main(args + ["--evidence-file", str(path)]) == 2
    observed = json.loads(capsys.readouterr().out)
    assert observed.keys() == ordinary.keys()
    for k in ("status", "reason", "route", "verified", "plan_sha256"):
        assert observed[k] == ordinary[k]
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["records"][0]["status"] == "valid"
    assert doc["records"][1]["events"][0]["code"] == "TARGET_NOT_FOUND"
    assert "hiddenlabel" not in json.dumps(doc)


@pytest.mark.parametrize("decision", ["yes", "cancel", "wrong"])
def test_reviewed_correction_cannot_be_bypassed_by_reporting(config, tmp_path, capsys, monkeypatch, decision):
    path = tmp_path / "history.json"
    args = cli_args(tmp_path, ROUTE, capsys)
    answers = []

    def answer(_):
        preview = json.loads(capsys.readouterr().out)
        answers.append(preview)
        if len(answers) == 1:
            return "" if decision == "cancel" else "dispatch"
        return preview["repair_sha256"] if decision == "yes" else "0" * 64

    monkeypatch.setattr("builtins.input", answer)
    status = domains.main(args + ["--repair", "--memory", "--evidence-file", str(path)])
    report = json.loads(path.read_text(encoding="utf-8"))
    phases = report["records"]
    assert phases[1]["events"][0]["code"] == "UNKNOWN_TICKET_CATEGORY"
    assert not any(t in json.dumps(report) for t in ("ZZ-314", "lostparcel", "dispatch", "SecretQueue", "sha256"))
    assert status == (0 if decision == "yes" else 2)
    if decision == "cancel":
        assert len(phases) == 2
    elif decision == "wrong":
        assert phases[-1]["events"][0]["code"] == "repair_approval_required"
    else:
        assert phases[-1]["verified"] and phases[-1]["resolution"] == "verified_correction"
    assert len(list((config.workspace / "logs").glob("execution_*"))) == 1 + (decision == "yes")


@pytest.mark.parametrize("name", ["exists.json", "tasks.json", "plan.json", "file.txt",
                                  "agent/business/new.json", "agent/logs/new.json", "missing/new.json"])
def test_bad_evidence_destination_refuses_before_dispatch(config, tmp_path, capsys, name):
    args = cli_args(tmp_path, CODE, capsys)
    path = tmp_path / name
    if name == "exists.json":
        path.write_text("user content", encoding="utf-8")
    original = path.read_bytes() if path.exists() else None
    with pytest.raises(SystemExit) as exc:
        domains.main(args + ["--evidence-file", str(path)])
    assert exc.value.code == 2
    assert not list((config.workspace / "logs").iterdir())
    assert original == (path.read_bytes() if path.exists() else None)


def test_plan_output_cannot_share_new_report_path(config, tmp_path):
    path = tmp_path / "out.json"
    inputs = tmp_path / "actions.json"
    inputs.write_text(json.dumps([SEARCH]), encoding="utf-8")
    with pytest.raises(SystemExit):
        domains.main([SEARCH["source"], "--tasks-file", str(inputs), "--save-plan", str(path),
                      "--evidence-file", str(path)])
    assert not path.exists()


def test_damaged_plan_is_recorded_without_any_execution(config, tmp_path, capsys):
    args = cli_args(tmp_path, CODE, capsys)
    args[-1] = "a" * 64
    path = tmp_path / "declined.json"
    assert domains.main(args + ["--evidence-file", str(path)]) == 1
    report, = json.loads(path.read_text(encoding="utf-8"))["records"]
    assert report["events"][0]["code"] == "plan_changed" and report["phase"] == "preview"
    assert not list((config.workspace / "logs").iterdir())


def test_export_io_error_does_not_redispatch(config, tmp_path, capsys, monkeypatch):
    args = cli_args(tmp_path, CODE, capsys)

    def fail(*_):
        raise OSError("sensitive path")

    monkeypatch.setattr(evidence, "write_report", fail)
    assert domains.main(args + ["--evidence-file", str(tmp_path / "failed.json")]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["verified"]
    assert "save failed" in output.err and "sensitive" not in output.err
    assert len(list((config.workspace / "logs").glob("execution_*"))) == 1


def test_audit_stop_has_precedence_even_when_tool_checked(service):
    plan, result = result_for(service, CODE)
    result.update(status="failed", verified=False, reason="journal_failure")
    report = observe(service, plan, result)
    assert report["steps"][0]["verified"] and not report["verified"]
    assert report["events"] == [{"origin": "supervisor", "category": "audit",
                                  "code": "journal_failure", "ref": "#/reason"}]


def test_workflow_cannot_be_declared_repaired_from_an_unlinked_success(service):
    plan, result = result_for(service, SEARCH)
    result["repair"] = {"status": "verified_correction", "original_run_id": uuid4().hex}
    recorder = EvidenceRecorder(service.executor.validator.registry)
    recorder.record("continuation", result, plan)
    current, = recorder.snapshot()["records"]
    assert not current["verified"] and current["status"] == "incomplete"


def test_write_conflict_keeps_existing_file_and_does_not_retry(config, service):
    output = config.workspace / "datasets/protected.csv"
    output.write_bytes(b"unchanged data")
    action = task("clean_dataset", "Clean dataset stock.csv and save as protected.csv",
                  file_name="stock.csv", output_name="protected.csv")
    plan, approval = planned(service, action)
    blocked = service.execute(plan, objective=plan["objective"], approval=approval)
    assert observe(service, plan, blocked)["events"][0]["code"] == "approval_required"
    approved = replace(approval, approved_steps=(plan["steps"][0]["id"],))
    result = service.execute(plan, objective=plan["objective"], approval=approved)
    report = observe(service, plan, result)
    assert report["events"][0]["category"] == "conflict"
    assert report["events"][0]["code"] == "OUTPUT_EXISTS"
    assert report["steps"][0]["attempts"] == 1 and report["budget"]["retries_used"] == 0
    assert output.read_bytes() == b"unchanged data"


def test_changed_document_rejects_reuse_and_does_not_report_correction(config, service):
    recorder = EvidenceRecorder(service.executor.validator.registry)
    plan, approval = planned(service, SEARCH, ROUTE)
    session = domains.repair_session(service)
    failed = session.start(plan, objective=plan["objective"], approval=approval)
    recorder.record("execution", failed, plan)
    preview = session.propose("dispatch")
    recorder.record("repair_preview", preview)
    (config.workspace / "documents/brief.md").write_text("New private text", encoding="utf-8")
    stop = session.resume(reviewed_sha256=preview["repair_sha256"])
    recorder.record("continuation", stop, preview["remaining_plan"])
    first, review, final = recorder.snapshot()["records"]
    assert first["events"][0]["code"] == "UNKNOWN_TICKET_CATEGORY"
    assert review["reused_count"] == 1
    assert final["status"] == "blocked" and not final["verified"]
    assert final["events"][0]["code"] == "artifact_changed"
    assert final["events"][0]["category"] == "integrity"
    assert final["steps"] == []


def test_supervisor_count_conflict_fails_closed(service):
    plan, result = result_for(service, CODE)
    result["budget"]["calls_used"] += 1
    record = observe(service, plan, result)
    assert record["status"] == "incomplete" and not record["verified"]


def test_incompatible_operation_cannot_claim_model_registry_error(service):
    plan, result = result_for(service, TRAIN)
    result["steps"][0]["outcome"].update(failure_code="MODEL_INTEGRITY_FAILED", stage="model_registry")
    assert observe(service, plan, result)["events"][0]["category"] == "unknown"
