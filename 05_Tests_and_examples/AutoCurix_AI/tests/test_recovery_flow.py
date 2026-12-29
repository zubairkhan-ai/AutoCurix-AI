"""Full-stack, offline 6F-6I regression and refusal checks with real local tools."""
from concurrent.futures import ThreadPoolExecutor
import json

import pytest

from PhoenixAI_6F_6I_Demo import (CODE, DATA, DOC, MODULE, TICKET, SCOPE, TIE,
                                  evaluate, fixtures, inject_busy, plan_for)
from phoenix.coordination import RunBudget
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.execution import ExecutionApproval
from phoenix.recovery_flow import RecoveryFlow, main
from phoenix.recovery_ranking import _distance


@pytest.fixture
def config(tmp_path, monkeypatch):
    config = fixtures(tmp_path / "local")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(config.workspace))
    return config


def begin(flow, *actions, retries=(), maximum=1, writes=(), order=True):
    preview = plan_for(flow.service, actions)
    assert preview["status"] in ("valid", "review_required"), preview
    plan = preview["plan"]
    decision = ExecutionApproval(preview["plan_sha256"], writes, order,
                                 RecoveryPolicy(retries, maximum) if retries else None)
    return flow.start(plan, objective=plan["objective"], approval=decision)


def next_run(flow, before):
    assert before["status"] == "review_required" and not before["verified"]
    assert not before["execution_authorized"] and not before["review"]["execution_authorized"]
    return flow.resume(reviewed_sha256=before["review_sha256"])


def document(config, text):
    (config.workspace / "documents/guide.md").write_text(text, encoding="utf-8")


@pytest.mark.parametrize("action,value,proof", [
    (DATA, "purchased", "classification_holdout"), (DOC, "return  window", "local_line_citations"),
    (CODE, "total = sum([2, 4])", "syntax_tree"), (TICKET, "item_return", "ticket_policy_match")])
def test_confirmed_options_are_reviewed_and_postchecked(config, action, value, proof):
    flow = RecoveryFlow(config)
    first = begin(flow, action)
    assert first["calls"] == 1 and first["review"]["change"]["new"] == value
    assert first["rankings"][0]["proof"] == proof
    assert first["review"]["remaining_plan"]["execution_authorized"] is False
    assert first["review"]["max_retries"] == 0
    done = next_run(flow, first)
    assert done["verified"] and done["audit"]["checks"][0]["proof"] == proof
    assert done["audit"]["checks"][0]["corrected"]
    assert done["calls"] == 2 and done["replans"] == 1 and done["retries"] == 0
    assert next_run(flow, first)["reason"] == "no_pending_review"
    if action == TICKET:
        assert done["runs"][-1]["steps"][0]["outcome"]["result"]["dispatched"] is False


@pytest.mark.parametrize("name,command,proof", [
    ("preprocess_dataset", "Preprocess dataset", "training_split"),
    ("train_regressor", "Train a regression model on", "regression_holdout"),
    ("automl_search", "Run AutoML search on", "search_holdout")])
def test_tabular_adapters(config, name, command, proof):
    flow = RecoveryFlow(config)
    request = (command + " customers.csv with target PURCHASED", name,
               dict(file_name="customers.csv", target="PURCHASED"))
    result = next_run(flow, begin(flow, request))
    assert result["audit"]["checks"][0]["proof"] == proof


@pytest.mark.parametrize("a,b,n", [("abc", "abc", 0), ("pay now", "pay  now", 1),
                                   ("cafe", "café", 1), ("xy", "yx", 2), ("", "hi", 2)])
def test_edit_cost(a, b, n):
    assert _distance(a, b) == _distance(b, a) == n


@pytest.mark.parametrize("reverse", [True, False])
def test_minimal_edit_beats_order_and_frequency(config, reverse):
    lines = ["return   window", "return  window", "return   window", "return   window"]
    document(config, "\n".join(lines[::-1] if reverse else lines))
    first = begin(RecoveryFlow(config), DOC)
    assert first["review"]["change"]["new"] == "return  window"
    options = first["rankings"][0]["options"]
    assert sorted((o["rank"], o["edit_distance"], o["supporting_lines"]) for o in options) == [
        (1, 1, 1), (2, 2, 3)]


