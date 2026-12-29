"""Execution acceptance uses real planning, validation, registry and local handlers."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path

import pytest

from phoenix import execution, execution_demo as cli, validation_demo
from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.dependencies import infer_dependencies
from phoenix.execution import ExecutionApproval, ExecutionEngine
from phoenix.plan_validation import PlanValidator
from phoenix.planning import PlanningEngine


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SHARED = EXAMPLES / "validation_preview.json"


def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def preview(registry, *parts, roles=None, constraints=()):
    """Assemble task-local proposals through the same typed contracts as the planner."""
    catalog = {c["name"]: c for c in registry.discover()}
    tasks, steps = [], []
    for number, (name, source, fields) in enumerate(parts, 1):
        contract = catalog[name]
        task_id = f"task_{number}"
        interpreted = {"status": "understood", "objective": source, "domains": [contract["domain"]],
                       "questions": [], "constraints": [], "capabilities": [
            {"name": name, "domain": contract["domain"], "permission": contract["permission"],
             "entities": fields, "missing_arguments": []}]}
        plan = PlanningEngine(registry).plan(interpreted)
        assert plan["status"] == "planned", plan
        tasks.append({"id": task_id, "source": source, "status": "planned"})
        steps.append({**plan["steps"][0], "id": task_id + ":" + name, "task_id": task_id})
    return infer_dependencies({"schema_version": 1, "status": "planned", "execution_authorized": False,
        "tasks": tasks, "steps": steps, "objective": " ".join(t["source"] for t in tasks),
        "constraints": list(constraints), "constraint_review_required": bool(constraints)},
        catalog=catalog, roles=roles)


MEASURE = ("measure", "Measure 11 samples", {"count": "11"})
PUBLISH = ("publish", "and then publish summary", {"title": "summary"})


@pytest.fixture
def system(tmp_path):
    calls = []
    registry = CapabilityRegistry()

    def handler(name, args):
        calls.append((name, args))
        return {"status": "ok", "tool": name, "result": {"done": True}}

    for name, permission in [("measure", "read"), ("publish", "write"),
                             ("compile", "execute"), ("notify", "network")]:
        fields = ({"count": Argument("integer", True)} if name == "measure"
                  else {"title": Argument("string", True)})
        domain = "research" if name == "measure" else "business"
        registry.register(Capability(name, domain, name, fields, permission, ("done",)),
                          lambda args, op=name: handler(op, args))
    return ExecutionEngine(PlanValidator(registry), log_dir=tmp_path / "logs"), registry, calls


def execute(engine, plan, ids=(), reviewed=False):
    return engine.execute(plan, objective=plan["objective"],
                          approval=ExecutionApproval(digest(plan), ids, reviewed))


def events(root, result):
    file = root / "logs" / ("execution_" + result["run_id"] + ".jsonl")
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("approval", [
    None, True, {"execution_authorized": True}, ExecutionApproval(None), ExecutionApproval(""),
    ExecutionApproval("0" * 64, "measure"), ExecutionApproval("0" * 64, (True,)),
    ExecutionApproval("0" * 64, (), 1), ExecutionApproval("0" * 64, (), "false"),
])
def test_no_execution_on_missing_or_malformed_decision(system, approval):
    engine, registry, calls = system
    p = preview(registry, MEASURE)
    r = engine.execute(p, objective=p["objective"], approval=approval)
    assert r["status"] == "blocked" and r["execution_authorized"] is False
    assert not calls and not engine.log_dir.exists()


def test_objective_and_exact_reviewed_arguments_bound(system):
    engine, registry, calls = system
    p = preview(registry, ("measure", "Measure 11 from 12", {"count": "11"}))
    approval = ExecutionApproval(digest(p))
    assert engine.execute(p, objective="Measure 12", approval=approval)["reason"] == "objective_mismatch"
    p["steps"][0]["arguments"]["count"] = 12
    assert engine.validator.validate(p, objective=p["objective"])["status"] == "valid"
    assert engine.execute(p, objective=p["objective"], approval=approval)["reason"] == "plan_changed"
    assert not calls


@pytest.mark.parametrize("fault,reason", [
    ("authority", "authorization_violation"), ("permission", "metadata_mismatch"),
    ("version", "contract_changed"), ("hash", "contract_changed"), ("review", "invalid_review_flags"),
    ("approval", "approval_mismatch"), ("cycle", "dependency_cycle"),
    ("parent", "dependency_mismatch"), ("hidden", "invalid_plan_fields"),
    ("order", "dependency_order"), ("missing", "missing_argument"),
])
def test_even_a_matching_digest_cannot_bypass_validation(system, fault, reason):
    engine, registry, calls = system
    p = preview(registry, MEASURE, PUBLISH)
    a, b = p["steps"]
    if fault == "authority": p["execution_authorized"] = True
    if fault == "permission": b["permission"] = "read"
    if fault == "version": a["contract_version"] += 1
    if fault == "hash": b["contract_hash"] = "0" * 64
    if fault == "review": p["dependency_review_required"] = False
    if fault == "approval": b["approval_required"] = False
    if fault == "cycle": a["depends_on"] = [b["id"]]
    if fault == "parent": b["depends_on"] = []
    if fault == "hidden": p["approved_steps"] = [b["id"]]
    if fault == "order": p["steps"].reverse()
    if fault == "missing": b["arguments"].clear()
    result = execute(engine, p, (b["id"],), True)
    assert result["reason"] == reason
    assert result["steps"] == [] and not calls and not engine.log_dir.exists()


@pytest.mark.parametrize("name", ["publish", "notify", "compile"])
def test_sensitive_approval_is_per_step_even_for_same_capability(system, name):
    engine, registry, calls = system
    p = preview(registry, (name, name + " first", {"title": "first"}),
                (name, "and then " + name + " second", {"title": "second"}))
    first, second = [s["id"] for s in p["steps"]]
    for ids, reason in [((first,), "approval_required"), ((second,), "approval_required"),
                        ((name,), "invalid_step_approval"), ((first, first), "invalid_step_approval"),
                        ((first, second, "all"), "invalid_step_approval")]:
        assert execute(engine, p, ids, True)["reason"] == reason
    assert not calls
    assert execute(engine, p, (first, second), True)["status"] == "succeeded"
    assert calls == [(name, {"title": "first"}), (name, {"title": "second"})]


def test_dependency_acknowledgement_and_approval_checked_up_front(system):
    engine, registry, calls = system
    p = preview(registry, MEASURE, PUBLISH)
    sid = p["steps"][1]["id"]
    assert execute(engine, p, (sid,))["reason"] == "dependency_review_required"
    assert execute(engine, p, (), True)["detail"]["step_ids"] == [sid]
    assert execute(engine, p, ("task_1:measure", sid), True)["reason"] == "invalid_step_approval"
    assert not calls and not engine.log_dir.exists()
    saved = deepcopy(p)
    result = execute(engine, p, (sid,), True)
    assert result["status"] == "succeeded" and result["plan_sha256"] == digest(p)
    assert p == saved and p["execution_authorized"] is False
    assert calls == [("measure", {"count": 11}), ("publish", {"title": "summary"})]


def test_unresolved_order_and_restrictions_are_not_waivable(system):
    engine, registry, calls = system
    p = preview(registry, MEASURE, ("publish", "and publish summary", {"title": "summary"}))
    blocked = execute(engine, p, ("task_2:publish",), True)
    assert blocked["reason"] == "unresolved_review"
    assert {"code": "unresolved_order"} in blocked["detail"]["reviews"]
    for constraints in [(), ("without publishing",)]:
        p = preview(registry, ("measure", "Measure 11 without publishing", {"count": "11"}),
                    constraints=constraints)
        blocked = execute(engine, p, reviewed=True)
        assert blocked["reason"] == "unresolved_review"
        assert {"code": "constraint_review"} in blocked["detail"]["reviews"]
    assert not calls


def test_mutating_original_during_run_cannot_redirect_handler(system):
    engine, registry, calls = system
    p = preview(registry, MEASURE, PUBLISH)
    engine.prepare = lambda: p["steps"][1]["arguments"].update(title="changed")
    result = execute(engine, p, ("task_2:publish",), True)
    assert result["status"] == "succeeded" and calls[-1] == ("publish", {"title": "summary"})


def test_history_records_order_without_payloads(system, tmp_path):
    engine, registry, calls = system
    p = preview(registry, MEASURE, PUBLISH)
    result = execute(engine, p, ("task_2:publish",), True)
    history = events(tmp_path, result)
    assert [e["event"] for e in history] == ["run_started", "step_started", "step_succeeded",
                                             "step_started", "step_succeeded", "run_finished"]
    assert history[0]["plan_sha256"] == digest(p) and history[0]["dependencies_reviewed"]
    assert history[0]["approved_steps"] == ["task_2:publish"]
    assert history[-1]["status"] == "succeeded" and history[-1]["skipped"] == []
    assert "summary" not in json.dumps(history) and "result" not in json.dumps(history)


@pytest.mark.parametrize("failure", ["exception", "bad_output", "retryable"])
def test_invalid_or_failed_tool_aborts_remaining_work(system, tmp_path, failure):
    engine, registry, calls = system

    def fail(args):
        calls.append("test")
        if failure == "exception":
            raise RuntimeError("confidential")
        if failure == "bad_output":
            return {"tool": "test", "status": "ok", "result": {}}
        return {"tool": "test", "status": "tool_failed", "failure_code": "TEMPORARY_EXECUTION",
                "retryable": True, "evidence": {"note": "confidential"}, "recovery_candidates": ["retry"]}

    registry.register(Capability("test", "research", "test", {}, result_fields=("value",)), fail)
    p = preview(registry, ("test", "Test", {}), PUBLISH)
    result = execute(engine, p, ("task_2:publish",), True)
    assert result["status"] == "failed" and result["failed_step_id"] == "task_1:test"
    assert calls == ["test"] and [r["status"] for r in result["steps"]] == ["failed", "skipped"]
    failure_result = result["steps"][0]["outcome"]
    if failure == "retryable":
        assert failure_result["recovery_candidates"] == ["retry"] and failure_result["retryable"]
    else:
        assert failure_result["failure_code"] == "CAPABILITY_HANDLER_FAILED"
    history = events(tmp_path, result)
    assert "confidential" not in json.dumps(history)
    assert history[-1]["skipped"] == ["task_2:publish"]


@pytest.mark.parametrize("fail_at", ["run_started", "step_started", "step_succeeded"])
def test_audit_failure_never_retries_or_runs_the_next_step(system, monkeypatch, fail_at):
    engine, registry, calls = system
    p = preview(registry, MEASURE, PUBLISH)
    original = execution._event

    def faulty(stream, event, **fields):
        if event == fail_at:
            raise OSError("disk full")
        original(stream, event, **fields)

    monkeypatch.setattr(execution, "_event", faulty)
    r = execute(engine, p, ("task_2:publish",), True)
    if fail_at == "step_succeeded":
        assert r["status"] == "failed" and r["reason"] == "journal_failure"
        assert [s["status"] for s in r["steps"]] == ["succeeded", "skipped"]
        assert calls == [("measure", {"count": 11})]
    else:
        assert r["status"] == "blocked" and r["reason"] == "journal_unavailable"
        assert not calls


def test_log_destination_unavailable_prevents_dispatch(system):
    engine, registry, calls = system
    engine.log_dir.write_text("existing")
    result = execute(engine, preview(registry, MEASURE))
    assert result["reason"] == "workspace_unavailable" and not calls
    assert engine.log_dir.read_text() == "existing"


@pytest.fixture
def local(tmp_path, monkeypatch):
    config = Config(tmp_path / "workspace")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(config.workspace))
    return config


def load_shared(config, with_target=True):
    config.initialize()
    source = (EXAMPLES / "customers.csv").read_text(encoding="utf-8")
    if with_target:
        source = source.replace("purchased", "paid", 1)
    (config.workspace / "datasets" / "invoices.csv").write_text(source, encoding="utf-8")
    return json.loads(SHARED.read_text(encoding="utf-8"))


def test_real_clean_then_train_and_safe_repeat(local):
    p = load_shared(local)
    engine = cli.build_executor(local)
    data = local.workspace / "datasets"
    original = (data / "invoices.csv").read_bytes()
    step = "task_1:clean_dataset"
    assert execute(engine, p, reviewed=True)["reason"] == "approval_required"
    assert not (data / "tidy.csv").exists()
    first = execute(engine, p, (step,), True)
    assert first["status"] == "succeeded", first
    clean, train = first["steps"]
    assert clean["outcome"]["result"]["output"] == "tidy.csv"
    metrics = train["outcome"]["result"]
    assert 0 <= metrics["accuracy"] <= 1
    assert metrics["train_rows"] + metrics["test_rows"] == clean["outcome"]["result"]["rows"]
    assert (data / "invoices.csv").read_bytes() == original
    output = (data / "tidy.csv").read_bytes()
    second = execute(engine, p, (step,), True)
    assert second["run_id"] != first["run_id"] and second["status"] == "failed"
    assert second["steps"][0]["outcome"]["failure_code"] == "OUTPUT_EXISTS"
    assert second["steps"][1]["status"] == "skipped" and (data / "tidy.csv").read_bytes() == output


def test_real_failure_keeps_prior_effect_and_structured_evidence(local):
    p = load_shared(local, with_target=False)
    result = execute(cli.build_executor(local), p, ("task_1:clean_dataset",), True)
    assert result["status"] == "failed" and result["failed_step_id"] == "task_2:train_classifier"
    assert (local.workspace / "datasets" / "tidy.csv").is_file()
    assert result["steps"][0]["status"] == "succeeded"
    error = result["steps"][1]["outcome"]
    assert error["failure_code"] == "TARGET_NOT_FOUND"
    assert error["evidence"]["requested_target"] == "paid"
    assert error["recovery_candidates"] == ["request_target_correction"]


def test_actual_cross_domain_order_and_syntax_never_evaluated(local, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    local.initialize()
    data = local.workspace / "datasets"
    (data / "people.csv").write_bytes((EXAMPLES / "customers.csv").read_bytes())
    engine = cli.build_executor(local)
    source = "open('should_be_absent', 'w')"
    p = preview(engine.validator.registry,
                ("train_classifier", "Train a classifier on people.csv with target purchased and seed 23",
                 {"file_name": "people.csv", "target": "purchased", "seed": "23"}),
                ("check_python_syntax", "and then check Python syntax of " + source, {"source": source}),
                roles=engine.validator.roles)
    result = execute(engine, p, reviewed=True)
    assert result["status"] == "succeeded", result
    train, syntax = result["steps"]
    assert train["outcome"]["result"]["seed"] == 23
    assert syntax["outcome"]["result"]["valid"] is True
    assert not (tmp_path / "should_be_absent").exists()


def test_actual_syntax_failure_stops_following_write(local):
    engine = cli.build_executor(local)
    p = preview(engine.validator.registry,
                ("check_python_syntax", "Check Python syntax of a =", {"source": "a ="}),
                ("clean_dataset", "and then clean dataset source.csv and save as out.csv",
                 {"file_name": "source.csv", "output_name": "out.csv"}), roles=engine.validator.roles)
    result = execute(engine, p, ("task_2:clean_dataset",), True)
    assert result["status"] == "failed", result
    assert result["steps"][0]["outcome"]["failure_code"] == "PYTHON_SYNTAX_ERROR"
    assert result["steps"][1]["status"] == "skipped"


@pytest.mark.parametrize("component", ["datasets", "logs", "input", "output"])
def test_reject_redirected_paths_before_dispatch(local, component, monkeypatch, tmp_path):
    p = load_shared(local)
    root = local.workspace
    redirect = {"datasets": root / "datasets", "logs": root / "logs",
                "input": root / "datasets" / "invoices.csv", "output": root / "datasets" / "tidy.csv"}[component]
    # Some Windows setups prohibit creating symlinks. Exercise the same guard there.
    real = cli._redirected
    if component == "output":
        try:
            redirect.symlink_to(redirect.with_name("different.csv"))
        except OSError:
            monkeypatch.setattr(cli, "_redirected", lambda path: path == redirect or real(path))
    else:
        monkeypatch.setattr(cli, "_redirected", lambda path: path == redirect or real(path))
    result = execute(cli.build_executor(local), p, ("task_1:clean_dataset",), True)
    assert result["status"] == "blocked", result
    assert not (root / "datasets" / "different.csv").exists()
    assert not (root / "datasets" / "tidy.csv").exists()
    assert not list((root / "logs").iterdir())


def run_cli(capsys, argv, exit_code):
    assert cli.main(argv) == exit_code
    return json.loads(capsys.readouterr().out)


def test_cli_requires_saved_plan_and_external_confirmation(local, capsys, monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("Execution or offline preview called Ollama")

    monkeypatch.setattr(validation_demo.OllamaClient, "generate", forbidden)
    p = json.loads(SHARED.read_text(encoding="utf-8"))
    base = [p["objective"], "--plan-file", str(SHARED)]
    saved = run_cli(capsys, base, 0)
    assert saved["status"] == "review_required" and saved["execution_authorized"] is False
    assert saved["plan_sha256"] == digest(p)
    for argv, reason in [
        ([p["objective"], "--execute"], "saved_plan_and_digest_required"),
        (base + ["--execute"], "saved_plan_and_digest_required"),
        (base + ["--approve-step", "task_1:clean_dataset"], "approval_outside_execution"),
        (base + ["--execute", "--expected-sha256", "b" * 64], "plan_changed"),
        (base + ["--execute", "--expected-sha256", digest(p)], "dependency_review_required"),
        (base + ["--execute", "--expected-sha256", digest(p), "--review-dependencies"], "approval_required"),
    ]:
        blocked = run_cli(capsys, argv, 1)
        assert blocked["reason"] == reason and blocked["execution_authorized"] is False
    assert not local.workspace.exists()
    args = base + ["--execute", "--expected-sha256", digest(p), "--review-dependencies",
                   "--approve-step", "task_1:clean_dataset"]
    failed = run_cli(capsys, args, 2)
    assert failed["status"] == "failed"
    assert failed["steps"][0]["outcome"]["failure_code"] == "DATASET_NOT_FOUND"
    assert failed["steps"][1]["status"] == "skipped"


def test_cli_preview_save_replay_without_replanning(local, tmp_path, capsys, monkeypatch):
    engine = cli.build_executor(local)
    p = preview(engine.validator.registry, ("list_datasets", "List available dataset files.", {}),
                roles=engine.validator.roles)
    calls = []

    def planned(self, objective):
        calls.append(objective)
        return p

    monkeypatch.setattr(validation_demo.DependencyEngine, "preview", planned)
    path = tmp_path / "run.json"
    args = [p["objective"], "--save-plan", str(path)]
    seen = run_cli(capsys, args, 0)
    assert seen["status"] == "valid" and json.loads(path.read_bytes()) == p
    assert not local.workspace.exists()
    assert run_cli(capsys, args, 1)["reason"] == "plan_file_exists"
    assert not local.workspace.exists()
    approved = [p["objective"], "--plan-file", str(path), "--execute", "--expected-sha256", seen["plan_sha256"]]
    assert run_cli(capsys, approved, 0)["steps"][0]["outcome"]["result"] == {"datasets": []}
    assert calls == [p["objective"]]
    path.write_text('{"plan":1,"plan":2}', encoding="utf-8")
    assert run_cli(capsys, approved, 1)["reason"] == "invalid_plan_json"
    assert len(list((local.workspace / "logs").iterdir())) == 1


@pytest.mark.parametrize("fault", ["raise", "missing_result", "wrong_tool"])
def test_registry_boundary_fault_never_runs_next_step(system, monkeypatch, fault):
    engine, registry, calls = system
    p = preview(registry, MEASURE, PUBLISH)

    def broken(name, arguments, *, approved):
        calls.append(name)
        if fault == "raise":
            raise RuntimeError("private details")
        if fault == "wrong_tool":
            return {"status": "ok", "tool": "other", "result": {"done": True}}
        return {"status": "ok", "tool": name}

    monkeypatch.setattr(registry, "invoke", broken)
    result = execute(engine, p, ("task_2:publish",), True)
    assert calls == ["measure"] and result["status"] == "failed"
    assert result["steps"][0]["outcome"]["failure_code"] == "DISPATCH_FAILED"
    assert "private details" not in json.dumps(result)
    assert result["steps"][1]["status"] == "skipped"


def test_unknown_review_cannot_be_acknowledged_as_dependency(system, monkeypatch):
    engine, registry, calls = system
    p = preview(registry, MEASURE)
    original = engine.validator.validate

    def with_new_review(*args, **kwargs):
        report = original(*args, **kwargs)
        return {**report, "status": "review_required", "reviews": [{"code": "new_review"}]}

    monkeypatch.setattr(engine.validator, "validate", with_new_review)
    assert execute(engine, p, reviewed=True)["reason"] == "unresolved_review"
    assert not calls and not engine.log_dir.exists()


def test_upstream_block_stays_blocked(system):
    engine, _, calls = system
    plan = {"schema_version": 1, "status": "blocked", "reason": "baseline_blocked",
            "execution_authorized": False, "tasks": [], "steps": [], "detail": "unsupported"}
    r = engine.execute(plan, objective="Translate a poem.", approval=ExecutionApproval(digest(plan)))
    assert r["reason"] == "upstream_blocked" and r["detail"]["upstream_status"] == "unsupported"
    assert not calls and not engine.log_dir.exists()
