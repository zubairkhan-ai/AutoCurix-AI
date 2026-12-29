"""Offline Phase 5B tests. Real validator, registry, verifier and coordinator."""
from copy import deepcopy
from dataclasses import replace
import errno
import json
from pathlib import Path

import pytest

from phoenix import coordination_demo, execution
from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import Coordinator, RunBudget
from phoenix.dependencies import infer_dependencies
from phoenix.diagnosis import DiagnosisAgent
from phoenix.execution import ExecutionApproval, ExecutionEngine
from phoenix.failures import describe_failure
from phoenix.plan_validation import PlanValidator
from phoenix.planning import PlanningEngine
from phoenix.recovery import TemporaryFault
from phoenix.verification import Verified, VerifierAgent, require


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
PREVIEW = EXAMPLES / "validation_preview.json"
WRITE = "task_1:clean_dataset"
FIT = "task_2:train_classifier"


def approve(service, plan, ids, limit=1, writes=()):
    report = service.executor.validator.validate(plan, objective=plan["objective"])
    assert report["status"] in ("valid", "review_required"), report
    return ExecutionApproval(report["plan_sha256"], writes, True, RecoveryPolicy(ids, limit))


def run(service, plan, approval):
    return service.execute(plan, objective=plan["objective"], approval=approval)


def events(tmp_path, result):
    file = tmp_path / "logs" / ("execution_" + result["run_id"] + ".jsonl")
    return [json.loads(line) for line in file.read_bytes().splitlines()]


@pytest.fixture
def shared(tmp_path, monkeypatch):
    config = Config(tmp_path)
    config.initialize()
    text = (EXAMPLES / "customers.csv").read_text(encoding="utf-8")
    (tmp_path / "datasets" / "invoices.csv").write_text(text.replace("purchased", "paid", 1), encoding="utf-8")
    service = coordination_demo.build_coordinator(config)
    service.sleeper = lambda _: None
    plan = json.loads(PREVIEW.read_bytes())
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(tmp_path))
    return service, plan, approve(service, plan, (FIT,), writes=(WRITE,))


def interrupt_file(monkeypatch, path, error, count=1):
    original = Path.read_bytes
    accesses = []

    def read(file):
        if file == path:
            accesses.append(file)
            if len(accesses) <= count:
                raise error
        return original(file)

    monkeypatch.setattr(Path, "read_bytes", read)
    return accesses


def os_error(number, winerror=None):
    exc = OSError(number, "private filename")
    if winerror is not None:
        exc.winerror = winerror
    return exc


@pytest.mark.parametrize("error,condition", [
    (os_error(errno.EBUSY), "resource_busy"),
    (os_error(errno.EAGAIN), "resource_busy"),
    (os_error(errno.ETIMEDOUT), "read_timeout"),
    (os_error(errno.EACCES, 32), "sharing_violation"),
    (os_error(errno.EACCES, 33), "sharing_violation"),
])
def test_busy_input_recovers_without_repeating_write(shared, tmp_path, monkeypatch, error, condition):
    service, plan, approval = shared
    original = deepcopy(plan)
    file = tmp_path / "datasets" / "tidy.csv"
    reads = interrupt_file(monkeypatch, file, error)
    result = run(service, plan, approval)
    assert result["verified"] and result["route"] == "complete", result
    assert result["recovery"] == {"status": "recovered", "recovered_steps": [FIT], "next_action": "complete"}
    assert result["approval_scope"]["retry_steps"] == [FIT]
    assert result["plan_sha256"] == approval.plan_sha256 and original == plan
    assert result["budget"]["calls_used"] == 3 and result["budget"]["retries_used"] == 1
    first, second = result["steps"]
    assert first["attempts"] == 1 and first["verification"]["code"] == "cleaned_csv"
    assert second["attempts"] == 2 and second["verification"]["code"] == "classification_holdout"
    assert second["prior_failures"][0]["evidence"]["io_condition"] == condition
    assert "#/steps/1/prior_failures" in second["evidence_refs"]
    assert len(reads) == 3  # Initial fault, successful handler and independent verifier.
    journal = events(tmp_path, result)
    assert [e["event"] for e in journal] == [
        "run_started", "recovery_enabled", "step_started", "step_verified", "step_succeeded",
        "step_started", "retry_scheduled", "retry_intent", "step_verified", "step_succeeded", "run_finished"]
    assert all(v not in json.dumps(journal) for v in ("private filename", "tidy.csv", "paid", "accuracy"))