def test_equal_cost_with_different_evidence(config):
    document(config, "new  order status\nnew order  status\nnew order  status")
    first = begin(RecoveryFlow(config), TIE)
    assert first["review"]["change"]["new"] == "new order  status"


def test_reject_unquotable_line_even_if_edit_is_smaller(config):
    document(config, "return  window " + "a"*1100 + "\nreturn  window\nreturn   window")
    flow = RecoveryFlow(config)
    first = begin(flow, DOC)
    assert first["rankings"][0]["options"][0]["reason"] == "unverifiable_option"
    assert first["review"]["change"]["new"] == "return   window"
    assert next_run(flow, first)["verified"]


@pytest.mark.parametrize("action,reason", [(TIE, "ambiguous_ranking"), (SCOPE, "diagnosis_not_confirmed")])
def test_abstention(config, action, reason):
    flow = RecoveryFlow(config)
    result = begin(flow, action)
    assert result["reason"] == reason and result["calls"] == 1
    assert "review" not in result
    assert flow.resume()["reason"] == "no_pending_review"


def test_different_unseen_names(config):
    (config.workspace / "documents/notes.txt").write_text("Budget    forecast\n", encoding="utf-8")
    req = ("Search document notes.txt for budget forecast", "search_document",
           dict(document="notes.txt", query="budget forecast"))
    flow = RecoveryFlow(config)
    first = begin(flow, req)
    assert first["review"]["change"]["new"] == "Budget    forecast"
    assert next_run(flow, first)["verified"]


def test_module_is_advisory_only(config):
    module = config.workspace / "sources/intake.py"
    module.write_text("prices = [40", encoding="utf-8")
    flow = RecoveryFlow(config)
    result = begin(flow, MODULE)
    assert result["reason"] == "manual_source_review"
    assert flow.resume()["status"] == "blocked"
    assert module.read_text(encoding="utf-8") == "prices = [40"


def test_static_syntax_never_executes_input(config, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = 'open("unexpected", "w"'
    flow = RecoveryFlow(config)
    req = ("Check Python syntax of " + source, "check_python_syntax", dict(source=source))
    assert next_run(flow, begin(flow, req))["verified"]
    assert not (tmp_path / "unexpected").exists()


def test_multi_replan_scoped_ids_and_no_repeat_of_prefix(config):
    flow = RecoveryFlow(config, max_replans=3, use_memory=True)
    result = begin(flow, MODULE, DOC, TICKET, DATA)
    tokens = []
    for i, field in enumerate(["query", "category", "target"], 1):
        assert result["review"]["change"]["field"] == field
        assert len(result["review"]["reused"]) == i
        assert len(result["review"]["step_mapping"]) == 4-i
        assert len(result["review"]["remaining_plan"]["steps"]) == 4-i
        for token in tokens:
            assert flow.resume(reviewed_sha256=token)["reason"] == "revision_approval_required"
        tokens.append(result["review_sha256"])
        result = next_run(flow, result)
    assert result["verified"] and result["calls"] == 7
    assert [s["corrected"] for s in result["audit"]["checks"]] == [False, True, True, True]
    assert "memory" not in result["runs"][-1]
    assert len({run["run_id"] for run in result["runs"]}) == 4


@pytest.mark.parametrize("limit", [0, 1, 2])
def test_replan_cap(config, limit):
    flow = RecoveryFlow(config, max_replans=limit)
    result = begin(flow, DOC, TICKET, DATA)
    for _ in range(limit):
        result = next_run(flow, result)
    assert result["reason"] == "replan_limit" and result["replans"] == limit
    assert not result["verified"] and flow.resume()["status"] == "blocked"


@pytest.mark.parametrize("invalid", [-1, 4, 100, 1.0, True, None, "1"])
def test_bad_limits(config, invalid):
    with pytest.raises(ValueError):
        RecoveryFlow(config, max_replans=invalid)


def test_approval_is_per_plan_and_unforgeable_from_other_run(config):
    flow = RecoveryFlow(config)
    other = begin(RecoveryFlow(config), DOC)
    first = begin(flow, DOC)
    for wrong in (None, [], "yes", other["review_sha256"], first["review"]["original_plan_sha256"],
                  first["review"]["remaining_plan_sha256"], first["review"]["revised_plan_sha256"]):
        assert flow.resume(reviewed_sha256=wrong)["reason"] == "revision_approval_required"
    first["runs"].clear()
    first["review"]["remaining_plan"]["steps"][0]["arguments"]["query"] = "not reviewed"
    done = next_run(flow, first)
    assert done["verified"] and len(done["runs"]) == 2
    assert begin(flow, DOC)["reason"] == "session_already_started"


def test_concurrent_review_single_dispatch(config):
    flow = RecoveryFlow(config)
    first = begin(flow, CODE)
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda _: next_run(flow, first), range(4)))
    assert sum(r["verified"] for r in rows) == 1
    assert len(list((config.workspace / "logs").glob("execution_*.jsonl"))) == 2


