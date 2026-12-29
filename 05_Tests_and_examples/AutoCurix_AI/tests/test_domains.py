"""Multi-domain integration through real contracts, execution, diagnosis and evidence."""
from dataclasses import replace
import errno
import json
import os

import pytest

from phoenix import domains, local_inputs
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import RunBudget
from phoenix.coordination_demo import build_coordinator as original_coordinator
from phoenix.execution import ExecutionApproval
from phoenix.work_adapters import READS


MODULE = {"source": "Inspect module notifier.py", "capability": "inspect_module",
          "arguments": {"module": "notifier.py"}}
PAPER = {"source": "Search document guide.txt for reset token", "capability": "search_document",
         "arguments": {"document": "guide.txt", "query": "reset token"}}
TICKET = {"source": "Route ticket S-513 with category account", "capability": "route_ticket",
          "arguments": {"ticket": "S-513", "category": "account"}}
SYNTAX = {"source": "Check Python syntax of count = 9", "capability": "check_python_syntax",
          "arguments": {"source": "count = 9"}}
DATA = {"source": "List available dataset files", "capability": "list_datasets", "arguments": {}}
RULES = {"account": {"queue": "RecoveryTeam", "response_hours": 2},
         "billing": {"queue": "Accounts", "response_hours": 24}}


def changed(task, field, value):
    old = task["arguments"][field]
    return {**task, "source": task["source"].replace(old, value),
            "arguments": {**task["arguments"], field: value}}


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(tmp_path))
    for folder in ("documents", "business", "sources"):
        (tmp_path / folder).mkdir()
    (tmp_path / "sources/notifier.py").write_text(
        "raise RuntimeError('this code must never run')\nclass Mailer:\n"
        "    def send(self): pass\nasync def notify(): pass\n", encoding="utf-8")
    (tmp_path / "documents/guide.txt").write_text(
        "Support policy\nKeep the Reset Token private.\nEnd\n", encoding="utf-8")
    (tmp_path / "business/routing.json").write_text(json.dumps(RULES), encoding="utf-8")
    return Config(tmp_path)


def plan(service, *tasks):
    spans = [{**item, "source": ("and then " if n else "") + item["source"]}
             for n, item in enumerate(tasks)]
    text = " ".join(item["source"] for item in spans)
    report = domains.preview_tasks(service, text, spans)
    assert report["status"] in {"valid", "review_required"}, report
    assert report["execution_authorized"] is False
    return report["plan"], ExecutionApproval(report["plan_sha256"], dependencies_reviewed=len(tasks) > 1)


def start(service, *tasks, retries=0):
    preview, approval = plan(service, *tasks)
    if retries:
        approval = replace(approval, recovery=RecoveryPolicy((preview["steps"][0]["id"],), retries))
    session = domains.repair_session(service)
    return session, session.start(preview, objective=preview["objective"], approval=approval)


def journal(config):
    return [json.loads(line) for path in (config.workspace / "logs").glob("execution_*.jsonl")
            for line in path.read_bytes().splitlines()]


def test_catalog_is_additive_and_all_previous_contracts_match(config):
    legacy = original_coordinator(config).executor.validator.registry
    baseline = legacy.discover()
    service = domains.build_coordinator(config)
    current = service.executor.validator.registry.discover()
    assert [entry for entry in current if entry["name"] not in {r.contract.name for r in READS}] == baseline
    assert len(current) == len(baseline) + 3
    assert legacy.discover() == original_coordinator(config).executor.validator.registry.discover()
    assert not journal(config)
    assert not (config.workspace / "memory").exists()


def test_all_four_domains_share_the_same_review_and_verification(config):
    service = domains.build_coordinator(config)
    sequence = [MODULE, PAPER, TICKET, DATA]
    preview, approval = plan(service, *sequence)
    denied = service.execute(preview, objective=preview["objective"],
                             approval=replace(approval, dependencies_reviewed=False))
    assert denied["reason"] == "dependency_review_required" and not journal(config)
    _, result = start(service, *sequence)
    assert result["verified"] and result["budget"]["calls_used"] == 4
    assert [r["domain"] for r in result["steps"]] == [
        "software_engineering", "research_assistant", "business_automation", "data_science"]
    code, paper, ticket, _ = [r["outcome"]["result"] for r in result["steps"]]
    assert code["symbols"] == [{"kind": "class", "name": "Mailer", "line": 2},
                               {"kind": "async_function", "name": "notify", "line": 4}]
    assert paper["citations"] == [{"line": 2, "quote": "Keep the Reset Token private."}]
    assert ticket == {**TICKET["arguments"], **RULES["account"], "dispatched": False,
                      "sha256": result["steps"][2]["verification"]["sha256"]}
    assert "memory" not in result and not list((config.workspace / "memory").iterdir())


