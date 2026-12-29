"""8C safety contract. Tests exercise real tools and a local, isolated failure graph."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import re

import pytest

from PhoenixAI_6F_6I_Demo import CASES, CODE, DATA, DOC, MODULE, SCOPE, TICKET, TIE, FIX, fixtures, plan_for
from PhoenixAI_7C_Demo import begin, review
from PhoenixAI_8C_Demo import enroll, exercise, prepare
from phoenix import autonomy_cli, autonomy_policy as policy, controlled_autonomy as control
from phoenix.autonomy_view import render
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination import RunBudget
from phoenix.execution import ExecutionApproval
from phoenix.reviewed_repair import _digest
from phoenix.strategy_selection import StrategyFlow


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    cfg = fixtures(tmp_path / "local space")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(cfg.workspace))
    return cfg


def package(cfg, task=TICKET, **kwargs):
    flow = AutonomyFlow(cfg, **kwargs)
    return flow, prepare(flow, [task])


def count_calls(flow, monkeypatch):
    seen = []
    registry = flow.service.executor.validator.registry
    original = registry.invoke

    def call(name, args, **kwargs):
        seen.append((name, deepcopy(args)))
        return original(name, args, **kwargs)

    monkeypatch.setattr(registry, "invoke", call)
    return seen


def approved(flow, args):
    grant = flow.preview_grant(**args)
    assert grant["status"] == "preapproval_required" and not grant["execution_authorized"]
    assert grant["grant_sha256"] == _digest(grant["scope"])
    return grant["grant_sha256"]


@pytest.mark.parametrize("example", CASES[:4], ids=lambda c: c.name)
def test_cold_start_exact_offer_then_supervised_correction(cfg, example, monkeypatch):
    (cfg.workspace / "documents/guide.md").write_text("Review return  window now", encoding="utf-8")
    flow, args = package(cfg, example.actions[0])
    calls = count_calls(flow, monkeypatch)
    proposal = flow.preview_grant(**args)
    token, scope = proposal["grant_sha256"], proposal["scope"]
    assert scope["execution_authorized"] is False
    assert not calls and not flow.graph.path.exists()
    assert _digest(scope["revised_plan"]) == scope["revised_plan_sha256"]
    assert len({token, scope["original_plan_sha256"], scope["revised_plan_sha256"]}) == 3
    field, expected = example.changes[0]
    assert scope["change"]["field"] == field and scope["change"]["new"] == expected
    if field == "category":
        assert scope["local_preview"] == {"queue": "Care", "response_hours": 6}
    if field == "query":
        assert scope["local_preview"] == {"matching_lines": 1}
    scope["revised_plan"].clear()
    scope["change"]["new"] = "forged"
    result = flow.start(**args, grant_sha256=token)
    assert result["status"] == "review_required" and len(calls) == 1
    assert result["autonomy"]["evidence_reason"] == "no_matching_history"
    assert result["autonomy"]["mode"] == "manual" and result["autonomy"]["preapproved"]
    assert result["autonomy"]["automatic_calls"] == 0 and not result["execution_authorized"]
    result["review"]["change"]["new"] = "tampered"
    result["autonomy"].clear()
    assert flow.resume(reviewed_sha256=token)["status"] == "blocked"
    assert flow.resume(reviewed_sha256=scope["revised_plan_sha256"])["status"] == "blocked"
    final = flow.resume(reviewed_sha256=result["review_sha256"])
    assert final["verified"] and final["autonomy"]["mode"] == "manual"
    assert len(calls) == 2 and calls[-1][1][field] == expected
    assert final["autonomy"]["automatic_calls"] == 0


@pytest.mark.parametrize("example", CASES[:4], ids=lambda c: c.name)
def test_exact_correction_two_contexts_and_private_audit(cfg, example, monkeypatch):
    (cfg.workspace / "documents/guide.md").write_text("return  window", encoding="utf-8")
    enroll(cfg, example)
    flow, args = package(cfg, example.actions[0], budget=RunBudget(2, 60))
    engine = flow.service.executor
    calls = count_calls(flow, monkeypatch)
    token = approved(flow, args)
    assert calls == []
    result = flow.start(**args, grant_sha256=token)
    a = result["autonomy"]
    assert a["mode"] == "automatic" and a["automatic_calls"] == 1 and a["preapproved"]
    assert a["workflow_verified"] and a["proof"] == result["audit"]["checks"][0]["proof"]
    assert (a["prior_verified"], a["contexts"], a["matches"]) == (4, 2, 3)
    assert len(calls) == a["calls"] == 2 and a["revisions"] == 1 and a["retries"] == 0
    assert result["causal_evidence"]["counts"]["local_effect"] == 1
    assert result["strategy_selection"]["reviews"][0]["recommendation"]["separate_approval_required"]
    field, value = example.changes[0]
    assert calls[1] == (calls[0][0], dict(calls[0][1], **{field: value}))
    assert not result["execution_authorized"] and not a["execution_authorized"]
    if field == "category":
        assert result["runs"][1]["steps"][0]["outcome"]["result"]["dispatched"] is False
    assert flow.service.executor is engine and flow.graph.summary()["workflows"] == 5
    raw = json.dumps(a) + render(a)
    for private in (token, value, args["objective"], args["approval"].plan_sha256, str(cfg.workspace)):
        assert private not in raw
    assert not re.search(r"[0-9a-f]{64}", raw)
    assert flow.start(**args, grant_sha256=token)["status"] == "blocked"
    assert flow.resume(reviewed_sha256=token)["status"] == "blocked"
    assert flow.preview_grant(**args)["status"] == "blocked"
    assert len(calls) == 2


@pytest.mark.parametrize("bad", [None, False, 0, 1.5, -1, "100", 301, float("nan")])
def test_ttl_type_and_range(cfg, bad):
    f, args = package(cfg)
    assert f.preview_grant(**args, ttl_seconds=bad)["reason"] == "invalid_ttl"


@pytest.mark.parametrize("time", [9, 11, 99, float("nan")])
def test_expired_or_backward_time(cfg, time, monkeypatch):
    flow, args = package(cfg)
    monkeypatch.setattr(control, "monotonic", lambda: 10)
    token = flow.preview_grant(**args, ttl_seconds=1)["grant_sha256"]
    monkeypatch.setattr(control, "monotonic", lambda: time)
    result = flow.start(**args, grant_sha256=token)
    assert result["reason"] == "grant_expired" and result["autonomy"]["calls"] == 0


@pytest.mark.parametrize("kind", ["missing", "wrong", "hash", "recovery", "extra_approval",
                                  "bad_type", "objective", "modified", "permission", "contract"])
def test_no_preflight_reads_without_authority(cfg, kind, monkeypatch):
    flow, args = package(cfg)
    p = args["plan"]
    old = args["approval"]
    if kind == "missing":
        args.pop("approval")
    elif kind == "wrong":
        args["approval"] = dict(plan_sha256=old.plan_sha256)
    elif kind == "hash":
        args["approval"] = ExecutionApproval("0" * 64)
    elif kind == "recovery":
        args["approval"] = replace(old, recovery=RecoveryPolicy((p["steps"][0]["id"],)))
    elif kind == "extra_approval":
        args["approval"] = replace(old, approved_steps=("task_1:route_ticket",))
    elif kind == "bad_type":
        args["approval"] = replace(old, dependencies_reviewed=1)
    elif kind == "objective":
        args["objective"] += " changed"
    elif kind == "modified":
        p["steps"][0]["arguments"]["category"] = "another"
    else:
        p["steps"][0]["permission" if kind == "permission" else "contract_hash"] = "bogus"
        args["approval"] = ExecutionApproval(_digest(p))
    monkeypatch.setattr(control, "offer", lambda *args: pytest.fail("unexpected input read"))
    assert flow.preview_grant(**args)["status"] == "blocked"
    assert not flow.graph.path.exists()


@pytest.mark.parametrize("kind", ["revoked", "renewed", "other_process", "original", "revised",
                                  "none_string", "fake_dict", "blank", "altered", "bool", "mutated_internal"])
def test_session_binds_and_burns_grant(cfg, kind, monkeypatch):
    flow, args = package(cfg)
    proposal = flow.preview_grant(**args)
    token = proposal["grant_sha256"]
    if kind == "revoked":
        assert flow.revoke() and not flow.revoke()
    elif kind == "renewed":
        assert approved(flow, args) != token
    elif kind == "other_process":
        flow, args = package(cfg)
        assert approved(flow, args) != token
    elif kind == "mutated_internal":
        flow._offer.scope["max_retries"] = 1
    else:
        token = dict(original=args["approval"].plan_sha256, revised=proposal["scope"]["revised_plan_sha256"],
                     none_string="None", fake_dict=proposal, blank="", altered=token + " ", bool=True)[kind]
    calls = count_calls(flow, monkeypatch)
    assert flow.start(**args, grant_sha256=token)["status"] == "blocked"
    assert flow.start(**args, grant_sha256=proposal["grant_sha256"])["status"] == "blocked"
    assert not calls


@pytest.mark.parametrize("changed", ["arguments", "approval", "objective", "retry", "dependencies", "plan"])
def test_scope_does_not_follow_revalidated_replacement(cfg, changed, monkeypatch):
    flow, args = package(cfg)
    token = approved(flow, args)
    if changed == "arguments":
        args["plan"]["steps"][0]["arguments"]["ticket"] = "Q-9"
    elif changed == "approval":
        args["approval"] = None
    elif changed == "objective":
        args["objective"] += " and send it"
    elif changed == "retry":
        args["approval"] = replace(args["approval"], recovery=RecoveryPolicy(("task_1:route_ticket",)))
    elif changed == "dependencies":
        args["approval"] = replace(args["approval"], dependencies_reviewed=True)
    else:
        args = prepare(flow, [CODE])
    calls = count_calls(flow, monkeypatch)
    assert flow.start(**args, grant_sha256=token)["status"] == "blocked" and not calls


@pytest.mark.parametrize("task", [DOC, TIE, SCOPE, MODULE])
def test_manual_or_ambiguous_inputs_do_not_produce_grants(cfg, task):
    flow, args = package(cfg, task)
    result = flow.preview_grant(**args)
    assert result["status"] == "blocked" and "grant_sha256" not in result
    assert not flow.graph.path.exists()


@pytest.mark.parametrize("options", [dict(use_memory=True), dict(max_replans=2), dict(max_replans=0),
                                     dict(budget=RunBudget(1)), dict(budget=RunBudget(2, 0))])
def test_restrict_automatic_session_only(cfg, options):
    flow, args = package(cfg, **options)
    assert flow.preview_grant(**args)["reason"] == "incompatible_limits"
    result = flow.start(**args)
    assert result["autonomy"]["automatic_calls"] == 0 and result["autonomy"]["calls"] <= 1


@pytest.mark.parametrize("task,file", [(DATA, "datasets/customers.csv"), (TICKET, "business/routing.json"),
                                       (DOC, "documents/guide.md")])
@pytest.mark.parametrize("change", ["append", "remove"])
def test_input_pin_before_first_read(cfg, task, file, change, monkeypatch):
    (cfg.workspace / "documents/guide.md").write_text("return  window", encoding="utf-8")
    flow, args = package(cfg, task)
    token = approved(flow, args)
    p = cfg.workspace / file
    if change == "append":
        p.write_bytes(p.read_bytes() + b"\n")
    else:
        p.unlink()
    calls = count_calls(flow, monkeypatch)
    assert flow.start(**args, grant_sha256=token)["status"] == "blocked" and not calls


@pytest.mark.parametrize("field,old,new,allowed", [
    ("source", "x = f([1", "x = f([1])", True), ("source", "x = f(", "x = f(1)", False),
    ("source", "f(", "f()" + ")" * 8, False), ("source", "x(", "x()\n", False),
    ("source", "x", "x;run()", False), ("target", "Sales", "sales", True),
    ("target", "a b", "a  b", False), ("target", "ß", "ss", False),
    ("query", "Term a", "term   a", True), ("query", "x", "y", False),
    ("category", "a-b", "a_b", True), ("category", "a--b", "a__b", False),
    ("category", "a-b", "b_a", False), ("category", "a", "a", False),
    ("module", "x.py", "y.py", False), ("source", "(", None, False),
])
def test_closed_edit_boundaries(field, old, new, allowed):
    assert policy.narrow(field, old, new) is allowed


def test_cross_domain_chain_remains_supervised(cfg):
    f = AutonomyFlow(cfg, max_replans=3)
    p = plan_for(f.service, CASES[4].actions)
    args = dict(plan=p["plan"], objective=p["plan"]["objective"],
                approval=ExecutionApproval(p["plan_sha256"], dependencies_reviewed=True))
    assert f.preview_grant(**args)["status"] == "blocked"
    current = f.start(**args)
    for expected in FIX:
        assert current["autonomy"]["mode"] == "manual"
        current = review(f, current, expected)
    assert current["verified"] and current["calls"] == 7 and current["audit"]["reused"] == 3
    assert current["autonomy"]["automatic_calls"] == 0


def test_write_is_out_of_scope_even_with_original_approval(cfg):
    task = ("Clean dataset customers.csv and save as work.csv", "clean_dataset",
            {"file_name": "customers.csv", "output_name": "work.csv"})
    f = AutonomyFlow(cfg)
    p = plan_for(f.service, [task])
    assert p["status"] == "review_required"
    decision = ExecutionApproval(p["plan_sha256"], (p["plan"]["steps"][0]["id"],))
    assert f.preview_grant(p["plan"], objective=task[0], approval=decision)["status"] == "blocked"
    assert not (cfg.workspace / "datasets/work.csv").exists()


def test_no_grant_even_when_history_supports_review(cfg):
    enroll(cfg, CASES[3])
    f, args = package(cfg)
    approved(f, args)
    r = f.start(**args)
    assert r["strategy_selection"]["advice"]["route"] == "review_correction"
    assert r["autonomy"]["mode"] == "manual" and r["calls"] == 1
    assert f.decline()["status"] == "declined"
    assert f.resume(reviewed_sha256=r["review_sha256"])["status"] == "blocked"
    base, current = begin(cfg, [TICKET], flow_type=StrategyFlow)
    assert "autonomy" not in current and current["status"] == "review_required"
    assert base.decline()["calls"] == 1


def test_one_context_repeated_does_not_qualify(cfg):
    for _ in range(5):
        flow, pending = begin(cfg, [TICKET])
        assert review(flow, pending, FIX[1])["verified"]
    f, args = package(cfg)
    r = f.start(**args, grant_sha256=approved(f, args))
    assert r["autonomy"]["contexts"] == 1 and r["calls"] == 1
    assert r["autonomy"]["evidence_reason"] == "limited_context_diversity"


def test_concurrent_start_single_consumption(cfg, monkeypatch):
    enroll(cfg, CASES[3])
    f, args = package(cfg)
    token = approved(f, args)
    calls = count_calls(f, monkeypatch)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda n: f.start(**args, grant_sha256=token), range(4)))
    assert sorted(r["status"] for r in results) == ["blocked"] * 3 + ["verified"]
    assert len(calls) == 2


def test_external_workflow_invalidates_offer(cfg):
    f, args = package(cfg)
    token = approved(f, args)
    other, _ = begin(cfg, [CODE])
    other.decline()
    result = f.start(**args, grant_sha256=token)
    assert result["reason"] == "history_changed" and result["autonomy"]["calls"] == 0


def test_preflight_faults_are_redacted(cfg, monkeypatch):
    f, args = package(cfg)
    def fail(*args):
        raise OSError("customer-secret")
    monkeypatch.setattr(policy, "snapshot", fail)
    r = f.preview_grant(**args)
    assert "customer-secret" not in json.dumps(r) and r["reason"] == "preflight_unavailable"
    assert f.start(**args)["status"] == "review_required"


@pytest.mark.parametrize("change", ["expiry", "policy", "history", "unavailable"])
def test_dispatch_boundary_checks_after_engine_prepare(cfg, change, monkeypatch):
    enroll(cfg, CASES[3])
    f, args = package(cfg)
    engine = f.service.executor
    original = engine.prepare
    calls = count_calls(f, monkeypatch)
    token = approved(f, args)

    def late_change():
        if original:
            original()
        if len(calls) == 1:
            if change == "expiry":
                monkeypatch.setattr(control, "monotonic", lambda: float("inf"))
            elif change == "policy":
                p = cfg.workspace / "business/routing.json"
                p.write_bytes(p.read_bytes() + b"\n")
            elif change == "history":
                other, _ = begin(cfg, [CODE])
                other.decline()
            else:
                monkeypatch.setattr(control, "snapshot", lambda graph: None)

    monkeypatch.setattr(engine, "prepare", late_change)
    r = f.start(**args, grant_sha256=token)
    assert r["autonomy"]["mode"] == "escalated"
    assert r["calls"] == 1 and not r["verified"] and len(calls) == 1
    assert f.service.executor is engine and f.resume()["status"] == "blocked"


@pytest.mark.parametrize("which", ["proof", "option", "step", "bytes", "attempts", "retry", "extra_key",
                                    "decision", "reason", "graph"])
def test_assessment_or_review_disagreement_does_not_dispatch(cfg, which, monkeypatch):
    enroll(cfg, CASES[3])
    f, args = package(cfg)
    original = f._session.start
    calls = count_calls(f, monkeypatch)

    def damaged(*a, **kwargs):
        r = original(*a, **kwargs)
        d = r["strategy_selection"]["advice"]
        if which == "decision":
            d["history"]["verified_contexts"] = 100
        elif which == "reason":
            d["reason"] = "fake"
        elif which == "graph":
            other, _ = begin(cfg, [CODE])
            other.decline()
        elif which == "attempts":
            r["calls"] = 2
        else:
            field = dict(proof="expected_proof", option="option", step="step_mapping",
                         bytes="input_sha256", retry="max_retries", extra_key="extra")[which]
            r["review"][field] = "bad"
        return r

    monkeypatch.setattr(f._session, "start", damaged)
    r = f.start(**args, grant_sha256=approved(f, args))
    assert r["autonomy"]["mode"] == "manual" and len(calls) == 1
    assert f.decline()["calls"] == 1


def test_incomplete_graph_after_success_is_not_retried(cfg, monkeypatch):
    enroll(cfg, CASES[3])
    f, args = package(cfg)
    calls = count_calls(f, monkeypatch)
    monkeypatch.setattr(f.graph, "_record", lambda *args: (_ for _ in ()).throw(OSError("private")))
    r = f.start(**args, grant_sha256=approved(f, args))
    assert r["verified"] and r["audit"]["status"] == "passed"
    assert r["autonomy"]["mode"] == "escalated" and r["autonomy"]["reason"] == "evidence_incomplete"
    assert len(calls) == 2 and "private" not in json.dumps(r["autonomy"])


def cli_args(cfg, tmp_path):
    _, args = package(cfg)
    path = tmp_path / "reviewed plan.json"
    path.write_text(json.dumps(args["plan"]), encoding="utf-8")
    return [args["objective"], "--plan-file", str(path), "--expected-sha256",
            args["approval"].plan_sha256, "--execute"]


@pytest.mark.parametrize("choice", ["grant", "cancel", "wrong", "eof", "interrupt", "manual", "decline"])
def test_cli_scope_and_private_exports(cfg, choice, tmp_path, capsys, monkeypatch):
    enroll(cfg, CASES[3])
    args = cli_args(cfg, tmp_path)
    out, page = tmp_path / "report.json", tmp_path / "offline.html"
    prompts = []

    def reply(prompt):
        current = json.loads(capsys.readouterr().out)
        prompts.append(prompt)
        if choice == "eof":
            raise EOFError
        if choice == "interrupt":
            raise KeyboardInterrupt
        if choice == "grant":
            assert current["scope"]["change"]["new"] == "item_return"
            return current["grant_sha256"]
        if choice == "manual":
            return current["review_sha256"]
        return "no" if choice == "wrong" else ""

    monkeypatch.setattr("builtins.input", reply)
    if choice not in ("manual", "decline"):
        args.append("--preapprove")
    code = autonomy_cli.main([*args, "--report", str(out), "--html", str(page)])
    assert len(prompts) == 1 and code == (0 if choice in ("grant", "manual") else 2)
    if choice not in ("grant", "manual", "decline"):
        assert not page.exists() and not out.exists()
        assert AutonomyFlow(cfg).graph.summary()["workflows"] == 4
        return
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["automatic_calls"] == int(choice == "grant")
    assert report["workflow_verified"] is (choice != "decline")
    assert report["calls"] == (1 if choice == "decline" else 2)
    for stream in (out, page):
        raw = stream.read_text(encoding="utf-8")
        assert "item_return" not in raw and "Q-8" not in raw and not re.search("[0-9a-f]{64}", raw)


@pytest.mark.parametrize("option", ["--report", "--html"])
@pytest.mark.parametrize("problem", ["exists", "inside", "extension"])
def test_no_unsafe_exports(cfg, tmp_path, problem, option):
    args = cli_args(cfg, tmp_path)
    root = cfg.workspace if problem == "inside" else tmp_path
    ext = "txt" if problem == "extension" else ("json" if option == "--report" else "html")
    target = root / ("evidence." + ext)
    if problem == "exists":
        target.write_bytes(b"unchanged")
    with pytest.raises(SystemExit) as exc:
        autonomy_cli.main([*args, option, str(target)])
    assert exc.value.code == 2
    assert target.read_bytes() == b"unchanged" if problem == "exists" else not target.exists()
    assert not AutonomyFlow(cfg).graph.path.exists()


@pytest.mark.parametrize("remove", ["--execute", "--plan-file", "--expected-sha256"])
def test_cli_refuses_incomplete_start(cfg, tmp_path, remove):
    args = cli_args(cfg, tmp_path)
    pos = args.index(remove)
    del args[pos:pos + (1 if remove == "--execute" else 2)]
    with pytest.raises(SystemExit) as exc:
        autonomy_cli.main(args + ["--preapprove"])
    assert exc.value.code == 2 and not AutonomyFlow(cfg).graph.path.exists()


def test_rehearsal_html_escaping_and_negative_feedback(tmp_path):
    data = exercise(tmp_path)
    assert data["fixture_approvals"] and not data["ollama"]
    entries = data["examples"]
    assert len(entries) == 15 and data["recorded_workflows"] == 29
    assert len([e for e in entries if e["report"]["mode"] == "automatic"]) == 4
    assert entries[-2]["report"]["mode"] == "escalated"
    assert entries[-1]["report"]["recommendation"] == "investigate_history"
    entries[0]["title"] = "<script>alert(1)</script>"
    page = render(data)
    assert "&lt;script&gt;" in page and "<script" not in page.lower()
    assert page.count("<article ") == len(entries) and "default-src 'none'" in page
    assert "item_return" not in page and "private" not in page
