"""Real local observations, no Ollama or network in the regression suite."""
from copy import deepcopy
import errno
import json
from pathlib import Path
import shutil

import pytest

from PhoenixAI_6E_Demo import exercise
from phoenix import domains, local_inputs
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import RunBudget
from phoenix.execution import ExecutionApproval
from phoenix.recovery_strategies import StrategySession
from phoenix.reviewed_repair import RepairSession
from phoenix.strategy_rules import RULES, _category, _heading, _phrases, _suffix


def action(name, text, **args):
    return dict(capability=name, source=text, arguments=args)


def query(term="delay period"):
    return action("search_document", "Search document notes.md for " + term,
                  document="notes.md", query=term)


def ticket(category="billing-error"):
    return action("route_ticket", "Route ticket SEC-11 with category " + category,
                  ticket="SEC-11", category=category)


def snippet(source="x = sum([3, 5"):
    return action("check_python_syntax", "Check Python syntax of " + source, source=source)


def target(name="Purchased", learner="train_classifier"):
    command = {"train_classifier": "Train a classifier on", "train_regressor": "Train a regression model on",
               "preprocess_dataset": "Preprocess dataset", "automl_search": "Run AutoML search on"}[learner]
    return action(learner, command + " sales.csv with target " + name,
                  file_name="sales.csv", target=name)


def module():
    return action("inspect_module", "Inspect module check.py", module="check.py")


@pytest.fixture
def config(tmp_path, monkeypatch):
    root = tmp_path / "work"
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(root))
    obj = Config(root)
    obj.initialize()
    for folder in ("documents", "sources", "business"):
        (root / folder).mkdir()
    (root / "documents/notes.md").write_text(
        "Private material, delay   period is 3 days\nA delay  period applies", encoding="utf-8")
    (root / "business/routing.json").write_text(
        '{"billing_error":{"queue":"PrivateTeam","response_hours":2}}', encoding="utf-8")
    (root / "sources/check.py").write_text("t = [3, 5", encoding="utf-8")
    shutil.copyfile(Path(__file__).resolve().parents[1] / "examples/customers.csv", root / "datasets/sales.csv")
    return obj


@pytest.fixture
def session(config):
    s = StrategySession(config)
    s.service.sleeper = lambda _: None
    return s


def perform(session, *requests, allow=True, retries=0, record=True):
    tasks = deepcopy(requests)
    for row in tasks[1:]:
        row["source"] = "and then " + row["source"]
    text = " ".join(t["source"] for t in tasks)
    preview = domains.preview_tasks(session.service, text, list(tasks))
    assert preview["status"] in ("valid", "review_required"), preview
    plan = preview["plan"]
    policy = RecoveryPolicy((plan["steps"][0]["id"],), retries) if retries else None
    approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True, recovery=policy)
    repair = domains.repair_session(session.service)
    result = repair.start(plan, objective=text, approval=approval if allow else None)
    if record:
        before = deepcopy((plan, result))
        session.record("execution", result, plan)
        assert (plan, result) == before
    return plan, result, repair


def options(session):
    return [opt for case in session.strategies(include_values=True)["incidents"] for opt in case["options"]]


def test_demo_uses_real_verified_repairs(tmp_path):
    report = exercise(tmp_path)
    assert not report["execution_authorized"]
    rows = report["scenarios"]
    assert [r["reviewed_fixture_verified"] for r in rows] == [True] * 4 + [False]
    assert [r["suggestions"]["summary"]["options"] for r in rows] == [1, 1, 2, 1, 0]
    assert rows[3]["prior_proofs_reused"] == rows[3]["verified_reads"] == 2
    assert "proposed_value" not in json.dumps(report)


@pytest.mark.parametrize("task,field,value", [
    (target(), "target", "purchased"), (target("CITY"), "target", "city"),
    (snippet(), "source", "x = sum([3, 5])"),
    (snippet("v = {'a': (2 + 1"), "source", "v = {'a': (2 + 1)}"),
    (ticket(), "category", "billing_error"),
])
def test_single_field_options_cannot_approve(session, task, field, value):
    plan, failed, repair = perform(session, task)
    item, = options(session)
    assert item["field"] == field and item["proposed_value"] == value
    assert item["review_required"] is True and item["execution_authorized"] is False
    assert repair.resume(reviewed_sha256=failed["plan_sha256"])["status"] == "blocked"
    assert failed["steps"][0]["attempts"] == 1
    assert failed["status"] == "failed" and plan["steps"][0]["arguments"][field] != value
    item["proposed_value"] = "altered"
    assert options(session)[0]["proposed_value"] == value
    revised = repair.propose(value)
    assert revised["change"]["new"] == value and revised["change"]["field"] == field
    assert revised["status"] == "review_required" and not revised["execution_authorized"]
    assert repair.resume(reviewed_sha256=failed["plan_sha256"])["reason"] == "repair_approval_required"