@pytest.mark.parametrize("error", [
    os_error(errno.EACCES), os_error(errno.EACCES, 5), os_error(errno.EIO),
    os_error(errno.ENOENT), ValueError("TEMPORARY_EXECUTION retry_temporary"),
])
def test_no_retry_on_arbitrary_exceptions(shared, tmp_path, monkeypatch, error):
    service, plan, approval = shared
    reads = interrupt_file(monkeypatch, tmp_path / "datasets" / "tidy.csv", error)
    result = run(service, plan, approval)
    assert result["status"] == "failed" and len(reads) == 1
    assert result["budget"]["retries_used"] == 0
    assert result["recovery"]["status"] == "escalated"


@pytest.mark.parametrize("scenario,reason", [
    ("missing", "approval_required"), ("review", "dependency_review_required"),
    ("digest", "plan_changed"), ("write", "invalid_recovery_scope"),
    ("name", "invalid_recovery_scope"), ("unknown", "invalid_recovery_scope"),
    ("forged", "invalid_approval"), ("plan", "invalid_plan_fields"),
    ("legacy", "recovery_unavailable"),
])
def test_scope_denied_before_any_side_effect(shared, tmp_path, scenario, reason):
    service, plan, approval = shared
    if scenario == "missing":
        approval = replace(approval, approved_steps=())
    elif scenario == "review":
        approval = replace(approval, dependencies_reviewed=False)
    elif scenario == "digest":
        approval = replace(approval, plan_sha256="a" * 64)
    elif scenario in ("write", "name", "unknown"):
        sid = {"write": WRITE, "name": "train_classifier", "unknown": "task_8:train_classifier"}[scenario]
        approval = replace(approval, recovery=RecoveryPolicy((FIT, sid)))
    elif scenario == "forged":
        approval = replace(approval, recovery={"max_retries": 999})
    elif scenario == "plan":
        plan["retry_steps"] = [FIT]
        report = service.executor.validator.validate(plan, objective=plan["objective"])
        assert report["reason"] == reason
        reason = "plan_changed"
    elif scenario == "legacy":
        service = service.executor
    result = run(service, plan, approval)
    assert result["status"] == "blocked" and result["reason"] == reason
    assert not result["execution_authorized"] and result["steps"] == []
    assert not list((tmp_path / "logs").iterdir())
    assert not (tmp_path / "datasets" / "tidy.csv").exists()


@pytest.mark.parametrize("ids,limit", [
    ((), 1), ((FIT, FIT), 1), (FIT, 1), ([FIT], 1), (("",), 1),
    ((FIT,), True), ((FIT,), 0), ((FIT,), -1), ((FIT,), 4), ((FIT,), 1.2),
])
def test_invalid_policy(ids, limit):
    with pytest.raises(ValueError):
        RecoveryPolicy(ids, limit)


def test_modified_verified_input_during_wait_is_not_reused(shared, tmp_path, monkeypatch):
    service, plan, approval = shared
    path = tmp_path / "datasets" / "tidy.csv"
    reads = interrupt_file(monkeypatch, path, os_error(errno.EBUSY))
    service.sleeper = lambda _: path.write_bytes(b"unrelated")
    result = run(service, plan, approval)
    assert result["reason"] == "artifact_changed" and result["route"] == "inspect_outputs"
    assert result["budget"]["retries_used"] == 0 and len(reads) == 1
    assert result["steps"][1]["outcome"]["failure_code"] == "TEMPORARY_EXECUTION"