@pytest.mark.parametrize("task,field,wrong,route", [
    (MODULE, "module", "missing.py", "request_module"),
    (PAPER, "document", "missing.md", "request_document"),
    (PAPER, "query", "ghost phrase", "request_search_phrase"),
    (TICKET, "category", "unknown", "request_ticket_category"),
    (SYNTAX, "source", "count =", "request_source_correction"),
])
def test_repair_and_recurrence_without_substitution(config, task, field, wrong, route):
    bad = changed(task, field, wrong)
    service = domains.build_coordinator(config, use_memory=True)
    session, failure = start(service, bad)
    assert failure["route"] == route and failure["repair"]["field"] == field
    assert failure["memory"]["observation"] == "pending"
    assert failure["memory"]["input"]["prior_failures"] == 0
    review = session.propose(task["arguments"][field])
    assert review["status"] == "review_required" and review["execution_authorized"] is False
    assert session.resume(reviewed_sha256=failure["plan_sha256"])["reason"] == "repair_approval_required"
    final = session.resume(reviewed_sha256=review["repair_sha256"])
    assert final["verified"] and final["memory"]["resolution"] == "linked", final
    assert session.resume(reviewed_sha256=review["repair_sha256"])["status"] == "blocked"
    fresh = domains.build_coordinator(config, use_memory=True)
    _, recurrence = start(fresh, bad)
    assert not recurrence["verified"] and recurrence["repair"]["current"] == wrong
    assert recurrence["memory"]["input"] == {
        "step_id": failure["failed_step_id"], "prior_failures": 1, "verified_corrections": 1,
        "suggestion": {"action": "review_field", "field": field}}
    data = (config.workspace / "memory/recovery_v1.sqlite3").read_bytes()
    for secret in (wrong, "S-513", "RecoveryTeam", "Keep the Reset Token", "notifier.py"):
        assert secret.encode() not in data


def test_explicit_read_policy_cannot_expand_to_unknown_categories(config):
    session, result = start(domains.build_coordinator(config), changed(TICKET, "category", "other"))
    assert result["repair"]["choices"] == ["account", "billing"]
    result["repair"]["choices"].append("invented")
    assert session.propose("invented")["reason"] == "unknown_correction_choice"
    assert session.resume(reviewed_sha256="0"*64)["status"] == "blocked"


@pytest.mark.parametrize("changed_file", [None, "sources/notifier.py", "documents/guide.txt"])
def test_cross_domain_artifacts_verified_before_resuming(config, changed_file):
    service = domains.build_coordinator(config, use_memory=True)
    session, result = start(service, MODULE, PAPER, changed(TICKET, "category", "support"))
    assert result["route"] == "request_ticket_category"
    review = session.propose("account")
    assert [a["step_id"] for a in review["reused"]] == [
        "task_1:inspect_module", "task_2:search_document"]
    if changed_file:
        with (config.workspace / changed_file).open("ab") as f:
            f.write(b"\n")
    final = session.resume(reviewed_sha256=review["repair_sha256"])
    if changed_file:
        assert final["reason"] == "artifact_changed" and not final["execution_authorized"]
    else:
        assert final["verified"] and final["memory"]["resolution"] == "linked"
        assert final["repair"]["total_calls"] == 4
    names = [e["capability"] for e in journal(config) if e["event"] == "step_started"]
    assert names.count("inspect_module") == names.count("search_document") == 1
    assert names.count("route_ticket") == (1 if changed_file else 2)


def test_repair_does_not_override_call_budget(config):
    session, initial = start(domains.build_coordinator(config, budget=RunBudget(2)),
                             PAPER, changed(TICKET, "category", "bad"))
    assert initial["repair"]["reason"] == "call_budget_exceeded"
    assert session.propose("billing")["status"] == "blocked"