@pytest.mark.parametrize("operation", ["train_classifier", "train_regressor", "preprocess_dataset", "automl_search"])
def test_shared_target_mechanism_across_read_contracts(session, operation):
    request = target(learner=operation)
    if operation == "automl_search":
        request["arguments"]["task"] = "classification"
        request["source"] += " using classification"
    _, failed, _ = perform(session, request)
    assert failed["steps"][0]["outcome"]["failure_code"] == "TARGET_NOT_FOUND"
    assert options(session)[0]["proposed_value"] == "purchased"


@pytest.mark.parametrize("new_label", ["PurchasedValue", "score", "Aa_99", "renewal_48"])
def test_actual_header_from_current_failure(config, session, new_label):
    (config.workspace / "datasets/sales.csv").write_text("n," + new_label + "\n1,0\n2,1\n", encoding="utf-8")
    perform(session, target(new_label.swapcase()))
    assert [o["proposed_value"] for o in options(session)] == [new_label]


def test_multiple_document_options_and_safe_withdrawal(session):
    _, _, repair = perform(session, query())
    choices = options(session)
    assert [v["proposed_value"] for v in choices] == ["delay   period", "delay  period"]
    assert [v["option"] for v in choices] == [1, 2]
    assert all("rank" not in item and "score" not in item for item in choices)
    revised = repair.propose(choices[1]["proposed_value"])
    session.record("repair_preview", revised)
    assert not options(session)
    done = repair.resume(reviewed_sha256=revised["repair_sha256"])
    assert done["verified"] and done["steps"][0]["outcome"]["result"]["matching_lines"] == 1
    session.record("continuation", done, revised["remaining_plan"])
    case, = session.strategies(include_values=True)["incidents"]
    assert case["status"] == "resolved" and not case["options"]


def test_module_only_supplies_manual_suffix(session, config):
    path = config.workspace / "sources/check.py"
    before = path.read_bytes()
    _, _, repair = perform(session, module())
    option, = options(session)
    assert option["suggested_suffix"] == "]" and option["line"] == 1
    assert "proposed_value" not in option and option["mode"] == "manual_source_review"
    assert repair.propose("other.py")["status"] == "blocked"
    assert path.read_bytes() == before


@pytest.mark.parametrize("task", [target("notfound"), snippet("v ="), ticket("support"), query("insurer")])
def test_inconclusive_never_substitutes(session, task):
    perform(session, task)
    case, = session.strategies(include_values=True)["incidents"]
    assert case["status"] == "withheld" and not case["options"]
    assert case["diagnosis_status"] == "insufficient_evidence"


@pytest.mark.parametrize("task", [target(), query(), ticket(), snippet(), module()])
def test_no_approval_no_suggestion(session, task, monkeypatch):
    monkeypatch.setattr(local_inputs, "_read", lambda *_: pytest.fail("read before approval"))
    _, result, _ = perform(session, task, allow=False)
    assert result["status"] == "blocked" and not options(session)


@pytest.mark.parametrize("task", [target(), query(), ticket(), snippet()])
def test_max_calls_preserved(config, task):
    session = StrategySession(config, budget=RunBudget(1))
    _, failed, _ = perform(session, task)
    assert failed["repair"]["reason"] == "call_budget_exceeded"
    assert not options(session)


@pytest.mark.parametrize("change", ["plan", "digest", "offer", "field", "choices", "step",
                                    "permission", "route", "authorized", "tool", "version", "code"])
