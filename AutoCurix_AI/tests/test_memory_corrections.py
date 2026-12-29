"""Real input corrections through the CLI, training and Python syntax adapters."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from phoenix import coordination_demo
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.execution import ExecutionApproval
from test_coordination import EXAMPLES, SHARED, WRITE_ID, decision, preview


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(tmp_path))
    cfg = Config(tmp_path)
    cfg.initialize()
    data = (EXAMPLES / "customers.csv").read_bytes()
    for name in ("local_private.csv", "other.csv"):
        (tmp_path / "datasets" / name).write_bytes(data)
    return cfg


def train(target="purchased", name="local_private.csv", seed="29"):
    return ("train_classifier", f"Train a classifier on {name} with target {target} and seed {seed}",
            {"target": target, "file_name": name, "seed": seed})


def syntax(source):
    return ("check_python_syntax", f"Check Python syntax of {source}", {"source": source})


def execute(config, part, *, resolves=None, extra=()):
    service = coordination_demo.build_coordinator(config, use_memory=True)
    plan = preview(service, part, *extra)
    original = deepcopy(plan)
    result = service.execute(plan, objective=plan["objective"], resolves=resolves,
                             approval=decision(service, plan, reviewed=bool(extra)))
    assert plan == original
    return result


@pytest.mark.parametrize("bad,corrected,route,field", [
    (train("absent"), train(), "request_target_correction", "target"),
    (train(name="absent.csv"), train(), "request_dataset", "file_name"),
    (syntax("m = ("), syntax("m = (9)"), "request_source_correction", "source"),
])
def test_only_linked_verified_corrections_are_learned(config, bad, corrected, route, field):
    first = execute(config, bad)
    assert not first["verified"] and first["route"] == route
    assert first["memory"]["input"]["prior_failures"] == 0
    assert execute(config, corrected)["memory"] == {"status": "no_observation"}
    repeat = execute(config, bad)
    assert repeat["memory"]["input"]["prior_failures"] == 1
    assert "suggestion" not in repeat["memory"]["input"]
    success = execute(config, corrected, resolves=first["run_id"])
    assert success["verified"] and success["memory"]["resolution"] == "linked"
    duplicate = execute(config, corrected, resolves=first["run_id"])
    assert duplicate["verified"] and duplicate["memory"]["resolution"] == "unmatched"
    again = execute(config, bad)
    assert again["route"] == route and again["budget"]["retries_used"] == 0
    assert again["memory"]["input"]["verified_corrections"] == 1
    assert again["memory"]["input"]["suggestion"] == {"action": "review_field", "field": field}
    assert not again["verified"] and again["diagnosis"]["retry_authorized"] is False


@pytest.mark.parametrize("unrelated", [train(name="other.csv"), train(seed="19"), syntax("b = 3")])
def test_same_context_required(config, unrelated):
    failure = execute(config, train("invalid"))
    result = execute(config, unrelated, resolves=failure["run_id"])
    assert result["verified"] and result["memory"]["resolution"] == "unmatched"
    assert execute(config, train("invalid"))["memory"]["input"]["verified_corrections"] == 0


def test_failure_cannot_be_resolved_in_another_workspace(config, tmp_path):
    first = execute(config, syntax("b = ["))
    alternate = Config(tmp_path / "other")
    result = execute(alternate, syntax("b = []"), resolves=first["run_id"])
    assert result["memory"]["resolution"] == "unmatched"
    assert not list((alternate.workspace / "memory").iterdir())


def test_failed_correction_does_not_count(config):
    first = execute(config, train("invalid"))
    failed = execute(config, train("absent"), resolves=first["run_id"])
    assert not failed["verified"] and failed["memory"]["resolution"] == "unverified"
    assert execute(config, train("invalid"))["memory"]["input"]["verified_corrections"] == 0


def test_same_arguments_after_external_data_change_are_not_a_field_fix(config):
    failed = execute(config, train("absent"))
    path = config.workspace / "datasets" / "local_private.csv"
    path.write_bytes(path.read_bytes().replace(b"purchased", b"absent", 1))
    result = execute(config, train("absent"), resolves=failed["run_id"])
    assert result["verified"] and result["memory"]["resolution"] == "unmatched"


def test_failure_evidence_and_source_are_not_stored_as_plain_text(config):
    failed = execute(config, train("missing_private_column"))
    execute(config, syntax("secret_proprietary_source = ("))
    body = b"".join(f.read_bytes() for f in (config.workspace / "memory").iterdir())
    assert failed["run_id"].encode() in body
    for private in (b"local_private.csv", b"purchased", b"available_columns", b"missing_private_column",
                    b"secret_proprietary_source", b"Train a classifier", b"read_bytes", b"Traceback"):
        assert private not in body


def test_shared_plan_still_requires_approvals_and_no_writes_retried(config):
    service = coordination_demo.build_coordinator(config, use_memory=True)
    plan = json.loads(SHARED.read_bytes())
    approved = decision(service, plan, (WRITE_ID,), True)
    bad = ExecutionApproval(approved.plan_sha256, (WRITE_ID,), True, RecoveryPolicy((WRITE_ID,)))
    for approval, reason in ((bad, "invalid_recovery_scope"),
                             (decision(service, plan, (), True), "approval_required"),
                             (decision(service, plan, (WRITE_ID,)), "dependency_review_required")):
        report = service.execute(plan, objective=plan["objective"], approval=approval)
        assert report["reason"] == reason and report["status"] == "blocked"
        assert "memory" not in report
    assert not list((config.workspace / "memory").iterdir())
    assert not (config.workspace / "datasets" / "tidy.csv").exists()


def test_no_write_failure_is_used_as_an_input_repair(config):
    service = coordination_demo.build_coordinator(config, use_memory=True)
    plan = json.loads(SHARED.read_bytes())
    result = service.execute(plan, objective=plan["objective"], approval=decision(service, plan, (WRITE_ID,), True))
    assert result["steps"][0]["permission"] == "write" and not result["verified"]
    assert result["memory"] == {"status": "no_observation"}
    assert not list((config.workspace / "memory").iterdir())


def test_saved_plan_cli_requires_explicit_link_and_fresh_digest(config, capsys):
    service = coordination_demo.build_coordinator(config)

    def cli(source, *flags):
        plan = preview(service, syntax(source))
        file = config.workspace / "saved.json"
        file.write_text(json.dumps(plan), encoding="utf-8")
        approval = decision(service, plan)
        code = coordination_demo.main([plan["objective"], "--plan-file", str(file), "--execute",
                                       "--expected-sha256", approval.plan_sha256, *flags])
        return code, json.loads(capsys.readouterr().out)

    code, first = cli("a = [", "--memory")
    assert code == 2 and first["memory"]["observation"] == "pending"
    code, linked = cli("a = [3]", "--memory", "--resolves", first["run_id"])
    assert code == 0 and linked["memory"]["resolution"] == "linked"
    assert linked["plan_sha256"] != first["plan_sha256"]
    code, repeat = cli("c = [", "--memory")
    assert code == 2 and repeat["memory"]["input"]["verified_corrections"] == 1
    code, old = cli("e = [")
    assert code == 2 and "memory" not in old


@pytest.mark.parametrize("args", [["--memory"], ["--execute", "--resolves", "1"*32],
                                   ["--execute", "--memory", "--resolves", "../other"]])
def test_bad_cli_forms_denied(args):
    with pytest.raises(SystemExit) as caught:
        coordination_demo.main(["request", *args])
    assert caught.value.code == 2


def test_offline_demo_includes_verified_recovery_and_safe_stops(tmp_path):
    from PhoenixAI_5C_Demo import demonstrate
    rows = demonstrate(tmp_path)
    assert len(rows) == 10 and rows[0]["retries"] == 2 and rows[4]["retries"] == 1
    assert rows[4]["verification"]["status"] == "passed"
    assert rows[5]["route"] == "review_budget" and rows[-1]["route"] == "request_target_correction"


def test_no_credit_when_another_step_changes(config):
    before = ("check_python_syntax", "and then check Python syntax of count = 32", {"source": "count = 32"})
    after = ("check_python_syntax", "and then check Python syntax of count = 41", {"source": "count = 41"})
    failure = execute(config, train("absent"), extra=(before,))
    assert failure["memory"]["observation"] == "pending"
    wrong = execute(config, train(), resolves=failure["run_id"], extra=(after,))
    assert wrong["verified"] and wrong["memory"]["resolution"] == "unmatched"
    matched = execute(config, train(), resolves=failure["run_id"], extra=(before,))
    assert matched["verified"] and matched["memory"]["resolution"] == "linked"


def test_invalid_link_rejected_before_dispatch(config):
    for enabled, link in [(False, "f"*32), (True, "malformed"), (True, 4)]:
        service = coordination_demo.build_coordinator(config, use_memory=enabled)
        plan = preview(service, train())
        with pytest.raises(ValueError):
            service.execute(plan, objective=plan["objective"], approval=decision(service, plan), resolves=link)
    assert not list((config.workspace / "logs").iterdir())


def test_unverified_later_step_prevents_link(config):
    later = ("check_python_syntax", "and then check Python syntax of count = (", {"source": "count = ("})
    failure = execute(config, train("absent"), extra=(later,))
    failed = execute(config, train(), resolves=failure["run_id"], extra=(later,))
    assert not failed["verified"] and failed["memory"]["resolution"] == "unverified"
    assert failed["steps"][0]["verification"]["status"] == "passed"
    assert execute(config, train("absent"))["memory"]["input"]["verified_corrections"] == 0