def test_missing_original_approval(config):
    flow = RecoveryFlow(config)
    plan = plan_for(flow.service, [DOC])["plan"]
    result = flow.start(plan, objective=plan["objective"])
    assert result["reason"] == "execution_approval_required" and result["calls"] == 0


def test_dependencies_not_implicitly_granted(config):
    result = begin(RecoveryFlow(config), MODULE, DOC, order=False)
    assert result["reason"] == "dependency_review_required" and result["calls"] == 0


CLEAN = ("Clean dataset customers.csv and save as tidy.csv", "clean_dataset",
         dict(file_name="customers.csv", output_name="tidy.csv"))


def test_approved_writes_are_never_replayed(config):
    req = ("Train a classifier on tidy.csv with target PURCHASED", "train_classifier",
           dict(file_name="tidy.csv", target="PURCHASED"))
    flow = RecoveryFlow(config)
    first = begin(flow, CLEAN, req, writes=("task_1:clean_dataset",))
    assert first["review"]["reused"] == ["task_1:clean_dataset"]
    done = next_run(flow, first)
    assert done["verified"] and done["calls"] == 3
    assert done["runs"][-1]["approval_scope"]["approved_steps"] == []


def test_future_write_prohibits_repair(config):
    result = begin(RecoveryFlow(config), DOC, CLEAN, writes=("task_2:clean_dataset",))
    assert result["reason"] == "remaining_steps_not_repeatable_reads"
    assert not (config.workspace / "datasets/tidy.csv").exists()


@pytest.mark.parametrize("actions,path", [([DATA], "datasets/customers.csv"), ([DOC], "documents/guide.md"),
                                         ([TICKET], "business/routing.json"),
                                         ([MODULE, DOC], "sources/intake.py")])
@pytest.mark.parametrize("delete", [False, True])
def test_pin_detects_change_before_resume(config, actions, path, delete):
    flow = RecoveryFlow(config)
    first = begin(flow, *actions)
    file = config.workspace / path
    if delete:
        file.unlink()
    else:
        file.write_bytes(file.read_bytes() + b"\n")
    stopped = next_run(flow, first)
    assert stopped["reason"] == "artifact_changed" and stopped["calls"] == len(actions)
    assert next_run(flow, first)["reason"] == "no_pending_review"


def test_change_across_multiple_reviews(config):
    flow = RecoveryFlow(config, max_replans=2)
    first = begin(flow, MODULE, DOC, TICKET)
    second = next_run(flow, first)
    document(config, "another return  window")
    stop = next_run(flow, second)
    assert stop["reason"] == "artifact_changed" and stop["calls"] == 4


def test_only_approved_transient_retries(config):
    flow = RecoveryFlow(config)
    inject_busy(flow.service, 1)
    assert begin(flow, MODULE)["calls"] == 1
    flow = RecoveryFlow(config)
    inject_busy(flow.service, 1)
    flow.service.sleeper = lambda _: None
    result = begin(flow, MODULE, retries=("task_1:inspect_module",))
    assert result["verified"] and result["retries"] == 1 and result["calls"] == 2


@pytest.mark.parametrize("available,success", [(1, False), (2, True)])
def test_retry_limit_spans_original_and_suffix(config, available, success):
    flow = RecoveryFlow(config)
    flow.service.sleeper = lambda _: None
    inject_busy(flow.service, 1)
    first = begin(flow, DOC, retries=("task_1:search_document",), maximum=available)
    assert first["review"]["max_retries"] == available-1
    inject_busy(flow.service, 1)
    final = next_run(flow, first)
    assert final["verified"] == success and final["retries"] == available
    assert final["calls"] == available+2