def test_disagreement_does_not_produce_a_value(session, change):
    plan, failed, _ = perform(session, ticket(), record=False)
    if change == "plan":
        plan["steps"][0]["arguments"]["category"] = "external"
    elif change == "digest":
        failed["plan_sha256"] = "a" * 64
    elif change == "offer":
        del failed["repair"]
    elif change == "field":
        failed["repair"]["field"] = "ticket"
    elif change == "choices":
        failed["repair"]["choices"] = ["new_value"]
    elif change == "step":
        failed["repair"]["step_id"] = "task_2:route_ticket"
    elif change == "permission":
        failed["repair"]["execution_authorized"] = True
    elif change == "route":
        failed["route"] = "dispatch"
    elif change == "authorized":
        failed["execution_authorized"] = False
    elif change == "tool":
        failed["steps"][0]["outcome"]["tool"] = "search_document"
    elif change == "version":
        plan["steps"][0]["contract_version"] = 2
    else:
        failed["steps"][0]["outcome"]["failure_code"] = "UNRECOGNIZED"
    session.record("execution", failed, plan)
    assert not options(session)


def test_no_authority_from_imported_report(session, config):
    perform(session, query())
    saved = session.strategies(include_values=True)
    saved["execution_authorized"] = True
    other = StrategySession(config)
    other.record("execution", saved)
    assert not options(other)
    assert not other.strategies()["execution_authorized"]


def test_new_observation_retires_old_candidates(session):
    perform(session, ticket())
    assert options(session)
    _, result, _ = perform(session, query("period"))
    assert result["verified"] and not options(session)


@pytest.mark.parametrize("disclose", [False, 1, "yes", [], None])
def test_redacted_by_default(session, disclose):
    perform(session, query())
    data = json.dumps(session.strategies(include_values=disclose))
    for s in ("proposed_value", "delay", "Private", "notes.md", "sha256", "3 days"):
        assert s not in data
    assert "proposed_value" not in json.dumps(session.strategies())
    assert "delay" not in json.dumps(session.snapshot())
    assert "delay" not in json.dumps(session.diagnose())


def test_no_model_no_tool_or_reopen_to_generate(session, monkeypatch):
    plan, failed, _ = perform(session, query(), record=False)
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected call from advice")
    monkeypatch.setattr(RepairSession, "resume", forbidden)
    monkeypatch.setattr(RepairSession, "propose", forbidden)
    monkeypatch.setattr(session.service, "execute", forbidden)
    monkeypatch.setattr(domains.OllamaClient, "generate", forbidden)
    monkeypatch.setattr(local_inputs, "_read", forbidden)
    session.record("execution", failed, plan)
    assert len(options(session)) == 2 and not session._observed


def test_cross_domain_review_cannot_reuse_changed_proof(config, session):
    perform(session, query("period"), ticket(), target("purchased"))
    case, = session.strategies()["incidents"]
    assert case["review_context"] == {
        "prior_steps_to_reverify": ["task_1:search_document"],
        "remaining_reads_if_approved": ["task_2:route_ticket", "task_3:train_classifier"],
        "calls_available_at_failure": 10, "requires_new_plan_review": True}
    assert case["downstream_skips"] == ["task_3:train_classifier"]
    _, _, repair = perform(session, query("period"), ticket())
    opt, = options(session)
    (config.workspace / "documents/notes.md").write_text("different", encoding="utf-8")
    assert repair.propose(opt["proposed_value"])["reason"] == "artifact_changed"


@pytest.mark.parametrize("failures", [1, 2])
def test_transient_handled_only_by_existing_retry_mechanism(session, monkeypatch, failures):
    original = local_inputs._read
    attempts = iter(range(failures))
    def busy(*args):
        if next(attempts, None) is not None:
            raise OSError(errno.EBUSY, "controlled")
        return original(*args)
    monkeypatch.setattr(local_inputs, "_read", busy)
    _, result, _ = perform(session, query("period"), retries=1)
    assert not options(session)
    assert result["budget"]["retries_used"] == 1 and result["verified"] is (failures == 1)
    if failures == 2:
        assert session.strategies()["incidents"][-1]["reason"] == "review_budget_no_retry"


@pytest.mark.parametrize("s,expected", [
    ("a = f([1, 2", "])"), ("data = {", "}"), ("a = [3, ')'", "]"),
    ("a = (", ")"), ("n = 4", ""), ("a = ([)]", ""), ("a = (x +", ""),
    ("a = [5 # ]", ""), ("a = 'bad", ""), ("v = " + "(" * 9, ""), ("a = 1 # (", ""),
])
def test_delimiters_are_lexical_and_must_parse(s, expected):
    assert _suffix(s) == expected