def test_policy_rechecked_after_wait(shared, tmp_path, monkeypatch):
    service, plan, approval = shared
    reads = interrupt_file(monkeypatch, tmp_path / "datasets" / "tidy.csv", os_error(errno.EBUSY))

    def revoke(_):
        service.executor.validator.policies["data_science"] = lambda *_: "read_disabled"

    service.sleeper = revoke
    result = run(service, plan, approval)
    assert result["reason"] == "recovery_revalidation_failed" and len(reads) == 1
    assert result["route"] == "review_plan" and result["budget"]["retries_used"] == 0


@pytest.mark.parametrize("fault", ["retry_scheduled", "retry_intent", "run_finished"])
def test_journal_failure_prevents_false_recovery(shared, tmp_path, monkeypatch, fault):
    service, plan, approval = shared
    interrupt_file(monkeypatch, tmp_path / "datasets" / "tidy.csv", os_error(errno.EAGAIN))
    original = execution._event

    def journal(stream, event, **fields):
        if event == fault:
            raise OSError("private journal detail")
        original(stream, event, **fields)

    monkeypatch.setattr(execution, "_event", journal)
    result = run(service, plan, approval)
    assert result["reason"] == "journal_failure" and result["route"] == "inspect_outputs"
    assert result["budget"]["retries_used"] == int(fault == "run_finished")
    assert not result["verified"] and result["recovery"]["status"] == "escalated"
    assert "private journal detail" not in json.dumps(result)


def test_user_correction_required_for_missing_target(shared, tmp_path):
    service, plan, approval = shared
    folder = tmp_path / "datasets"
    (folder / "invoices.csv").write_bytes((EXAMPLES / "customers.csv").read_bytes())
    result = run(service, plan, approval)
    assert result["route"] == "request_target_correction"
    assert result["steps"][1]["outcome"]["evidence"]["requested_target"] == "paid"
    assert result["budget"]["retries_used"] == 0 and (folder / "tidy.csv").is_file()
    assert run(service, plan, approval)["route"] == "review_existing_output"


def test_cli_real_saved_plan_and_retry(shared, tmp_path, monkeypatch, capsys):
    _, plan, approval = shared
    interrupt_file(monkeypatch, tmp_path / "datasets" / "tidy.csv", os_error(errno.EBUSY))
    args = [plan["objective"], "--plan-file", str(PREVIEW), "--expected-sha256", approval.plan_sha256,
            "--execute", "--approve-step", WRITE, "--review-dependencies", "--retry-step", FIT]
    assert coordination_demo.main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["recovery"]["status"] == "recovered"
    assert report["budget"]["max_retries"] == 1


@pytest.mark.parametrize("argv", [["--retry-step", FIT], ["--max-retries", "1"],
                                  ["--execute", "--retry-step", FIT, "--max-retries", "4"]])
def test_retry_cli_requires_scoped_execution(argv):
    with pytest.raises(SystemExit) as exc:
        coordination_demo.main(["objective", *argv])
    assert exc.value.code == 2


# An unrelated, in-memory research adapter exercises the same controller
# without the dataset adapter, a live model or access to a handler in planning.
READ = ("research", "measure", 1)
FIRST = "task_1:measure"
SECOND = "task_2:measure"


def temporary(**changes):
    result = describe_failure("measure", TemporaryFault())
    result.update(changes)
    return result