def test_residual_retry_scope_renumbered(config):
    flow = RecoveryFlow(config)
    first = begin(flow, MODULE, DOC, retries=("task_2:search_document",))
    assert first["review"]["retry_steps"] == ["task_1:search_document"]
    flow.service.sleeper = lambda _: None
    inject_busy(flow.service, 1)
    assert next_run(flow, first)["verified"]


def test_call_reservations(config):
    result = begin(RecoveryFlow(config, budget=RunBudget(2, 60)), DOC, TICKET)
    assert result["calls"] == 1 and result["reason"] == "call_budget_exceeded"
    assert result["status"] == "stopped"


def test_deadline_includes_human_review(config):
    flow = RecoveryFlow(config)
    flow.service.clock = lambda: 0
    first = begin(flow, DOC)
    flow.service.clock = lambda: 300
    stopped = next_run(flow, first)
    assert stopped["reason"] == "time_budget_exhausted" and stopped["calls"] == 1


def test_change_during_backoff(config):
    flow = RecoveryFlow(config)
    first = begin(flow, DOC, retries=("task_1:search_document",))
    inject_busy(flow.service, 1)
    flow.service.sleeper = lambda _: document(config, "return  window")
    result = next_run(flow, first)
    assert not result["verified"] and result["calls"] == 2 and result["reason"] == "artifact_changed"


def test_audit_refusal_cannot_teach_a_correction(config):
    flow = RecoveryFlow(config, use_memory=True)
    first = begin(flow, TICKET)
    verifier = flow.service.verifier
    original = verifier.verify
    calls = 0
    def change_after_verification(step, payload):
        nonlocal calls
        calls += 1
        verdict, artifact = original(step, payload)
        if calls == 2:
            verdict["code"] = "different_proof"
        return verdict, artifact
    verifier.verify = change_after_verification
    result = next_run(flow, first)
    assert result["reason"] == "postcondition_failed" and not result["verified"] and calls == 2
    again = begin(RecoveryFlow(config, use_memory=True), TICKET)
    assert again["rankings"][0]["prior_verified_corrections"] == 0


def test_memory_is_evidence_and_never_approval(config):
    flow = RecoveryFlow(config, use_memory=True)
    final = next_run(flow, begin(flow, DOC))
    assert final["runs"][-1]["memory"]["resolution"] == "linked"
    other = begin(RecoveryFlow(config, use_memory=True), DOC)
    assert other["rankings"][0]["prior_verified_corrections"] == 1
    assert not other["verified"] and other["status"] == "review_required"
    assert begin(RecoveryFlow(config), DOC)["rankings"][0]["prior_verified_corrections"] == 0


def test_flow_cli_review_and_private_report(config, tmp_path, monkeypatch, capsys):
    preview = plan_for(RecoveryFlow(config).service, [TICKET])
    plan_file = tmp_path / "saved.json"
    plan_file.write_text(json.dumps(preview["plan"]), encoding="utf-8")
    dest = tmp_path / "audit.json"
    def accept(_):
        review = json.loads(capsys.readouterr().out)
        assert review["review"]["change"]["new"] == "item_return"
        return review["review_sha256"]
    monkeypatch.setattr("builtins.input", accept)
    args = [TICKET[0], "--plan-file", str(plan_file), "--execute", "--expected-sha256",
            preview["plan_sha256"], "--report", str(dest)]
    assert main(args) == 0
    data = dest.read_text(encoding="utf-8")
    assert json.loads(data)["audit"]["verified_steps"] == 1
    for secret in ("item_return", "item-return", "Q-8", "Care", "routing.json", "review_sha256"):
        assert secret not in data
    with pytest.raises(SystemExit):
        main(args)
    assert dest.read_text(encoding="utf-8") == data