def test_code_is_never_run(session, tmp_path):
    source = f"open({str(tmp_path / 'test.bin')!r}, 'w'"
    assert _suffix(source) == ")"
    assert not (tmp_path / "test.bin").exists()


@pytest.mark.parametrize("current,options,expected", [
    ("Total", ["TOTAL", "total"], ()), ("lost", ["loss", "lose"], ()),
    ("end day", ["End  Day", "other"], ("End  Day",)),
    ("count", ["Count", "N" * 200], ()), ("a", ["a"], ()),
])
def test_only_observed_unique_header(current, options, expected):
    assert _heading(current, options, None) == expected


@pytest.mark.parametrize("requested,keys,expected", [
    ("d-e", ["d_e"], ("d_e",)), ("a-b-c", ["a_b-c", "a-b_c"], ()),
    ("sales", ["sale"], ()), ("x_y", ["x-y", "xyz"], ("x-y",)),
])
def test_policy_candidates(requested, keys, expected):
    assert _category(requested, keys, None) == expected


@pytest.mark.parametrize("term,text,expected", [
    ("box car", "box  car, product", ()), ("my car", "my  carpet", ()),
    ("fee rule", "fee\nrule", ()), ("fee rule", "fee\trule", ()),
    ("élan", "e\u0301lan", ("e\u0301lan",)), ("new book", "New  book\nNEW  BOOK", ("New  book",)),
    ("abc def", "abc  def\nabc   def\nabc    def\nabc     def", ()),
    ("a b", "a" + " " * 160 + "b", ()), ("a b", "a  b " + "z" * 1100, ()),
    ("a b", "a  b\n" + "z" * 262144, ()), ("word", "second word", ()),
])
def test_bounded_literal_document_variants(term, text, expected):
    assert _phrases(term, (), text) == expected


def test_label_collision_is_not_a_unique_repair(config, session):
    (config.workspace / "datasets/sales.csv").write_text("COST,cost\n2,3\n", encoding="utf-8")
    perform(session, target("Cost"))
    assert not options(session)


def test_case_with_four_literal_candidates_is_withheld(config, session):
    (config.workspace / "documents/notes.md").write_text(
        "\n".join("delay" + " " * i + "period" for i in range(2, 6)), encoding="utf-8")
    perform(session, query())
    assert session.diagnose()["summary"]["confirmed"] == 1 and not options(session)


def test_no_cross_session_local_file_match(config, session):
    other = StrategySession(config)
    plan, failed, _ = perform(session, query(), record=False)
    other.record("execution", failed, plan)
    assert not options(other)
    session.record("execution", failed, plan)
    assert len(options(session)) == 2


def test_unobserved_text_is_never_loaded_later(config, session):
    plan, failed, _ = perform(session, query(), record=False)
    (config.workspace / "documents/notes.md").write_text("delay     period", encoding="utf-8")
    session.record("execution", failed, plan)
    assert [v["proposed_value"] for v in options(session)] == ["delay   period", "delay  period"]


def test_unavailable_rule_means_no_edit(session, monkeypatch):
    monkeypatch.delitem(RULES, ("software_engineering", "check_python_syntax", 1, "PYTHON_SYNTAX_ERROR"))
    perform(session, snippet())
    assert session.diagnose()["summary"]["confirmed"] == 1 and not options(session)


def test_different_contract_is_not_a_fallback(session, monkeypatch):
    key = ("business_automation", "route_ticket", 1, "UNKNOWN_TICKET_CATEGORY")
    rule = RULES[key]
    monkeypatch.delitem(RULES, key)
    monkeypatch.setitem(RULES, (key[0], key[1], 2, key[3]), rule)
    perform(session, ticket())
    assert not options(session)


def test_failed_workflow_with_write_in_suffix_never_offers_repair(session):
    write = action("clean_dataset", "Clean dataset sales.csv and save as tidy.csv",
                   file_name="sales.csv", output_name="tidy.csv")
    tasks = [ticket(), {**write, "source": "and then " + write["source"]}]
    text = " ".join(t["source"] for t in tasks)
    preview = domains.preview_tasks(session.service, text, tasks)
    assert preview["status"] == "review_required"
    plan = preview["plan"]
    approval = ExecutionApproval(preview["plan_sha256"], (plan["steps"][1]["id"],), True)
    result = domains.repair_session(session.service).start(plan, objective=text, approval=approval)
    assert result["repair"]["reason"] == "remaining_steps_not_repeatable_reads"
    session.record("execution", result, plan)
    assert session.diagnose()["summary"]["confirmed"] == 1 and not options(session)


