"""Acceptance at the actual planner, policy, dispatch and verification boundaries."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from phoenix import coordination_demo as cli, execution, validation_demo
from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.coordination import Coordinator, RunBudget
from phoenix.dependencies import infer_dependencies
from phoenix.diagnosis import DiagnosisAgent
from phoenix.execution import ExecutionApproval, ExecutionEngine
from phoenix.failures import FailureSignal, describe_failure
from phoenix.plan_validation import PlanValidator
from phoenix.planning import PlanningEngine
from phoenix.verification import Verified, VerifierAgent


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SHARED = EXAMPLES / "validation_preview.json"
WRITE_ID = "task_1:clean_dataset"
TRAIN = ("train_classifier", "Train a classifier on survey.csv with target purchased and seed 29",
         {"file_name": "survey.csv", "target": "purchased", "seed": "29"})
SYNTAX = ("check_python_syntax", "and then check Python syntax of unit = 8", {"source": "unit = 8"})


def preview(service, *parts):
    validator = service.executor.validator
    registry = validator.registry
    catalog = {i["name"]: i for i in registry.discover()}
    tasks, steps = [], []
    for n, (name, source, entities) in enumerate(parts, 1):
        task = f"task_{n}"
        item = catalog[name]
        local = PlanningEngine(registry).plan({
            "status": "understood", "objective": source, "domains": [item["domain"]],
            "constraints": [], "questions": [], "capabilities": [{
                "domain": item["domain"], "name": name, "entities": entities,
                "permission": item["permission"], "missing_arguments": []}]})
        assert local["status"] == "planned", local
        tasks.append({"id": task, "source": source, "status": "planned"})
        steps.append({**local["steps"][0], "task_id": task, "id": task + ":" + name})
    return infer_dependencies({"schema_version": 1, "objective": " ".join(t["source"] for t in tasks),
        "constraints": [], "constraint_review_required": False, "execution_authorized": False,
        "tasks": tasks, "steps": steps, "status": "planned"}, catalog=catalog, roles=validator.roles)


def decision(service, plan, approved=(), reviewed=False):
    report = service.executor.validator.validate(plan, objective=plan["objective"])
    assert report["status"] in ("valid", "review_required"), report
    return ExecutionApproval(report["plan_sha256"], approved, reviewed)


def run(service, plan, approved=(), reviewed=False):
    return service.execute(plan, objective=plan["objective"],
                           approval=decision(service, plan, approved, reviewed))


@pytest.fixture
def local(tmp_path, monkeypatch):
    config = Config(tmp_path)
    config.initialize()
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(tmp_path))
    data = tmp_path / "datasets"
    sample = (EXAMPLES / "customers.csv").read_text(encoding="utf-8")
    (data / "survey.csv").write_text(sample, encoding="utf-8")
    (data / "invoices.csv").write_text(sample.replace("purchased", "paid", 1), encoding="utf-8")
    return config, cli.build_coordinator(config), json.loads(SHARED.read_bytes())


def history(config, result):
    path = config.workspace / "logs" / ("execution_" + result["run_id"] + ".jsonl")
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def test_real_artifact_dependency_and_repeat_conflict(local):
    config, service, plan = local
    original = deepcopy(plan)
    first = run(service, plan, (WRITE_ID,), True)
    assert first["status"] == "succeeded" and first["route"] == "complete", first
    assert first["diagnosis"] is None and first["budget"]["calls_used"] == 2
    assert first["approval_scope"] == {"approved_steps": [WRITE_ID], "dependencies_reviewed": True}
    clean, fit = first["steps"]
    assert clean["verification"]["code"] == "cleaned_csv"
    assert fit["verification"]["code"] == "classification_holdout"
    assert fit["depends_on"] == [WRITE_ID] and fit["attempts"] == 1
    assert fit["evidence_refs"] == ["#/steps/1/outcome", "#/steps/1/verification"]
    assert first["objective"] == plan["objective"] and plan == original
    events = history(config, first)
    assert [e["event"] for e in events].count("step_verified") == 2
    assert all(v not in json.dumps(events) for v in ("invoices.csv", "paid", "accuracy", "tidy.csv"))
    output = config.workspace / "datasets" / "tidy.csv"
    before = output.read_bytes()
    again = run(service, plan, (WRITE_ID,), True)
    assert again["run_id"] != first["run_id"]
    assert again["route"] == "review_existing_output" and again["budget"]["calls_used"] == 1
    assert again["steps"][1]["attempts"] == 0 and output.read_bytes() == before
    assert again["diagnosis"]["retry_authorized"] is False


def test_missing_target_preserves_good_write_and_never_substitutes(local):
    config, service, plan = local
    folder = config.workspace / "datasets"
    (folder / "invoices.csv").write_bytes((folder / "survey.csv").read_bytes())
    result = run(service, plan, (WRITE_ID,), True)
    assert result["reason"] == "tool_failed"
    assert result["route"] == "request_target_correction"
    assert result["diagnosis"]["probable_cause"] == "requested_target_absent"
    assert result["diagnosis"]["evidence_refs"][-1] == "#/steps/1/outcome"
    assert result["steps"][0]["verification"]["status"] == "passed"
    failure = result["steps"][1]["outcome"]
    assert failure["evidence"]["requested_target"] == "paid"
    assert "purchased" in failure["evidence"]["available_columns"]
    assert (folder / "tidy.csv").is_file() and result["budget"]["retries_used"] == 0


def test_missing_file_skips_dependent_and_does_not_write(local):
    config, service, plan = local
    (config.workspace / "datasets" / "invoices.csv").unlink()
    result = run(service, plan, (WRITE_ID,), True)
    assert result["route"] == "request_dataset"
    assert [s["attempts"] for s in result["steps"]] == [1, 0]
    assert not (config.workspace / "datasets" / "tidy.csv").exists()


@pytest.mark.parametrize("case,reason", [
    ("none", "execution_approval_required"), ("forged", "invalid_approval"),
    ("digest", "plan_changed"), ("review", "dependency_review_required"),
    ("missing_write", "approval_required"), ("extra_write", "invalid_step_approval"),
    ("tampered", "authorization_violation"), ("changed", "objective_mismatch"),
    ("constraint", "unresolved_review"),
])
def test_authority_and_validation_are_not_weakened(local, case, reason):
    config, service, plan = local
    if case == "constraint":
        plan.update(constraints=["invoices.csv"], constraint_review_required=True)
    approval = decision(service, plan, (WRITE_ID,), True)
    objective = plan["objective"]
    if case == "none": approval = None
    if case == "forged": approval = {"execution_authorized": True}
    if case == "digest": approval = ExecutionApproval("f"*64, (WRITE_ID,), True)
    if case == "review": approval = ExecutionApproval(approval.plan_sha256, (WRITE_ID,))
    if case == "missing_write": approval = ExecutionApproval(approval.plan_sha256, (), True)
    if case == "extra_write": approval = ExecutionApproval(approval.plan_sha256, (WRITE_ID, "all"), True)
    if case == "changed": objective += " Extra."
    if case == "tampered": plan["execution_authorized"] = True
    result = service.execute(plan, objective=objective, approval=approval)
    assert result["reason"] == reason and result["status"] == "blocked"
    assert result["execution_authorized"] is False and result["budget"]["calls_used"] == 0
    assert not list((config.workspace / "logs").iterdir())
    assert not (config.workspace / "datasets" / "tidy.csv").exists()


@pytest.mark.parametrize("calls,seconds,reason", [
    (0, 5, "call_budget_exceeded"), (1, 60, "call_budget_exceeded"), (2, 0, "time_budget_exhausted")])
def test_insufficient_budget_refuses_whole_plan_before_partial_write(local, calls, seconds, reason):
    config, _, plan = local
    service = cli.build_coordinator(config, budget=RunBudget(calls, seconds))
    result = run(service, plan, (WRITE_ID,), True)
    assert result["reason"] == reason and result["route"] == "review_budget"
    assert not list((config.workspace / "logs").iterdir())
    assert not (config.workspace / "datasets" / "tidy.csv").exists()


@pytest.mark.parametrize("calls,seconds", [(True, 1), (1.5, 1), (-1, 2), (49, 2), (2, -2),
                                            (2, False), (2, float("inf")), (2, float("nan"))])
def test_invalid_budgets(calls, seconds):
    with pytest.raises(ValueError):
        RunBudget(calls, seconds)


def test_real_cross_domain_and_no_code_execution(local, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _, service, _ = local
    source = "open('unexpected', 'w')"
    plan = preview(service, TRAIN, (SYNTAX[0], "and then check Python syntax of " + source, {"source": source}))
    result = run(service, plan, reviewed=True)
    assert result["status"] == "succeeded", result
    assert result["steps"][0]["outcome"]["result"]["seed"] == 29
    assert result["steps"][1]["verification"] == {"status": "passed", "code": "syntax_tree"}
    assert not (tmp_path / "unexpected").exists()


def test_syntax_failure_is_evidence_not_an_instruction(local):
    config, service, _ = local
    plan = preview(service, ("check_python_syntax", "Check Python syntax of choice =", {"source": "choice ="}),
                   ("clean_dataset", "and then clean dataset survey.csv and save as other.csv",
                    {"file_name": "survey.csv", "output_name": "other.csv"}))
    result = run(service, plan, ("task_2:clean_dataset",), True)
    assert result["route"] == "request_source_correction"
    assert result["steps"][0]["outcome"]["evidence"]["line"] == 1
    assert result["steps"][1]["status"] == "skipped"
    assert not (config.workspace / "datasets" / "other.csv").exists()


def intercept(service, monkeypatch, transform):
    registry = service.executor.validator.registry
    call = registry.invoke
    calls = []

    def invoke(name, args, **kw):
        calls.append(name)
        result = call(name, args, **kw)
        transform(result)
        return result

    monkeypatch.setattr(registry, "invoke", invoke)
    return calls


@pytest.mark.parametrize("change", ["missing", "out_of_range", "boolean", "inconsistent", "wrong_seed"])
def test_semantic_failure_stops_before_second_tool(local, change, monkeypatch):
    config, service, _ = local
    plan = preview(service, TRAIN, SYNTAX)

    def edit(outcome):
        r = outcome["result"]
        if change == "missing": del r["accuracy"]
        if change == "out_of_range": r["accuracy"] = 1.01
        if change == "boolean": r["macro_f1"] = False
        if change == "inconsistent": r["accuracy"] = 0.12345
        if change == "wrong_seed": r["seed"] += 1

    calls = intercept(service, monkeypatch, edit)
    result = run(service, plan, reviewed=True)
    assert calls == ["train_classifier"] and result["reason"] == "verification_failed"
    assert result["steps"][0]["outcome"]["status"] == "ok"
    assert result["steps"][0]["verification"]["status"] == "failed"
    assert result["steps"][1]["status"] == "skipped"
    assert history(config, result)[-2]["event"] == "verification_failed"


@pytest.mark.parametrize("fault", ["wrong_file", "no_file", "swapped_content"])
def test_artifact_must_exist_with_the_requested_name_and_content(local, monkeypatch, fault):
    config, service, plan = local
    path = config.workspace / "datasets" / "tidy.csv"

    def edit(outcome):
        if fault == "wrong_file":
            outcome["result"]["output"] = "invoices.csv"
        elif fault == "no_file":
            path.unlink()
        else:
            path.write_bytes(path.read_bytes().replace(b"paid", b"fake"))

    calls = intercept(service, monkeypatch, edit)
    result = run(service, plan, (WRITE_ID,), True)
    assert calls == ["clean_dataset"] and result["reason"] == "verification_failed"
    assert result["route"] == "inspect_outputs"


def test_file_changed_after_verification_is_not_consumed(local, monkeypatch):
    config, service, plan = local
    original = execution._event

    def edit(stream, event, **fields):
        original(stream, event, **fields)
        if event == "step_succeeded":
            (config.workspace / "datasets" / "tidy.csv").write_bytes(b"changed")

    monkeypatch.setattr(execution, "_event", edit)
    result = run(service, plan, (WRITE_ID,), True)
    assert result["reason"] == "artifact_changed"
    assert result["stopped_before_step_id"] == plan["steps"][1]["id"]
    assert result["steps"][1]["attempts"] == 0 and result["budget"]["calls_used"] == 1


def test_elapsed_limit_retains_a_write_and_prevents_next_call(local, monkeypatch):
    config, service, plan = local
    now = [0]
    service.clock = lambda: now[0]
    calls = intercept(service, monkeypatch, lambda _: now.__setitem__(0, 301))
    result = run(service, plan, (WRITE_ID,), True)
    assert result["route"] == "review_budget" and calls == ["clean_dataset"]
    assert result["steps"][0]["verification"]["outcome_check"] == "cleaned_csv"
    assert (config.workspace / "datasets" / "tidy.csv").is_file()


def test_verification_journal_failure_never_dispatches_next_step(local, monkeypatch):
    config, service, plan = local
    original = execution._event

    def fail(stream, event, **fields):
        if event == "step_verified":
            raise OSError("secret")
        original(stream, event, **fields)

    monkeypatch.setattr(execution, "_event", fail)
    result = run(service, plan, (WRITE_ID,), True)
    assert result["reason"] == "journal_failure" and result["diagnosis"]["category"] == "audit"
    assert result["budget"]["calls_used"] == 1 and "secret" not in json.dumps(result)
    assert (config.workspace / "datasets" / "tidy.csv").is_file()


def research(tmp_path, check, error=None):
    registry = CapabilityRegistry()
    calls = []

    def measure(args):
        calls.append(args.copy())
        if error:
            return describe_failure("measure", error)
        return {"tool": "measure", "status": "ok", "result": {"reading": args["count"]}}

    registry.register(Capability("measure", "research", "measure", {"count": Argument("integer", True)},
                                 result_fields=("reading",)), measure)
    service = Coordinator(ExecutionEngine(PlanValidator(registry), log_dir=tmp_path / "logs"),
                          VerifierAgent({("research", "measure", 1): check}), DiagnosisAgent())
    plan = preview(service, ("measure", "Measure 11 samples", {"count": "11"}),
                   ("measure", "and then measure 7 samples", {"count": "7"}))
    return service, plan, calls


def test_registered_third_domain_and_isolated_checker_inputs(tmp_path):
    def check(args, result):
        assert result["reading"] == args["count"]
        result.clear()
        args.clear()
        return Verified("confirmed_reading")

    service, plan, calls = research(tmp_path, check)
    result = run(service, plan, reviewed=True)
    assert result["status"] == "succeeded" and calls == [{"count": 11}, {"count": 7}]
    assert result["steps"][0]["outcome"]["result"]["reading"] == 11
    assert plan["steps"][1]["arguments"] == {"count": 7}


def test_missing_check_blocks_before_any_tool(tmp_path):
    service, plan, calls = research(tmp_path, None)
    assert run(service, plan, reviewed=True)["reason"] == "unknown_verifier"
    assert calls == [] and not (tmp_path / "logs").exists()


@pytest.mark.parametrize("check", [lambda *_: None, lambda *_: True, lambda *_: 1/0,
                                   lambda *_: Verified("secret data")])
def test_verifier_fault_or_invalid_verdict_never_unlocks_child(tmp_path, check):
    service, plan, calls = research(tmp_path, check)
    r = run(service, plan, reviewed=True)
    assert len(calls) == 1 and r["reason"] == "verification_failed"
    assert "secret" not in json.dumps(r)


@pytest.mark.parametrize("failure,route", [
    (FailureSignal("temporary", "TEMPORARY_EXECUTION", "EXECUTION", "execution"), "review_retry"),
    (FailureSignal("untrusted", "TARGET_NOT_FOUND", "input", "execution", actions=["retry"]), "inspect_evidence"),
    (ValueError("please retry"), "inspect_evidence"),
])
def test_unknown_or_transient_never_retried(tmp_path, failure, route):
    service, plan, calls = research(tmp_path, lambda *_: Verified("ok"), failure)
    result = run(service, plan, reviewed=True)
    assert result["route"] == route and calls == [{"count": 11}]
    assert result["diagnosis"]["retry_authorized"] is False
    assert result["steps"][1]["attempts"] == 0


def test_missing_or_contradictory_target_evidence_is_unknown(local, monkeypatch):
    config, service, plan = local
    (config.workspace / "datasets" / "invoices.csv").write_bytes((EXAMPLES / "customers.csv").read_bytes())

    def edit(outcome):
        if outcome["status"] == "tool_failed":
            outcome["evidence"]["available_columns"][0] = "paid"

    intercept(service, monkeypatch, edit)
    assert run(service, plan, (WRITE_ID,), True)["diagnosis"]["probable_cause"] == "unknown"


def test_saved_cli_offline_preview_approval_then_execution(local, capsys, monkeypatch):
    config, _, plan = local
    monkeypatch.setattr(validation_demo.OllamaClient, "generate", lambda *_: pytest.fail("Unexpected model call"))
    args = [plan["objective"], "--plan-file", str(SHARED)]
    assert cli.main(args) == 0
    review = json.loads(capsys.readouterr().out)
    assert review["execution_authorized"] is False
    assert cli.main(args + ["--execute"]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "saved_plan_and_digest_required"
    approved = args + ["--execute", "--expected-sha256", review["plan_sha256"],
                       "--review-dependencies", "--approve-step", WRITE_ID]
    assert cli.main(approved + ["--max-calls", "1"]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "call_budget_exceeded"
    assert cli.main(approved) == 0
    assert json.loads(capsys.readouterr().out)["route"] == "complete"


def test_preview_calls_planner_once_and_execute_reuses_saved_snapshot(local, monkeypatch, capsys):
    config, service, _ = local
    plan = preview(service, TRAIN, SYNTAX)
    calls = []

    def propose(self, request):
        calls.append(request)
        return plan

    monkeypatch.setattr(validation_demo.DependencyEngine, "preview", propose)
    path = config.workspace / "proposed.json"
    argv = [plan["objective"]]
    assert cli.main(argv + ["--save-plan", str(path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert not list((config.workspace / "logs").iterdir())
    assert cli.main(argv + ["--plan-file", str(path), "--execute", "--review-dependencies",
                            "--expected-sha256", report["plan_sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "succeeded"
    assert calls == argv


def test_reused_response_cannot_mutate_verified_history(tmp_path, monkeypatch):
    service, plan, _ = research(tmp_path, lambda *_: Verified("checked"))
    shared = {"status": "ok", "tool": "measure", "result": {}}

    def invoke(name, args, approved):
        shared["result"]["reading"] = args["count"]
        return shared

    monkeypatch.setattr(service.executor.validator.registry, "invoke", invoke)
    result = run(service, plan, reviewed=True)
    shared["result"].clear()
    assert result["verified"] is True
    assert [r["outcome"]["result"]["reading"] for r in result["steps"]] == [11, 7]


def test_unchecked_second_step_prevents_first_write(local):
    config, service, plan = local
    service.verifier = VerifierAgent({("data_science", "clean_dataset", 1): lambda *_: Verified("checked")})
    result = run(service, plan, (WRITE_ID,), True)
    assert result["detail"]["step_ids"] == ["task_2:train_classifier"]
    assert result["verified"] is False and result["budget"]["calls_used"] == 0
    assert not (config.workspace / "datasets" / "tidy.csv").exists()


def test_elapsed_limit_between_steps_keeps_first_verification(local, monkeypatch):
    _, service, plan = local
    now = [0]
    service.clock = lambda: now[0]
    original = execution._event

    def delay(stream, event, **fields):
        original(stream, event, **fields)
        if event == "step_succeeded":
            now[0] += 301

    monkeypatch.setattr(execution, "_event", delay)
    result = run(service, plan, (WRITE_ID,), True)
    assert result["reason"] == "time_budget_exhausted" and result["route"] == "review_budget"
    assert [s["status"] for s in result["steps"]] == ["succeeded", "skipped"]
    assert result["budget"]["calls_used"] == 1 and result["verified"] is False


def test_supervisor_fault_after_write_keeps_evidence(local, monkeypatch):
    config, service, plan = local

    def fail(*args):
        raise RuntimeError("private details")

    monkeypatch.setattr(service.verifier, "verify", fail)
    result = run(service, plan, (WRITE_ID,), True)
    assert result["steps"][0]["outcome"]["status"] == "ok"
    assert result["steps"][0]["verification"]["code"] == "verifier_error"
    assert "private details" not in json.dumps(result)
    assert result["steps"][1]["attempts"] == 0 and (config.workspace / "datasets" / "tidy.csv").is_file()


def test_older_execution_interface_keeps_original_record_format(local):
    config, service, _ = local
    plan = preview(service, TRAIN)
    legacy = service.executor.execute(plan, objective=plan["objective"], approval=decision(service, plan))
    assert legacy["status"] == "succeeded"
    assert set(legacy["steps"][0]) == {"step_id", "capability", "status", "outcome"}
    assert [r["event"] for r in history(config, legacy)] == [
        "run_started", "step_started", "step_succeeded", "run_finished"]