def instrument(tmp_path, responses, *, budget=RunBudget(), allowed=(READ,), permission="read"):
    registry = CapabilityRegistry()
    calls, waits = [], []
    replies = iter(responses)

    def measure(args):
        count = args.pop("count")
        calls.append(count)
        response = next(replies, None)
        if response is not None:
            return response
        return {"status": "ok", "tool": "measure", "result": {"observed": count}}

    def check(args, result):
        require(result["observed"] == args["count"], "wrong_measurement")
        return Verified("measurement")

    registry.register(Capability("measure", "research", "measure",
                                {"count": Argument("integer", True)}, permission, ("observed",)), measure)
    service = Coordinator(ExecutionEngine(PlanValidator(registry), log_dir=tmp_path / "logs"),
                          VerifierAgent({READ: check}), DiagnosisAgent(), budget=budget,
                          repeatable_reads=allowed, sleeper=waits.append)
    tasks, steps = [], []
    for i, count in enumerate(("23", "19"), 1):
        tid = f"task_{i}"
        text = ("Measure " if i == 1 else "and then measure ") + count + " samples"
        cap = {"domain": "research", "name": "measure", "entities": {"count": count},
               "permission": permission, "missing_arguments": []}
        local = PlanningEngine(registry).plan({"objective": text, "status": "understood",
            "questions": [], "constraints": [], "domains": ["research"], "capabilities": [cap]})
        tasks.append({"id": tid, "status": "planned", "source": text})
        steps.append({**local["steps"][0], "id": tid + ":measure", "task_id": tid})
    plan = infer_dependencies({"schema_version": 1, "status": "planned", "steps": steps, "tasks": tasks,
        "objective": " ".join(t["source"] for t in tasks), "constraints": [],
        "constraint_review_required": False, "execution_authorized": False},
        catalog={"measure": registry.discover()[0]}, roles={})
    return service, plan, calls, waits


def test_two_recoveries_share_run_limit_and_preserve_evidence(tmp_path):
    failure = temporary()
    service, plan, calls, waits = instrument(tmp_path, [failure, None, temporary(), None])
    approval = approve(service, plan, (FIRST, SECOND), 2)
    result = run(service, plan, approval)
    failure.clear()
    assert result["verified"] and calls == [23, 23, 19, 19] and waits == [0.2, 0.4]
    assert result["budget"]["calls_used"] == 4 and result["budget"]["retries_used"] == 2
    assert result["steps"][0]["prior_failures"][0]["failure_id"]
    assert result["recovery"]["recovered_steps"] == [FIRST, SECOND]
    clean = run(service, plan, approval)
    assert clean["recovery"]["status"] == "not_needed" and clean["budget"]["retries_used"] == 0
    assert clean["run_id"] != result["run_id"]


def test_no_extra_budget_for_second_step(tmp_path):
    service, plan, calls, waits = instrument(tmp_path, [temporary(), None, temporary()])
    result = run(service, plan, approve(service, plan, (FIRST, SECOND)))
    assert calls == [23, 23, 19] and waits == [0.2]
    assert result["reason"] == "retry_budget_exhausted" and result["route"] == "review_budget"
    assert result["recovery"]["status"] == "escalated" and not result["verified"]
    assert result["recovery"]["recovered_steps"] == [FIRST]
    assert result["diagnosis"]["evidence_refs"][-1] == "#/steps/1/outcome"


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_persistent_failure_is_bounded_and_blocks_children(tmp_path, limit):
    service, plan, calls, waits = instrument(tmp_path, [temporary() for _ in range(5)])
    result = run(service, plan, approve(service, plan, (FIRST,), limit))
    assert result["reason"] == "retry_budget_exhausted" and not result["verified"]
    assert result["budget"]["calls_used"] == limit + 1 and result["budget"]["retries_used"] == limit
    assert calls == [23] * (limit + 1) and waits == [0.2, 0.4, 0.8][:limit]
    first, second = result["steps"]
    assert second["status"] == "skipped" and second["attempts"] == 0
    history = first["prior_failures"] + [first["outcome"]]
    assert len({f["failure_id"] for f in history}) == limit + 1
    assert result["diagnosis"]["retry_authorized"] is False