def test_no_history_transfer_between_tools_or_fields(config):
    service = domains.build_coordinator(config, use_memory=True)
    session, _ = start(service, changed(PAPER, "document", "lost.txt"))
    assert session.resume(reviewed_sha256=session.propose("guide.txt")["repair_sha256"])["verified"]
    for task in (changed(MODULE, "module", "lost.py"), changed(PAPER, "query", "forgotten")):
        _, new = start(service, task)
        assert new["memory"]["input"]["prior_failures"] == 0


@pytest.mark.parametrize("task", [MODULE, PAPER, TICKET])
@pytest.mark.parametrize("granted,busy,expected", [(0, 1, False), (1, 1, True), (1, 2, False)])
def test_only_approved_busy_reads_retry(config, task, granted, busy, expected, monkeypatch):
    service = domains.build_coordinator(config, use_memory=True)
    waits = []
    service.sleeper = waits.append
    real = local_inputs._read

    def read(*args):
        nonlocal busy
        if busy:
            busy -= 1
            raise OSError(errno.EBUSY, "busy")
        return real(*args)

    monkeypatch.setattr(local_inputs, "_read", read)
    _, result = start(service, task, retries=granted)
    assert result["verified"] is expected
    assert result["budget"]["retries_used"] == granted and waits == [0.2] * granted
    assert result["steps"][0]["attempts"] == granted + 1
    if not granted:
        assert result["route"] == "review_retry"
    elif not expected:
        assert result["route"] == "review_budget"


def test_adaptive_wait_is_based_on_verified_history(config, monkeypatch):
    real = local_inputs._read
    delays = []

    def read(*args):
        if sum(delays) < 0.35:
            raise OSError(errno.EBUSY, "locked")
        return real(*args)

    monkeypatch.setattr(local_inputs, "_read", read)
    for run in range(4):
        service = domains.build_coordinator(config, use_memory=True)
        service.sleeper = delays.append
        delays.clear()
        _, result = start(service, PAPER, retries=2)
        assert result["verified"]
        assert delays == ([0.2, 0.4] if run < 3 else [0.4])
    delays.clear()
    _, result = start(service, PAPER)
    assert not result["verified"] and delays == []


@pytest.mark.parametrize("task,key,wrong", [
    (MODULE, "symbols", []), (PAPER, "matching_lines", True), (PAPER, "citations", []),
    (TICKET, "response_hours", 3), (TICKET, "queue", "Other"), (TICKET, "dispatched", True),
    (PAPER, "sha256", "0"*64)])
def test_falsified_results_never_verify(config, task, key, wrong, monkeypatch):
    service = domains.build_coordinator(config)
    registry = service.executor.validator.registry
    invoke = registry.invoke

    def tamper(*args, **kwargs):
        outcome = invoke(*args, **kwargs)
        outcome["result"][key] = wrong
        return outcome

    monkeypatch.setattr(registry, "invoke", tamper)
    _, result = start(service, task, SYNTAX)
    assert result["reason"] == "verification_failed"
    assert not result["verified"] and result["steps"][1]["status"] == "skipped"


@pytest.mark.parametrize("name", ["../guide.txt", r"..\guide.txt", "/guide.txt", "D:guide.txt",
                                  "NUL.txt", "guide.csv", "guide.txt.", "x\0.txt", "guide.txt:ads"])
def test_filename_policy_at_plan_and_dispatch(config, name):
    service = domains.build_coordinator(config)
    bad = changed(PAPER, "document", name)
    assert domains.preview_tasks(service, bad["source"], [bad])["status"] == "blocked"
    out = service.executor.validator.registry.invoke("search_document", bad["arguments"])
    assert out["status"] == "tool_failed" and not out["retryable"]


@pytest.mark.parametrize("kind", ["symlink", "folder", "hardlink"])
def test_reject_redirected_local_inputs(config, kind):
    path = config.workspace / "documents/guide.txt"
    try:
        if kind == "folder":
            original = path.parent.rename(config.workspace / "other")
            path.parent.symlink_to(original, target_is_directory=True)
        else:
            other = path.rename(config.workspace / "secret.txt")
            if kind == "hardlink":
                os.link(other, path)
            else:
                path.symlink_to(other)
    except OSError as exc:
        pytest.skip(f"Cannot create test link on this filesystem ({exc.errno})")
    _, result = start(domains.build_coordinator(config), PAPER, retries=1)
    assert not result["verified"] and result["budget"]["retries_used"] == 0
    assert result["steps"][0]["outcome"]["failure_code"] == "UNSAFE_LOCAL_INPUT"


