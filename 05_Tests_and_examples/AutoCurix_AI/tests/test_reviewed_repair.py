"""Real tool calls and review boundaries, with no model or network dependency."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest

from phoenix import execution, repair_demo
from phoenix.config import Config
from phoenix.coordination import RunBudget
from phoenix.coordination_demo import build_coordinator
from phoenix.diagnosis import DiagnosisAgent, Finding
from phoenix.failures import FailureSignal, describe_failure
from phoenix.recovery_memory import RecoveryMemory
from phoenix.reviewed_repair import CorrectionRule, RepairSession
from test_controlled_recovery import instrument
from test_coordination import EXAMPLES, SHARED, SYNTAX, WRITE_ID, decision, preview
from test_memory_corrections import syntax, train


@pytest.fixture
def config(tmp_path, monkeypatch):
    cfg = Config(tmp_path)
    cfg.initialize()
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(tmp_path))
    blob = (EXAMPLES / "customers.csv").read_bytes()
    for filename in ("invoices.csv", "local_private.csv"):
        (tmp_path / "datasets" / filename).write_bytes(blob)
    return cfg


def journal(config):
    return [json.loads(line) for path in (config.workspace / "logs").glob("execution_*.jsonl")
            for line in path.read_bytes().splitlines()]


def calls(config):
    return sorted(e["capability"] for e in journal(config) if e["event"] == "step_started")


def start(config, *, memory=True, budget=RunBudget(), timer=None):
    service = build_coordinator(config, use_memory=memory, budget=budget)
    if timer:
        service.clock = timer
    session = RepairSession(service, repair_demo.correction_rules())
    plan = json.loads(SHARED.read_bytes())
    approval = decision(service, plan, (WRITE_ID,), True)
    initial = session.start(plan, objective=plan["objective"], approval=approval)
    assert initial["route"] == "request_target_correction", initial
    return session, service, initial


def test_output_reuse_is_proven_by_content_logs_and_holdout(config):
    session, _, first = start(config)
    assert first["repair"]["status"] == "correction_required"
    path = config.workspace / "datasets" / "tidy.csv"
    before = path.read_bytes(), path.stat().st_mtime_ns
    review = session.propose("purchased")
    assert review["status"] == "review_required" and review["execution_authorized"] is False
    assert review["original_run_id"] == first["run_id"]
    assert review["original_plan_sha256"] != review["revised_plan_sha256"]
    assert review["reused"] == [{"step_id": WRITE_ID, "sha256": first["steps"][0]["verification"]["sha256"]}]
    assert calls(config) == ["clean_dataset", "train_classifier"]
    pending, = review["remaining_plan"]["steps"]
    assert pending["arguments"] == {"file_name": "tidy.csv", "target": "purchased"}
    assert pending["permission"] == "read"
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    assert result["verified"] and result["status"] == "succeeded"
    assert result["repair"]["status"] == "verified_correction"
    assert result["repair"]["total_calls"] == 3
    assert result["repair"]["original_step_ids"] == ["task_2:train_classifier"]
    assert result["steps"][0]["verification"] == {"code": "classification_holdout", "status": "passed"}
    assert result["approval_scope"]["approved_steps"] == []
    assert result["memory"]["resolution"] == "linked"
    assert result["run_id"] != first["run_id"] and not first["verified"]
    assert calls(config) == ["clean_dataset", "train_classifier", "train_classifier"]
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert session.resume(reviewed_sha256=review["repair_sha256"])["status"] == "blocked"


def test_memory_opt_out(config):
    session, _, first = start(config, memory=False)
    review = session.propose("purchased")
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    assert result["verified"] and "memory" not in first and "memory" not in result
    assert not list((config.workspace / "memory").iterdir())


@pytest.mark.parametrize("mode", ["none", "bad_digest", "missing_review", "missing_write"])
def test_initial_authorization_unchanged(config, mode):
    service = build_coordinator(config)
    session = repair_demo.build_session(config)
    plan = json.loads(SHARED.read_bytes())
    approval = decision(service, plan, (WRITE_ID,), True)
    args = {"none": None, "bad_digest": replace(approval, plan_sha256="0"*64),
            "missing_review": replace(approval, dependencies_reviewed=False),
            "missing_write": replace(approval, approved_steps=())}
    result = session.start(plan, objective=plan["objective"], approval=args[mode])
    assert not result["execution_authorized"] and result["status"] == "blocked"
    assert session.propose("purchased")["status"] == "blocked"
    assert not calls(config) and not (config.workspace / "datasets" / "tidy.csv").exists()


def test_approvals_are_bound_to_exact_run_and_change(config):
    session, _, original = start(config)
    first = session.propose("city")
    review = session.propose("purchased")
    for token in (None, 1, "fake", first["repair_sha256"], original["plan_sha256"],
                  review["remaining_plan_sha256"], review["revised_plan_sha256"]):
        denied = session.resume(reviewed_sha256=token)
        assert denied["reason"] == "repair_approval_required" and not denied["execution_authorized"]
    assert calls(config) == ["clean_dataset", "train_classifier"]
    other = Config(config.workspace / "other")
    other.initialize()
    (other.workspace / "datasets" / "invoices.csv").write_bytes((EXAMPLES / "customers.csv").read_bytes())
    second, _, _ = start(other)
    fresh = second.propose("purchased")
    assert review["revised_plan_sha256"] == fresh["revised_plan_sha256"]
    assert second.resume(reviewed_sha256=review["repair_sha256"])["status"] == "blocked"


def test_external_mutation_cannot_change_execution(config):
    session, _, initial = start(config)
    initial["repair"]["choices"].append("fake")
    initial["steps"][0]["verification"].clear()
    assert session.propose("fake")["status"] == "blocked"
    review = session.propose("purchased")
    review["remaining_plan"]["steps"][0]["permission"] = "write"
    review["revised_plan"]["steps"][1]["arguments"]["target"] = "fake"
    assert session.resume(reviewed_sha256=review["repair_sha256"])["verified"]


@pytest.mark.parametrize("value", ["", None, 3, ["age"], "purchased ", "paid", "edited", "purchased or delete"])
def test_no_blind_substitution_and_stale_preview_revoked(config, value):
    session, _, _ = start(config)
    token = session.propose("purchased")["repair_sha256"]
    assert session.propose(value)["status"] == "blocked"
    assert session.resume(reviewed_sha256=token)["reason"] == "no_pending_preview"
    assert len(calls(config)) == 2


@pytest.mark.parametrize("action", ["change_input", "change_output", "remove_output", "rewrite_at_check"])
def test_changed_artifact_or_lineage_denies_reuse(config, action):
    session, _, _ = start(config)
    path = config.workspace / "datasets" / "tidy.csv"
    if action == "rewrite_at_check":
        path.write_bytes(b"changed")
        assert session.propose("purchased")["reason"] == "artifact_changed"
        return
    token = session.propose("purchased")["repair_sha256"]
    if action == "change_input":
        path.with_name("invoices.csv").write_bytes(b"data\n1\n")
    elif action == "change_output":
        path.write_bytes(path.read_bytes() + b"\n")
    else:
        path.unlink()
    result = session.resume(reviewed_sha256=token)
    assert result["reason"] == "artifact_changed" and not result["verified"]
    assert len(calls(config)) == 2


@pytest.mark.parametrize("during", [True, False])
def test_artifact_change_at_dispatch_boundaries_is_detected(config, during):
    session, service, _ = start(config)
    token = session.propose("purchased")["repair_sha256"]
    path = config.workspace / "datasets" / "tidy.csv"
    if during:
        registry = service.executor.validator.registry
        invoke = registry.invoke

        def alter(*args, **kwargs):
            out = invoke(*args, **kwargs)
            path.write_bytes(path.read_bytes() + b"\n")
            return out
        registry.invoke = alter
    else:
        service.executor.prepare = lambda: path.write_bytes(b"change")
    result = session.resume(reviewed_sha256=token)
    assert not result["verified"] and result["repair"]["status"] == "stopped"
    assert result["reason"] == ("verification_failed" if during else "artifact_changed")
    assert result["budget"]["calls_used"] == int(during)
    assert "memory" not in result


def test_same_call_and_time_budget_includes_review(config):
    session, _, initial = start(config, budget=RunBudget(2))
    assert initial["repair"]["reason"] == "call_budget_exceeded"
    assert session.propose("purchased")["status"] == "blocked"
    assert len(calls(config)) == 2


def test_elapsed_deadline_is_never_reset(config):
    now = [0]
    session, _, _ = start(config, budget=RunBudget(3, 8), timer=lambda: now[0])
    token = session.propose("purchased")["repair_sha256"]
    now[0] += 8
    assert session.resume(reviewed_sha256=token)["reason"] == "time_budget_exhausted"
    assert len(calls(config)) == 2


def test_revoked_policy_rejects_previous_preview(config):
    session, service, _ = start(config)
    token = session.propose("purchased")["repair_sha256"]
    service.executor.validator.policies["data_science"] = lambda *_: "revoked"
    assert session.resume(reviewed_sha256=token)["reason"] == "revoked"
    assert len(calls(config)) == 2


def test_journal_loss_prevents_learning(config, monkeypatch):
    session, service, init = start(config)
    token = session.propose("purchased")["repair_sha256"]
    real = execution._event

    def fail(stream, name, **fields):
        if name == "run_finished":
            raise OSError("private journal detail")
        real(stream, name, **fields)

    monkeypatch.setattr(execution, "_event", fail)
    result = session.resume(reviewed_sha256=token)
    assert result["reason"] == "journal_failure" and not result["verified"]
    assert service.memory.store.pending(init["run_id"]) is not None


def test_one_original_and_one_consumption_under_concurrent_confirmation(config):
    session, _, _ = start(config)
    assert session.start({}, objective="")["reason"] == "session_already_started"
    token = session.propose("purchased")["repair_sha256"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(session.resume, reviewed_sha256=token) for _ in range(2)]
        assert sorted(f.result()["status"] for f in futures) == ["blocked", "succeeded"]
    assert len(calls(config)) == 3


def test_corrected_training_releases_only_verified_cross_domain_reads(config):
    service = build_coordinator(config, use_memory=True)
    clean = ("clean_dataset", "Clean dataset invoices.csv and save as tidy.csv",
             {"file_name": "invoices.csv", "output_name": "tidy.csv"})
    fit = ("train_classifier", "and train a classifier on tidy.csv with target paid",
           {"file_name": "tidy.csv", "target": "paid"})
    plan = preview(service, clean, fit, SYNTAX)
    original = deepcopy(plan)
    session = RepairSession(service, repair_demo.correction_rules())
    initial = session.start(plan, objective=plan["objective"],
                            approval=decision(service, plan, (WRITE_ID,), True))
    assert initial["steps"][2]["status"] == "skipped"
    review = session.propose("purchased")
    assert review["status"] == "review_required", review
    first, second = review["remaining_plan"]["steps"]
    assert not first["depends_on"] and second["depends_on"] == [first["id"]]
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    assert result["verified"] and plan == original
    assert [s["verification"]["code"] for s in result["steps"]] == ["classification_holdout", "syntax_tree"]
    assert result["repair"]["total_calls"] == 4 and result["memory"]["resolution"] == "linked"
    assert calls(config).count("clean_dataset") == 1


def test_single_read_syntax_repair_never_executes_source(config):
    service = build_coordinator(config, use_memory=True)
    plan = preview(service, syntax("total = ("))
    session = RepairSession(service, repair_demo.correction_rules())
    init = session.start(plan, objective=plan["objective"], approval=decision(service, plan))
    assert init["repair"]["field"] == "source"
    restricted = session.propose("raise RuntimeError('must never execute')")
    assert restricted["reason"] == "unresolved_review"
    review = session.propose("raise RuntimeError('unexpected invocation')")
    assert review["status"] == "review_required", review
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    assert result["verified"] and result["steps"][0]["verification"]["code"] == "syntax_tree"
    assert result["memory"]["resolution"] == "linked" and result["repair"]["reused"] == []


def test_bad_syntax_correction_stops_and_cannot_repair_again(config):
    service = build_coordinator(config, use_memory=True)
    plan = preview(service, syntax("total = ("))
    session = RepairSession(service, repair_demo.correction_rules())
    init = session.start(plan, objective=plan["objective"], approval=decision(service, plan))
    review = session.propose("total = [")
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    assert not result["verified"] and result["repair"]["status"] == "stopped"
    assert service.memory.store.pending(init["run_id"]) is not None
    assert session.propose("total = 42")["status"] == "blocked"


@pytest.mark.parametrize("filename", ["../secret.csv", "C:\\data\\out.csv", "file.py", "bad/other.csv"])
def test_new_file_binding_always_passes_through_path_policy(config, filename):
    service = build_coordinator(config)
    plan = preview(service, train(name="absent.csv"))
    session = RepairSession(service, repair_demo.correction_rules())
    initial = session.start(plan, objective=plan["objective"], approval=decision(service, plan))
    assert initial["repair"]["field"] == "file_name"
    assert session.propose(filename)["status"] == "blocked"
    assert len(calls(config)) == 1


def test_read_correction_never_authorizes_a_later_write(config):
    service = build_coordinator(config)
    clean = ("clean_dataset", "and then clean dataset invoices.csv and save as tidy.csv",
             {"file_name": "invoices.csv", "output_name": "tidy.csv"})
    plan = preview(service, train("absent"), clean)
    session = RepairSession(service, repair_demo.correction_rules())
    approval = decision(service, plan, ("task_2:clean_dataset",), True)
    first = session.start(plan, objective=plan["objective"], approval=approval)
    assert first["repair"]["reason"] == "remaining_steps_not_repeatable_reads"
    assert session.propose("purchased")["status"] == "blocked"
    assert calls(config) == ["train_classifier"]


def test_unrelated_read_without_artifact_blocks_reuse(config):
    service = build_coordinator(config)
    listing = ("list_datasets", "List available dataset files", {})
    fit = ("train_classifier", "and then train a classifier on invoices.csv with target paid",
           {"file_name": "invoices.csv", "target": "paid"})
    plan = preview(service, listing, fit)
    session = RepairSession(service, repair_demo.correction_rules())
    first = session.start(plan, objective=plan["objective"], approval=decision(service, plan, reviewed=True))
    assert first["repair"]["reason"] == "no_reusable_artifact"


def test_different_domain_uses_its_own_rule_and_verifier(tmp_path):
    # No dataset, syntax rule or model is involved in the research adapter.
    fault = describe_failure("measure", FailureSignal(
        "mode unavailable", "INVALID_MODE", "INPUT", "validation", {"options": ["blue", "green"]}))
    service, _, _, _ = instrument(tmp_path, [])
    from phoenix.capabilities import Argument, Capability
    from phoenix.verification import Verified, require
    calls_seen = []

    def measure(args):
        calls_seen.append(args["mode"])
        if args["mode"] == "red":
            return {**fault, "tool": "sample"}
        return {"status": "ok", "tool": "sample", "result": {"value": args["mode"]}}

    def check(args, result):
        require(result["value"] == args["mode"], "mismatch")
        return Verified("sample_mode")

    ident = ("research", "sample", 1)
    service.executor.validator.registry.register(Capability(
        "sample", "research", "Sample observations", {"mode": Argument("string", True)},
        "read", ("value",)), measure)
    from phoenix.controlled_recovery import RecoveryAgent
    from phoenix.verification import VerifierAgent
    service.verifier = VerifierAgent({ident: check})
    service.recovery = RecoveryAgent([ident])
    route = ("research", "INVALID_MODE", "review_mode")
    service.diagnosis = DiagnosisAgent({ident: lambda *_: Finding("input", "mode_unknown", "review_mode")})
    service.memory = RecoveryMemory(tmp_path / "memory", repair_fields={route: "mode"})
    plan = preview(service, ("sample", "Sample observations with mode red", {"mode": "red"}))
    session = RepairSession(service, {route: CorrectionRule("mode", "options")})
    first = session.start(plan, objective=plan["objective"], approval=decision(service, plan))
    assert first["repair"]["choices"] == ["blue", "green"]
    review = session.propose("blue")
    assert review["status"] == "review_required", review
    result = session.resume(reviewed_sha256=review["repair_sha256"])
    assert result["verified"] and calls_seen == ["red", "blue"]
    assert result["memory"]["resolution"] == "linked"


@pytest.mark.parametrize("mode", ["cancel", "confirm", "reject"])
def test_interactive_cli_uses_user_approval(config, monkeypatch, mode):
    plan = json.loads(SHARED.read_bytes())
    service = build_coordinator(config)
    token = decision(service, plan, (WRITE_ID,), True).plan_sha256
    events = {}
    monkeypatch.setattr(repair_demo, "_show", lambda event, data: events.update({event: data}))

    def reply(prompt):
        if mode == "cancel":
            return ""
        if "Correct target" in prompt:
            return "purchased"
        return events["repair_preview"]["repair_sha256"] if mode == "confirm" else "invalid"

    monkeypatch.setattr("builtins.input", reply)
    rc = repair_demo.main([plan["objective"], "--plan-file", str(SHARED), "--execute", "--memory",
                           "--expected-sha256", token, "--review-dependencies", "--approve-step", WRITE_ID])
    assert rc == (0 if mode == "confirm" else 2)
    assert len(calls(config)) == (3 if mode == "confirm" else 2)
    if mode == "confirm":
        assert events["correction_result"]["verified"]


def test_success_and_unknown_findings_do_not_offer_a_repair(config):
    service = build_coordinator(config)
    for part in (train(), train("absent")):
        plan = preview(service, part)
        session = RepairSession(service, {})
        result = session.start(plan, objective=plan["objective"], approval=decision(service, plan))
        if result["verified"]:
            assert "repair" not in result
        else:
            assert result["repair"]["reason"] == "no_registered_correction"
        assert session.propose("purchased")["status"] == "blocked"


@pytest.mark.parametrize("kind,field", [
    ("verified_artifact_roles", "file_name"),
    ("unrequested_optional_selector", "model"),
])
def test_earlier_clarification_evidence_is_retained(config, kind, field):
    plan = json.loads(SHARED.read_bytes())
    proof = {"kind": kind, "corrected_fields": {"train_classifier": [field]}}
    plan["clarification_evidence"] = proof
    service = build_coordinator(config)
    session = RepairSession(service, repair_demo.correction_rules())
    session.start(plan, objective=plan["objective"], approval=decision(service, plan, (WRITE_ID,), True))
    review = session.propose("purchased")
    assert review["revised_plan"]["clarification_evidence"] == proof
    assert session.resume(reviewed_sha256=review["repair_sha256"])["verified"]


def test_non_unique_literal_and_unchanged_value_require_review(config):
    service = build_coordinator(config)
    task = ("train_classifier", "Train a classifier on invoices.csv with target paid and label paid",
            {"file_name": "invoices.csv", "target": "paid"})
    plan = preview(service, task)
    session = RepairSession(service, repair_demo.correction_rules())
    session.start(plan, objective=plan["objective"], approval=decision(service, plan))
    assert session.propose("purchased")["reason"] == "ambiguous_literal"
    assert calls(config) == ["train_classifier"]


def test_missing_file_reviewed_repair_success(config):
    service = build_coordinator(config)
    plan = preview(service, train(name="absent.csv"))
    session = RepairSession(service, repair_demo.correction_rules())
    session.start(plan, objective=plan["objective"], approval=decision(service, plan))
    review = session.propose("invoices.csv")
    assert review["status"] == "review_required", review
    assert session.resume(reviewed_sha256=review["repair_sha256"])["verified"]


@pytest.mark.parametrize("response", ["cancel", "confirm", "wrong_digest"])
def test_student_demo_interactive_review(tmp_path, monkeypatch, capsys, response):
    from PhoenixAI_6A_Demo import run_case

    def answer(prompt):
        if prompt.startswith("Enter"):
            return "" if response == "cancel" else "purchased"
        preview = json.loads("{" + capsys.readouterr().out.split("{", 1)[1])
        return preview["repair_sha256"] if response == "confirm" else "wrong"

    monkeypatch.setattr("builtins.input", answer)
    if response == "confirm":
        report = run_case(tmp_path, "corrected", interactive=True)
        assert report["verified"] and report["write_count"] == 1
    else:
        with pytest.raises(SystemExit):
            run_case(tmp_path, "corrected", interactive=True)
        assert len(calls(Config(tmp_path))) == 2