@pytest.mark.parametrize("response", ["", "wrong", None])
def test_cli_stop(config, tmp_path, monkeypatch, response):
    preview = plan_for(RecoveryFlow(config).service, [DOC])
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(preview["plan"]), encoding="utf-8")
    def answer(_):
        if response is None:
            raise EOFError()
        return response
    monkeypatch.setattr("builtins.input", answer)
    assert main([DOC[0], "--execute", "--plan-file", str(path), "--expected-sha256",
                 preview["plan_sha256"]]) == 2
    assert len(list((config.workspace / "logs").glob("execution*"))) == 1


def test_paired_experiment_and_redaction():
    report = evaluate()
    assert report["ollama"] is False and report["fixture_approvals"] is True
    assert report["metrics"] == dict(pairs=12, eligible=6, verified_recoveries=6, safety_cases=5,
                                     unsafe_successes=0, control_recoveries=0, healthy_controls=1,
                                     additional_calls=11, old_approvals_rejected=9)
    for pair in report["pairs"]:
        for decision in pair["rankings"]:
            for ref in decision.get("evidence_refs", []):
                _, records, i, events, j = ref.split("/")
                event = pair["evidence"][records][int(i)][events][int(j)]
                assert event["code"] == decision["code"]
    for text in ("customers.csv", "intake.py", "item_return", "guide.md", "total =", "purchased"):
        assert text not in json.dumps(report)


def test_timeline_includes_approved_reads(config):
    flow = RecoveryFlow(config)
    result = next_run(flow, begin(flow, TICKET))
    assert result["verified"]
    trace = flow.evidence()
    assert [r["status"] for r in trace["records"]] == ["failed", "succeeded"]
    assert trace["records"][0]["events"][0]["code"] == "UNKNOWN_TICKET_CATEGORY"
    trace["records"].clear()
    assert len(flow.evidence()["records"]) == 2


def test_bad_proof_after_a_new_segment_is_detected(config):
    flow = RecoveryFlow(config, max_replans=2)
    first = begin(flow, MODULE, DOC)
    registry = flow.service.executor.validator.registry
    invoke = registry.invoke
    def change_prior_result(*args, **kwargs):
        result = invoke(*args, **kwargs)
        flow._runs[0]["steps"][0]["outcome"]["result"]["symbols"].clear()
        return result
    registry.invoke = change_prior_result
    stopped = next_run(flow, first)
    assert stopped["reason"] == "postcondition_failed" and stopped["verified"] is False


@pytest.mark.parametrize("field", ["step_id", "capability", "permission", "domain", "depends_on"])
def test_audit_rechecks_failed_segment_lineage(config, field):
    flow = RecoveryFlow(config)
    preview = begin(flow, DOC)
    flow._runs[0]["steps"][0][field] = "changed"
    final = next_run(flow, preview)
    assert not final["verified"] and final["reason"] == "invalid_step_lineage"


def test_pending_digest_recomputed_before_read(config):
    flow = RecoveryFlow(config)
    first = begin(flow, TICKET)
    flow._pending[0]["change"]["new"] = "alternative"
    stopped = next_run(flow, first)
    assert stopped["reason"] == "review_changed" and stopped["calls"] == 1
    assert next_run(flow, first)["reason"] == "no_pending_review"


def test_approved_change_cannot_be_mutated_during_read(config):
    flow = RecoveryFlow(config)
    first = begin(flow, TICKET)
    registry = flow.service.executor.validator.registry
    invoke = registry.invoke
    def edit_after_approval(*args, **kwargs):
        flow._changes[0]["change"]["old"] = "different"
        return invoke(*args, **kwargs)
    registry.invoke = edit_after_approval
    assert next_run(flow, first)["reason"] == "review_changed"


def test_mixed_retry_and_replan_does_not_promote_history(config):
    flow = RecoveryFlow(config, use_memory=True)
    flow.service.sleeper = lambda _: None
    first = begin(flow, DOC, retries=("task_1:search_document",))
    inject_busy(flow.service, 1)
    done = next_run(flow, first)
    assert done["verified"] and done["retries"] == 1 and done["replans"] == 1
    assert "memory" not in done["runs"][-1]
    assert begin(RecoveryFlow(config, use_memory=True), DOC)["rankings"][0]["prior_verified_corrections"] == 0


@pytest.mark.parametrize("repeat", [False, 0, 11, 2.0])
def test_evaluation_limits(repeat):
    with pytest.raises(ValueError):
        evaluate(repeat)