def cli_args(tmp_path, capsys):
    tasks, plan = tmp_path / "tasks.json", tmp_path / "plan.json"
    request = query()
    tasks.write_text(json.dumps([request]), encoding="utf-8")
    assert domains.main([request["source"], "--tasks-file", str(tasks), "--save-plan", str(plan)]) == 0
    preview = json.loads(capsys.readouterr().out)
    return [request["source"], "--plan-file", str(plan), "--expected-sha256", preview["plan_sha256"], "--execute"]


def test_cli_files_and_local_visibility_are_separate(config, tmp_path, capsys):
    args = cli_args(tmp_path, capsys)
    files = [tmp_path / x for x in ("events.json", "diagnosis.json", "options.json")]
    assert domains.main(args + ["--evidence-file", str(files[0]), "--diagnosis-file", str(files[1]),
                                "--strategies-file", str(files[2]), "--show-strategies"]) == 2
    output = capsys.readouterr()
    initial = json.loads(output.out)
    assert initial["reason"] == "tool_failed" and initial["steps"][0]["attempts"] == 1
    details = json.loads(output.err)
    assert details["incidents"][0]["options"][0]["proposed_value"] == "delay   period"
    reports = [p.read_text(encoding="utf-8") for p in files]
    assert [json.loads(raw)["kind"] for raw in reports] == [
        "failure_evidence", "root_cause_diagnosis", "recovery_strategies"]
    assert all("delay" not in raw and "Private" not in raw for raw in reports)
    assert json.loads(reports[2])["incidents"][0]["evidence_refs"] == ["#/records/1/events/0"]
    assert "proposed_value" not in output.out and "proposed_value" not in reports[2]


def test_cli_default_and_file_only_are_quiet(config, tmp_path, capsys):
    args = cli_args(tmp_path, capsys)
    assert domains.main(args) == 2
    base = capsys.readouterr()
    assert not base.err
    assert domains.main(args + ["--strategies-file", str(tmp_path / "strategies.json")]) == 2
    advice = capsys.readouterr()
    assert not advice.err and json.loads(advice.out).keys() == json.loads(base.out).keys()


def test_cli_can_decline_review(config, tmp_path, capsys, monkeypatch):
    args = cli_args(tmp_path, capsys)
    seen = []
    def decline(prompt):
        seen.append(prompt)
        return ""
    monkeypatch.setattr("builtins.input", decline)
    assert domains.main(args + ["--show-strategies", "--repair"]) == 2
    output = capsys.readouterr()
    assert len(seen) == 1 and json.loads(output.err)["summary"]["options"] == 2
    assert "repair_sha256" not in output.out


@pytest.mark.parametrize("bad", ["plan.json", "notes.txt", "work/inside.json", "missing/a.json"])
def test_cli_checks_files_before_any_dispatch(config, tmp_path, capsys, monkeypatch, bad):
    args = cli_args(tmp_path, capsys)
    monkeypatch.setattr(domains, "_run", lambda *_: pytest.fail("dispatch before reservation"))
    good = tmp_path / "good.json"
    with pytest.raises(SystemExit, match="2"):
        domains.main(args + ["--evidence-file", str(good), "--strategies-file", str(tmp_path / bad)])
    assert not good.exists()


def test_no_report_alias_or_preview_bypass(config, tmp_path, capsys):
    args = cli_args(tmp_path, capsys)
    same = str(tmp_path / "same.json")
    with pytest.raises(SystemExit, match="2"):
        domains.main(args + ["--diagnosis-file", same, "--strategies-file", same])
    with pytest.raises(SystemExit, match="2"):
        domains.main(["Check Python syntax of x = 3", "--show-strategies"])
    assert not list((config.workspace / "logs").iterdir())


def test_export_failure_no_second_dispatch(config, tmp_path, capsys, monkeypatch):
    args = cli_args(tmp_path, capsys)
    def fault(*_):
        raise OSError("sensitive message")
    monkeypatch.setattr(StrategySession, "strategies", fault)
    assert domains.main(args + ["--strategies-file", str(tmp_path / "options.json")]) == 2
    out = capsys.readouterr()
    assert "export failed" in out.err and "sensitive" not in out.err
    assert len(list((config.workspace / "logs").iterdir())) == 1