@pytest.mark.parametrize("file,content,task,code", [
    ("sources/notifier.py", b"def broken(", MODULE, "MODULE_SYNTAX_ERROR"),
    ("documents/guide.txt", b"\xff", PAPER, "INVALID_LOCAL_TEXT"),
    ("documents/guide.txt", b"", PAPER, "UNSTABLE_LOCAL_INPUT"),
    ("documents/guide.txt", b"reset token" + b"a"*1000, PAPER, "CITATION_LIMIT"),
    ("documents/guide.txt", b"a"*1_000_001, PAPER, "LOCAL_INPUT_TOO_LARGE"),
    ("business/routing.json", b'{"x":{},"x":{}}', TICKET, "INVALID_ROUTING_POLICY"),
    ("business/routing.json", b'{"a":{"queue":"q","response_hours":true}}', TICKET, "INVALID_ROUTING_POLICY"),
    ("business/routing.json", b'{"a":{"queue":"q","response_hours":3,"send":true}}', TICKET, "INVALID_ROUTING_POLICY"),
    ("business/routing.json", b'{"a":{"queue":"q","response_hours":NaN}}', TICKET, "INVALID_ROUTING_POLICY"),
    ("business/routing.json", b'{}', TICKET, "INVALID_ROUTING_POLICY"),
    ("business/routing.json", None, TICKET, "ROUTING_POLICY_MISSING"),
])
def test_bad_input_is_not_retried_or_replaced(config, file, content, task, code):
    path = config.workspace / file
    if content is None:
        path.unlink()
    else:
        path.write_bytes(content)
    _, failed = start(domains.build_coordinator(config), task, retries=1)
    assert failed["steps"][0]["outcome"]["failure_code"] == code
    assert failed["budget"]["retries_used"] == 0 and not failed["verified"]
    assert failed["repair"]["status"] == "blocked"


def test_exact_unicode_line_search_with_bound_and_utf8_bom(config):
    (config.workspace / "documents/guide.txt").write_text(
        ("Fußweg\n" * 13) + "no match", encoding="utf-8-sig")
    _, result = start(domains.build_coordinator(config), changed(PAPER, "query", "FUSSWEG"))
    payload = result["steps"][0]["outcome"]["result"]
    assert payload["matching_lines"] == 13
    assert payload["citations"] == [{"line": i, "quote": "Fußweg"} for i in range(1, 11)]


def test_ordered_model_requests_use_shared_decomposer(config):
    class Scripted:
        def generate(self, prompt, schema):
            if "names" in schema["properties"]:
                text = json.loads(prompt.split("REQUEST JSON:\n")[-1])
                return json.dumps({"names": [task["capability"] for task in (PAPER, TICKET)
                                             if task["source"] in text]})
            assert "arguments" in schema["properties"]
            fields = schema["properties"]["arguments"]["properties"]
            task = PAPER if "query" in fields else TICKET
            return json.dumps({"arguments": task["arguments"], "constraints": [], "questions": []})

    request = f'{PAPER["source"]} and then {TICKET["source"]}'
    service = domains.build_coordinator(config)
    report = domains.preview_request(service, request, Scripted())
    assert report["status"] == "review_required" and not report["execution_authorized"], report
    assert report["plan"] == plan(service, PAPER, TICKET)[0]
    assert not journal(config)