@pytest.mark.parametrize("change", [
    {"retryable": 1}, {"retryable": False}, {"schema_version": True},
    {"failure_code": "TARGET_NOT_FOUND"}, {"category": "ACCESS_VALIDATION"},
    {"stage": "permission"}, {"failure_id": None}, {"failure_id": "not_an_id"},
    {"evidence": []}, {"recovery_candidates": ["substitute_argument"]},
    {"result": {}}, {"tool": "other"},
])
def test_incoherent_failure_is_never_retried(tmp_path, change):
    service, plan, calls, waits = instrument(tmp_path, [temporary(**change)])
    result = run(service, plan, approve(service, plan, (FIRST,)))
    assert result["reason"] == "tool_failed" and result["recovery"]["status"] == "escalated"
    assert calls == [23] and not waits


@pytest.mark.parametrize("permitted", [(), (("other", "measure", 1),), (("research", "measure", 2),)])
def test_trusted_capability_identity_is_required(tmp_path, permitted):
    service, plan, calls, waits = instrument(tmp_path, [temporary()], allowed=permitted)
    result = run(service, plan, approve(service, plan, (FIRST,)))
    assert result["reason"] == "invalid_recovery_scope" and not calls and not waits


@pytest.mark.parametrize("permission", ["write", "execute", "network"])
def test_even_registered_and_approved_effects_cannot_be_retried(tmp_path, permission):
    service, plan, calls, waits = instrument(tmp_path, [temporary()], permission=permission)
    result = run(service, plan, approve(service, plan, (FIRST,), writes=(FIRST, SECOND)))
    assert result["reason"] == "invalid_recovery_scope" and not calls and not waits


@pytest.mark.parametrize("scope", [None, (SECOND,)])
def test_grant_for_same_capability_is_step_specific(tmp_path, scope):
    service, plan, calls, waits = instrument(tmp_path, [temporary()])
    decision = approve(service, plan, (SECOND,))
    if scope is None:
        decision = replace(decision, recovery=None)
    result = run(service, plan, decision)
    assert result["route"] == "review_retry" and calls == [23] and not waits
    assert ("recovery" in result) == (scope is not None)


def test_invalid_recovered_output_does_not_release_child(tmp_path):
    wrong = {"status": "ok", "tool": "measure", "result": {"observed": 99}}
    service, plan, calls, waits = instrument(tmp_path, [temporary(), wrong])
    result = run(service, plan, approve(service, plan, (FIRST,), 3))
    assert calls == [23, 23] and waits == [0.2]
    assert result["reason"] == "verification_failed" and result["route"] == "inspect_outputs"
    assert not result["recovery"]["recovered_steps"] and not result["verified"]
    assert result["steps"][0]["verification"]["code"] == "wrong_measurement"


def test_reserve_calls_for_subsequent_steps(tmp_path):
    service, plan, calls, waits = instrument(tmp_path, [temporary()], budget=RunBudget(2))
    result = run(service, plan, approve(service, plan, (FIRST,)))
    assert result["reason"] == "call_budget_exceeded" and result["route"] == "review_budget"
    assert calls == [23] and waits == [] and result["budget"]["retries_used"] == 0


@pytest.mark.parametrize("scenario", ["insufficient", "overslept", "interrupted"])
def test_backoff_is_inside_time_budget(tmp_path, scenario):
    seconds = 0.1 if scenario == "insufficient" else 1
    service, plan, calls, waits = instrument(tmp_path, [temporary()], budget=RunBudget(5, seconds))
    now = [0]
    service.clock = lambda: now[0]

    def wait(delay):
        waits.append(delay)
        if scenario == "interrupted":
            raise RuntimeError("private")
        now[0] += 1

    service.sleeper = wait
    result = run(service, plan, approve(service, plan, (FIRST,)))
    expected = "retry_wait_failed" if scenario == "interrupted" else "time_budget_exhausted"
    assert result["reason"] == expected and calls == [23] and "private" not in json.dumps(result)
    assert waits == ([] if scenario == "insufficient" else [0.2])
    assert result["budget"]["retries_used"] == 0
