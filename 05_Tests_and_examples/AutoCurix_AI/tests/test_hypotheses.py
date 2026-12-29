"""Phase 6C is a consumer of 6B evidence, outside the execution and approval paths."""
from copy import deepcopy
from dataclasses import replace
import errno
import json

import pytest

from PhoenixAI_6B_Demo import exercise
from phoenix import domains, local_inputs
from phoenix.capabilities import Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import RunBudget
from phoenix.evidence import EvidenceRecorder
from phoenix.evidence_rules import Rule
from phoenix.execution import ExecutionApproval
from phoenix.hypotheses import HypothesisEngine, InvalidEvidence, main
from phoenix.hypothesis_rules import Candidate
from phoenix.plan_validation import MAX_BYTES


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    return exercise(tmp_path_factory.mktemp("sample")).snapshot()


@pytest.fixture
def history(sample):
    return deepcopy(sample)


@pytest.fixture
def service(tmp_path, monkeypatch):
    root = tmp_path / "work"
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(root))
    config = Config(root)
    config.initialize()
    for folder in ("sources", "documents", "business"):
        (root / folder).mkdir()
    (root / "documents/policy.md").write_text("Private receipt procedure", encoding="utf-8")
    (root / "sources/scan.py").write_text("if False\n    pass", encoding="utf-8")
    (root / "business/routing.json").write_text(
        '{"sales":{"queue":"PrivateQueue","response_hours":3}}', encoding="utf-8")
    coordinator = domains.build_coordinator(config, use_memory=True)
    coordinator.sleeper = lambda wait: None
    return coordinator


@pytest.fixture
def engine(service):
    return HypothesisEngine(service.executor.validator.registry)


SEARCH = ("search_document", "Search document policy.md for receipt",
          {"document": "policy.md", "query": "receipt"})
BAD_TICKET = ("route_ticket", "Route ticket KU-920 with category sale", {"ticket": "KU-920", "category": "sale"})


def perform(service, *actions, retries=0, approve=True, correction=None):
    recorder = EvidenceRecorder(service.executor.validator.registry)
    spans = [{"source": ("and then " if i else "") + text, "capability": cap, "arguments": args}
             for i, (cap, text, args) in enumerate(actions)]
    text = " ".join(s["source"] for s in spans)
    preview = domains.preview_tasks(service, text, spans)
    assert preview["status"] in ("valid", "review_required"), preview
    plan = preview["plan"]
    approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
    if retries:
        approval = replace(approval, recovery=RecoveryPolicy((plan["steps"][0]["id"],), retries))
    session = domains.repair_session(service)
    result = session.start(plan, objective=text, approval=approval if approve else None)
    recorder.record("execution", result, plan)
    if correction:
        revision = session.propose(correction)
        assert revision["status"] == "review_required"
        recorder.record("repair_preview", revision)
        final = session.resume(reviewed_sha256=revision["repair_sha256"])
        recorder.record("continuation", final, revision["remaining_plan"])
    return recorder.snapshot()


def options(case):
    return {item["key"] for item in case["candidates"]}


def resolve(doc, pointer):
    assert pointer.startswith("#/")
    for part in pointer[2:].split("/"):
        doc = doc[int(part)] if isinstance(doc, list) else doc[part]
    return doc


def test_actual_previous_release_demo(sample, engine):
    before = deepcopy(sample)
    report = engine.generate(sample)
    assert before == sample and engine.generate(sample) == report
    assert report["summary"] == {"records": 10, "events": 4, "incidents": 4, "with_candidates": 4}
    assert not report["execution_authorized"] and not report["diagnosis_confirmed"]
    assert [s["domain"] for s in report["incidents"]] == [
        "data_science", "software_engineering", "research_assistant", "business_automation"]
    for incident in report["incidents"]:
        assert len(options(incident)) >= 2 and incident["status"] == "proposed"
        assert all(c["check"] and c["possibility"] for c in incident["candidates"])
        for ref in incident["evidence_refs"]:
            assert resolve(sample, ref)["code"] == incident["code"]
        for ref in incident["context_refs"]:
            assert isinstance(resolve(sample, ref), dict)
    ticket = report["incidents"][-1]
    assert ticket["follow_up"] == "verified_correction"
    assert ticket["downstream_skips"] == ["task_4:train_classifier"]
    assert resolve(sample, ticket["follow_up_ref"])["original_step_id"] == ticket["step_id"]
    report["incidents"][0]["facts"]["column_count"] = 88
    assert before == sample