def test_cli_uses_saved_plan_offline_and_prevents_replacement(config, monkeypatch, capsys):
    monkeypatch.setattr(domains, "OllamaClient", lambda *_: pytest.fail("unexpected model call"))
    tasks = config.workspace / "steps.json"
    tasks.write_text(json.dumps([PAPER]), encoding="utf-8")
    saved = config.workspace / "plan.json"
    preview = [PAPER["source"], "--tasks-file", str(tasks), "--save-plan", str(saved)]
    assert domains.main(preview) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "valid" and not report["execution_authorized"]
    assert domains.main(preview) == 1 and not journal(config)
    capsys.readouterr()
    args = [PAPER["source"], "--plan-file", str(saved), "--execute", "--expected-sha256"]
    assert domains.main(args + ["0"*64]) == 1 and not journal(config)
    capsys.readouterr()
    assert domains.main(args + [report["plan_sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["verified"] is True


@pytest.mark.parametrize("bad", ["[]", '{"a":1,"a":2}', "not JSON", '["x"]', "[NaN]"])
def test_invalid_task_file_cannot_call_tools(config, capsys, bad):
    path = config.workspace / "tasks.json"
    path.write_text(bad, encoding="utf-8")
    assert domains.main(["Inspect module sample.py", "--tasks-file", str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "blocked"
    assert not journal(config)


@pytest.mark.parametrize("task,field", [(MODULE, "module"), (TICKET, "category")])
def test_model_sentence_punctuation_keeps_identifiers_exact(config, task, field):
    text = task["source"] + "."

    class Scripted:
        def generate(self, prompt, schema):
            if "names" in schema["properties"]:
                return json.dumps({"names": [task["capability"]]})
            if "tasks" in schema["properties"]:
                return json.dumps({"tasks": [text]})
            args = dict(task["arguments"])
            args[field] += "."
            return json.dumps({"arguments": args, "constraints": [], "questions": []})

    service = domains.build_coordinator(config)
    report = domains.preview_request(service, text, Scripted())
    assert report["status"] == "valid", report
    assert report["plan"]["steps"][0]["arguments"] == task["arguments"]


@pytest.mark.parametrize("win,number,condition", [
    (32, errno.EACCES, "sharing_violation"), (33, errno.EACCES, "sharing_violation"),
    (5, errno.EACCES, None), (None, errno.ETIMEDOUT, "read_timeout"), (None, errno.EACCES, None)])
def test_os_evidence_on_supported_platforms(config, monkeypatch, win, number, condition):
    def fault(*args):
        error = OSError(number, "private info")
        if win is not None:
            error.winerror = win
        raise error

    monkeypatch.setattr(local_inputs, "_read", fault)
    service = domains.build_coordinator(config)
    _, initial = start(service, PAPER)
    failure = initial["steps"][0]["outcome"]
    assert "private info" not in json.dumps(failure)
    assert failure["evidence"].get("io_condition") == condition
    assert failure["retryable"] is (condition is not None)


def test_cli_reviewed_repair_requires_second_decision(config, monkeypatch, capsys):
    bad = changed(TICKET, "category", "unlisted")
    tasks = config.workspace / "tasks.json"
    tasks.write_text(json.dumps([bad]), encoding="utf-8")
    saved = config.workspace / "preview.json"
    assert domains.main([bad["source"], "--tasks-file", str(tasks), "--save-plan", str(saved)]) == 0
    preview = json.loads(capsys.readouterr().out)
    decisions = []

    def answer(prompt):
        report = json.loads(capsys.readouterr().out)
        decisions.append(report)
        if len(decisions) == 1:
            assert report["repair"]["field"] == "category"
            return "billing"
        assert report["change"]["new"] == "billing"
        return report["repair_sha256"]

    monkeypatch.setattr("builtins.input", answer)
    assert domains.main([bad["source"], "--plan-file", str(saved), "--execute",
                         "--expected-sha256", preview["plan_sha256"], "--repair", "--memory"]) == 0
    final = json.loads(capsys.readouterr().out)
    assert len(decisions) == 2 and final["verified"] and final["memory"]["resolution"] == "linked"
    assert final["steps"][0]["outcome"]["result"]["queue"] == "Accounts"


def test_corrected_filename_cannot_escape_workspace(config):
    session, _ = start(domains.build_coordinator(config), changed(PAPER, "document", "absent.txt"))
    assert session.propose("../guide.txt")["status"] == "blocked"
    assert len([e for e in journal(config) if e["event"] == "step_started"]) == 1


def test_runtime_contract_changes_do_not_inherit_retry(config):
    service = domains.build_coordinator(config)
    for task in (MODULE, PAPER, TICKET):
        step = plan(service, task)[0]["steps"][0]
        assert service.recovery.supports(step)
        for change in ({"permission": "write"}, {"contract_version": 2}, {"domain": "other"}):
            assert not service.recovery.supports({**step, **change})


def test_existing_data_science_write_still_needs_separate_approval(config):
    service = domains.build_coordinator(config)
    action = {"source": "Clean dataset invoices.csv and save as cleaned.csv", "capability": "clean_dataset",
              "arguments": {"file_name": "invoices.csv", "output_name": "cleaned.csv"}}
    preview, approval = plan(service, action)
    result = service.execute(preview, objective=preview["objective"], approval=approval)
    assert result["reason"] == "approval_required"
    assert not journal(config)