def test_success_and_empty_history_generate_no_invented_failures(service, engine):
    assert engine.generate(perform(service, SEARCH))["incidents"] == []
    assert engine.generate(EvidenceRecorder(service.executor.validator.registry).snapshot())["incidents"] == []


def test_unchanged_project_and_no_dispatch_on_analysis(service, engine, history, monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected model, execution, registry or retry access")
    registry = service.executor.validator.registry
    monkeypatch.setattr(registry, "invoke", forbidden)
    monkeypatch.setattr(service, "execute", forbidden)
    monkeypatch.setattr(domains.OllamaClient, "generate", forbidden)
    monkeypatch.setattr(service, "sleeper", forbidden)
    monkeypatch.setattr(local_inputs, "_read", forbidden)
    original = list(tmp_path.rglob("*"))
    assert engine.generate(history)["summary"]["with_candidates"] == 4
    assert list(tmp_path.rglob("*")) == original


def test_single_column_adds_an_ingestion_alternative(service, engine, tmp_path):
    source = tmp_path / "work/datasets/revenue.csv"
    source.write_text("department^amount\nnorth^800\nsouth^220\n", encoding="utf-8")
    plan = ("train_regressor", "Train a regressor on revenue.csv with target amount",
            {"file_name": "revenue.csv", "target": "amount"})
    first, = engine.generate(perform(service, plan))["incidents"]
    assert first["facts"]["column_count"] == 1 and "single_column_parse" in options(first)
    source.write_text("department,net\nnorth,800\nsouth,220\n", encoding="utf-8")
    second, = engine.generate(perform(service, plan))["incidents"]
    assert second["facts"]["column_count"] == 2 and "single_column_parse" not in options(second)


def test_source_context_and_reported_line(service, engine):
    module = ("inspect_module", "Inspect module scan.py", {"module": "scan.py"})
    case, = engine.generate(perform(service, module))["incidents"]
    assert "parser_compatibility" in options(case) and "source_boundary" not in options(case)
    assert case["facts"] == {"line": 1} and "scan.py" not in json.dumps(case)


@pytest.mark.parametrize("action", [
    ("search_document", "Search document absent.txt for rates", {"document": "absent.txt", "query": "rates"}),
    ("inspect_module", "Inspect module absent.py", {"module": "absent.py"}),
    ("train_classifier", "Train a classifier on absent.csv with target active",
     {"file_name": "absent.csv", "target": "active"}),
])
def test_missing_resource_alternatives_generalize(service, engine, action):
    case, = engine.generate(perform(service, action))["incidents"]
    assert options(case) == {"input_binding", "input_availability"}
    assert "absent." not in json.dumps(case)


def test_real_repair_and_recurrence_are_distinct(service, engine):
    timeline = perform(service, BAD_TICKET, correction="sales")
    before = deepcopy(timeline)
    before["records"].pop()
    pending, = engine.generate(before)["incidents"]
    corrected, = engine.generate(timeline)["incidents"]
    later, = engine.generate(perform(service, BAD_TICKET))["incidents"]
    assert "policy_coverage" in options(pending) and pending["follow_up"] == "none"
    assert corrected["follow_up"] == "verified_correction" and "concurrent_revision" in options(corrected)
    assert later["prior_verified_corrections"] == 1 and "recurring_input_mismatch" in options(later)
    assert later["follow_up"] == "none"
    assert all(v not in json.dumps([corrected, later]) for v in ("KU-920", "PrivateQueue", '"sales"', '"sale"'))


def test_transitive_skips_are_not_failures(service, engine):
    code = ("inspect_module", "Inspect module scan.py", {"module": "scan.py"})
    report = engine.generate(perform(service, BAD_TICKET, SEARCH, code))
    case, = report["incidents"]
    assert case["downstream_skips"] == ["task_2:search_document", "task_3:inspect_module"]
    assert report["summary"]["events"] == 1


def inject(monkeypatch, numbers):
    read = local_inputs._read
    faults = iter(numbers)

    def attempt(*args):
        error = next(faults, None)
        if error:
            raise OSError(error, "secret diagnostic")
        return read(*args)
    monkeypatch.setattr(local_inputs, "_read", attempt)


@pytest.mark.parametrize("number,base,repeated", [
    (errno.EBUSY, "resource_contention", "persistent_contention"),
    (errno.ETIMEDOUT, "read_latency", "persistent_latency"),
])
def test_attempt_grouping_and_stop_are_distinct(service, engine, monkeypatch, number, base, repeated):
    inject(monkeypatch, [number, number])
    doc = perform(service, SEARCH, retries=1)
    incident, stop = engine.generate(doc)["incidents"]
    assert options(incident) == {base, repeated} and incident["attempts"] == [1, 2]
    assert [resolve(doc, ref)["attempt"] for ref in incident["evidence_refs"]] == [1, 2]
    assert stop["code"] == "retry_budget_exhausted" and options(stop) == {"retry_cap"}
    assert stop["preceding_event_ref"] == incident["evidence_refs"][-1]
    assert stop["budget"]["retries_used"] == 1
    assert "secret diagnostic" not in json.dumps(incident)


def test_changed_io_condition_is_a_separate_observation(service, engine, monkeypatch):
    inject(monkeypatch, [errno.EBUSY, errno.ETIMEDOUT])
    busy, slow, stop = engine.generate(perform(service, SEARCH, retries=1))["incidents"]
    assert busy["attempts"] == [1] and slow["attempts"] == [2]
    assert options(busy) == {"resource_contention"} and options(slow) == {"read_latency"}
    assert stop["preceding_event_ref"] == slow["evidence_refs"][0]


def test_verified_retry_is_local_even_when_later_step_failed(service, engine, monkeypatch):
    inject(monkeypatch, [errno.EBUSY])
    first, later = engine.generate(perform(service, SEARCH, BAD_TICKET, retries=1))["incidents"]
    assert first["follow_up"] == "step_verified_after_retry"
    assert "short_lived_obstruction" in options(first) and "persistent_contention" not in options(first)
    assert later["follow_up"] == "none" and "short_lived_obstruction" not in options(later)


def test_no_retry_grant_does_not_imply_persistent_lock(service, engine, monkeypatch):
    inject(monkeypatch, [errno.EBUSY])
    case, = engine.generate(perform(service, SEARCH))["incidents"]
    assert options(case) == {"resource_contention"} and case["follow_up"] == "none"


def test_retry_then_verified_success_is_still_explained(service, engine, monkeypatch):
    inject(monkeypatch, [errno.ETIMEDOUT])
    case, = engine.generate(perform(service, SEARCH, retries=1))["incidents"]
    assert case["occurrences"] == 1 and case["follow_up"] == "step_verified_after_retry"


def test_verifier_and_tool_are_distinguished(service, engine, monkeypatch):
    reg = service.executor.validator.registry
    invoke = reg.invoke

    def alter(*args, **kwargs):
        outcome = invoke(*args, **kwargs)
        outcome["result"]["matching_lines"] = 404
        return outcome

    monkeypatch.setattr(reg, "invoke", alter)
    case, = engine.generate(perform(service, SEARCH))["incidents"]
    assert case["origin"] == "verifier" and "adapter_result_mismatch" in options(case)
    assert "phrase_difference" not in options(case)


def test_approval_and_preflight_stops_never_implicate_tools(service, engine, tmp_path):
    denied, = engine.generate(perform(service, SEARCH, approve=False))["incidents"]
    assert options(denied) == {"review_gap"} and "step_id" not in denied
    service.budget = RunBudget(0)
    limit, = engine.generate(perform(service, SEARCH))["incidents"]
    assert options(limit) == {"call_capacity"} and limit["budget"]["calls_used"] == 0
    assert not list((tmp_path / "work/logs").glob("execution_*"))


@pytest.mark.parametrize("reason,key", [
    ("invalid_llm_response", "response_contract"), ("llm_unavailable", "local_model_access"),
    ("clarification_required", "ambiguous_request"), ("unsupported", None)])
def test_planning_context_only(service, engine, reason, key):
    history = EvidenceRecorder(service.executor.validator.registry)
    history.record("preview", domains.blocked("upstream_blocked", upstream_status=reason, stage="selection"))
    case, = engine.generate(history.snapshot())["incidents"]
    assert case["origin"] == "planning" and case["stage"] == "selection"
    assert options(case) == ({key} if key else set())


def test_unrecognized_failure_does_not_become_a_cause(engine, history):
    event = history["records"][1]["events"][0]
    for key in ("stage", "facts", "field"):
        event.pop(key)
    event.update(code="unrecognized_failure", category="unknown")
    history["event_counts"].update(unknown=1, input=2)
    case = engine.generate(history)["incidents"][0]
    assert case["status"] == "insufficient_evidence" and case["candidates"] == []


def test_incomplete_observation_remains_unknown(engine, service):
    recorder = EvidenceRecorder(service.executor.validator.registry)
    recorder.record("execution", {"schema_version": 1, "status": "succeeded", "verified": True})
    case, = engine.generate(recorder.snapshot())["incidents"]
    assert case["origin"] == "observer" and not case["candidates"]


def test_extra_attributes_are_never_copied_or_used(engine, history):
    expected = engine.generate(history)
    secret = "PRIVATE_TEXT"
    history.update(secret=secret)
    history["records"][1].update(trace=secret, instructions=secret)
    history["records"][1]["steps"][0].update(arguments={"secret": secret})
    history["records"][1]["events"][0].update(candidates=[secret], error=secret)
    assert engine.generate(history) == expected and secret not in json.dumps(expected)


@pytest.mark.parametrize("path,value", [
    ("schema_version", True), ("execution_authorized", 1), ("kind", "other"),
    ("event_counts/input", 4), ("event_counts/syntax", True),
    ("records/1/run_id", "not-a-run"), ("records/1/verified", True),
    ("records/1/events/0/facts/column_count", True), ("records/1/events/0/facts/requested_present", True),
    ("records/1/events/0/facts", {"column_count": 2, "requested_present": False, "text": "private"}),
    ("records/1/events/0/field", "model"), ("records/1/events/0/origin", "planning"),
    ("records/1/events/0/stage", "model_selection"), ("records/1/events/0/code", "UNKNOWN_TICKET_CATEGORY"),
    ("records/1/events/0/ref", "#/steps/5/outcome"), ("records/1/events/0/attempt", True),
    ("records/1/steps/0/domain", "business_automation"), ("records/1/steps/0/permission", "write"),
    ("records/1/steps/0/contract_version", 2), ("records/1/steps/0/attempts", 2),
    ("records/1/steps/0/verified", True), ("records/1/budget/calls_used", 0),
    ("records/1/history/verified_corrections", 2), ("records/3/events/0/facts/line", 0),
    ("records/5/events/0/facts/matches", False), ("records/5/events/0/facts/matches", 1),
    ("records/7/events/0/facts/category_count", 0), ("records/7/steps/1/depends_on", ["task_3:route_ticket"]),
    ("records/7/steps/3/impact", "not_reached"), ("records/7/steps/3/attempts", 1),
    ("records/9/original_run_id", "a" * 32), ("records/9/reused_count", 1),
    ("records/9/steps/0/original_step_id", "task_4:train_classifier"),
    ("records/9/steps/0/verified", False), ("records/7/steps/0/artifact_verified", False),
])
def test_reject_mismatched_evidence(engine, history, path, value):
    parent, _, name = path.rpartition("/")
    node = resolve(history, "#/" + parent) if parent else history
    node[name] = value
    with pytest.raises(InvalidEvidence):
        engine.generate(history)


def test_run_identity_reuse_and_wrong_correction_link(engine, history):
    history["records"][9]["original_run_id"] = history["records"][1]["run_id"]
    with pytest.raises(InvalidEvidence):
        engine.generate(history)
    history["records"].pop()
    history["records"][1]["run_id"] = history["records"][3]["run_id"]
    with pytest.raises(InvalidEvidence):
        engine.generate(history)


def test_consecutive_runs_do_not_share_incidents(engine, service, monkeypatch):
    inject(monkeypatch, [errno.EBUSY, errno.EBUSY])
    doc = perform(service, SEARCH)
    doc["records"] += perform(service, SEARCH)["records"]
    doc["event_counts"]["transient"] = 2
    a, b = engine.generate(doc)["incidents"]
    assert a["occurrences"] == b["occurrences"] == 1
    assert a["evidence_refs"] != b["evidence_refs"]


def test_unknown_condition_cannot_become_a_lock_hypothesis(engine, service, monkeypatch):
    inject(monkeypatch, [errno.EBUSY])
    doc = perform(service, SEARCH)
    facts = doc["records"][0]["events"][0]["facts"]
    facts["io_condition"] = "unspecified"
    assert engine.generate(doc)["incidents"][0]["candidates"] == []
    facts["io_condition"] = "secret"
    with pytest.raises(InvalidEvidence):
        engine.generate(doc)


def test_plugin_registration_is_contract_scoped_and_cannot_dispatch():
    registry = CapabilityRegistry()
    registry.register(Capability(name="count_bins", domain="inventory", description="Count bins", arguments={}),
                      lambda *_: pytest.fail("Unexpected invocation"))
    contract = "inventory", "count_bins", 1
    rule = Rule("input", "INPUT", "analysis")
    candidate = Candidate("no_inventory", "The inventory may be empty.", "Compare the approved inventory count.")
    definition = {"NO_BINS": (rule, [candidate])}
    engine = HypothesisEngine(registry, extensions={contract: definition})
    doc = {"schema_version": 1, "kind": "failure_evidence", "execution_authorized": False,
           "event_counts": {"input": 1}, "records": [{
               "status": "failed", "phase": "execution", "verified": False, "run_id": "2" * 32,
               "steps": [{"step_id": "task_1:count_bins", "domain": "inventory", "capability": "count_bins",
                          "attempts": 1, "verified": False, "artifact_verified": False, "depends_on": [],
                          "contract_version": 1, "permission": "read", "status": "failed"}],
               "budget": {"max_calls": 1, "calls_used": 1, "max_retries": 0, "retries_used": 0},
               "events": [{"origin": "tool", "code": "NO_BINS", "category": "input", "stage": "analysis",
                           "attempt": 1, "facts": {}, "step_id": "task_1:count_bins", "ref": "#/steps/0/outcome"}]}]}
    incident, = engine.generate(doc)["incidents"]
    assert options(incident) == {"no_inventory"}
    with pytest.raises(InvalidEvidence):
        HypothesisEngine(registry).generate(doc)
    with pytest.raises(ValueError):
        HypothesisEngine(registry, extensions={("inventory", "count_bins", 2): definition})
    with pytest.raises(ValueError):
        HypothesisEngine(registry, extensions={contract: {"TEMPORARY_EXECUTION": (rule, [candidate])}})


def test_cli_analyzes_existing_redacted_file_without_workspace(tmp_path, sample, monkeypatch, capsys):
    workspace = tmp_path / "no-workspace"
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(workspace))
    source = tmp_path / "existing.json"
    source.write_text(json.dumps(sample), encoding="utf-8-sig")
    before = source.read_bytes()
    dest = tmp_path / "new.json"
    assert main([str(source), "--output", str(dest)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result == json.loads(dest.read_text(encoding="utf-8"))
    assert result["summary"]["incidents"] == 4
    assert not workspace.exists() and source.read_bytes() == before
    assert all(s not in json.dumps(result) for s in ("retuns", "handbook.md", "customers.csv", "CX-208", "purchased"))
    assert main([str(source)]) == 0 and json.loads(capsys.readouterr().out) == result


@pytest.mark.parametrize("dest", ["current.json", "existing.json", "invalid.log", "work/other.json"])
def test_report_cannot_replace_inputs_or_write_agent_data(dest, service, sample, tmp_path):
    path = tmp_path / dest
    source = tmp_path / "current.json"
    source.write_text(json.dumps(sample), encoding="utf-8")
    (tmp_path / "existing.json").write_text("personal file", encoding="utf-8")
    old = path.read_bytes() if path.exists() else None
    with pytest.raises(SystemExit) as error:
        main([str(source), "--output", str(path)])
    assert error.value.code == 2 and old == (path.read_bytes() if path.exists() else None)


@pytest.mark.parametrize("raw", [
    b"[]", b"\xff", b"{}", b"not JSON", b'{"a":1,"a":2}', b'{"a":NaN}',
    b'{"private":"DO_NOT_PRINT"}', b"[" * 1200 + b"]" * 1200,
])
def test_invalid_report_does_not_create_output_or_echo_raw_data(raw, tmp_path, capsys):
    source, dest = tmp_path / "input.json", tmp_path / "summary.json"
    source.write_bytes(raw)
    with pytest.raises(SystemExit) as error:
        main([str(source), "--output", str(dest)])
    assert error.value.code == 2 and not dest.exists()
    assert "DO_NOT_PRINT" not in capsys.readouterr().err


def test_size_limits_and_duplicate_json_are_applied_before_analysis(sample, tmp_path):
    path = tmp_path / "evidence.json"
    raw = json.dumps(sample)
    for contents in ['{"schema_version":1,' + raw[1:], " " * MAX_BYTES + raw]:
        path.write_text(contents, encoding="utf-8")
        with pytest.raises(SystemExit) as error:
            main([str(path)])
        assert error.value.code == 2


def test_preflight_verifier_gap_has_no_claim_about_an_output(engine, service):
    service.verifier._checks.pop(("research_assistant", "search_document", 1))
    event, = engine.generate(perform(service, SEARCH))["incidents"]
    assert event["origin"] == "supervisor" and "step_id" not in event
    assert options(event) == {"missing_verifier_registration"}


def test_missing_target_cannot_be_attributed_to_an_unrelated_dataset_operation(engine, history):
    record = history["records"][1]
    record["steps"][0].update(capability="list_datasets", step_id="task_1:list_datasets")
    record["events"][0].update(step_id="task_1:list_datasets")
    with pytest.raises(InvalidEvidence):
        engine.generate(history)
