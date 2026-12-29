"""Alternative generation, local comparison, outcome attribution and non-interference."""
from copy import deepcopy
from itertools import permutations
import json
import re

import pytest

from PhoenixAI_6F_6I_Demo import CASES, MODULE, DATA, DOC, TICKET, TIE, SCOPE, CODE, FIX, plan_for
from PhoenixAI_7C_Demo import begin, review, fixtures
from PhoenixAI_8C_Demo import enroll, prepare
from PhoenixAI_8D_Demo import exercise
from phoenix import alternative_checks as trial, alternatives_cli, recovery_alternatives
from phoenix.alternatives_view import render
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.coordination import RunBudget
from phoenix.execution import ExecutionApproval
from phoenix.recovery_alternatives import AlternativeFlow
from phoenix.reviewed_repair import _digest
from phoenix.strategy_selection import StrategyFlow


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    config = fixtures(tmp_path / "local")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(config.workspace))
    return config


def start(cfg, *actions, **kw):
    return begin(cfg, actions, flow_type=AlternativeFlow, **kw)


def panel(r):
    return r["alternatives"]["comparisons"][-1]


def capture(flow, monkeypatch):
    registry = flow.service.executor.validator.registry
    calls = []
    invoke = registry.invoke

    def track(name, args, **kw):
        calls.append((name, deepcopy(args)))
        return invoke(name, args, **kw)

    monkeypatch.setattr(registry, "invoke", track)
    return calls


@pytest.mark.parametrize("case", CASES[:4], ids=lambda c: c.name)
def test_fresh_plan_exact_dispatch_and_no_private_export(cfg, case, monkeypatch):
    flow = AlternativeFlow(cfg)
    args = prepare(flow, case.actions)
    base = deepcopy(args["plan"])
    calls = capture(flow, monkeypatch)
    pending = flow.start(**args)
    p = panel(pending)
    assert p["status"] == "compared" and p["domain"] == case.name
    assert p["unchanged_passes"] is False and not p["execution_authorized"]
    assert not flow.graph.path.exists() and len(calls) == 1
    assert pending["review_sha256"] == _digest(pending["review"])
    assert pending["review"]["option"] == p["original_offer"]
    assert p["outcome"] == "pending" and p["prior"]["current_verified"] == 0
    assert pending["local_options"] and args["plan"] == base
    for o in pending["local_options"]:
        assert not o["execution_authorized"] and o["value"] in o["proposed_objective"]
        assert o["value"] not in json.dumps(pending["alternatives"])
        assert flow.resume(reviewed_sha256=_digest(o))["status"] == "blocked"
    pending["alternatives"]["comparisons"].clear()
    pending["local_options"].clear()
    pending["review"]["change"]["new"] = "not an approval"
    final = flow.resume(reviewed_sha256=pending["review_sha256"])
    assert len(calls) == final["calls"] == 2 and final["verified"]
    field, literal = case.changes[0]
    assert calls[1] == (calls[0][0], dict(calls[0][1], **{field: literal}))
    assert panel(final)["outcome"] == "verified_local_effect"
    assert panel(final)["proof"] == final["audit"]["checks"][0]["proof"]
    assert final["local_options"] == [] and panel(final)["prior"]["current_verified"] == 0
    data = json.dumps(final["alternatives"]) + render(final["alternatives"])
    for value in (literal, args["objective"], str(cfg.workspace), pending["review_sha256"], "Q-8"):
        assert value not in data
    assert not re.search("[0-9a-f]{64}", data)
    assert flow.resume(reviewed_sha256=pending["review_sha256"])["status"] == "blocked"
    assert len(calls) == 2


@pytest.mark.parametrize("left,right,cost,expected", [
    ({1}, {2}, (1, 2), [1, 2]), ({1}, {1, 2}, (1, 1), [2]),
    ({1, 2}, {1}, (1, 1), [1]), ({1}, {1, 2}, (1, 2), [1, 2]),
    ({1}, {1}, (1, 1), [1, 2]), ({1}, {1}, (2, 1), [2]),
    ({1, 3}, {2, 3}, (1, 1), [1, 2]), (set(), set(), (1, 2), [1]),
])
@pytest.mark.parametrize("reverse", [True, False])
def test_line_sets_and_edit_cost_are_order_independent(left, right, cost, expected, reverse):
    options = [dict(status="feasible", option=i, calls=1, edits=e) for i, e in enumerate(cost, 1)]
    if reverse:
        options.reverse()
    kept, pairs = trial.frontier(options, {1: left, 2: right})
    assert kept == expected and pairs[0]["shared"] == len(left & right)
    assert pairs[0]["winner"] == (expected[0] if len(expected) == 1 else None)


@pytest.mark.parametrize("order", list(permutations([1, 2, 3])))
def test_no_dominance_from_missing_overlap(order):
    options = [dict(status="feasible", option=i, calls=4-i, edits=i) for i in order]
    best, pairs = trial.frontier(options, {i: {1} for i in order})
    assert best == [1, 2, 3] and all(p["relation"] == "tradeoff" for p in pairs)


def test_rejected_never_promoted():
    assert trial.frontier([dict(status="rejected", option=1)], {}) == ([], [])
    item = dict(status="feasible", option=1, calls=1, edits=1)
    with pytest.raises(ValueError):
        trial.frontier([item, item], {1: {2}})


@pytest.mark.parametrize("lines,route,best", [
    ("return  window\nreturn   window\nreturn   window", "clarify", [1, 2]),
    ("return   window\nreturn  window\n", "clarify", [1, 2]),
    ("return   window and return  window\nreturn  window", "inspect", [2]),
    ("return  window and return   window", "inspect", [1]),
    ("return  window\nreturn  window", "inspect", [1]),
    ("return  window\nreturn   window\nreturn    window", "clarify", [1, 2, 3]),
])
def test_exact_citation_coverage(cfg, lines, route, best):
    (cfg.workspace / "documents/guide.md").write_text(lines, encoding="utf-8")
    flow, current = start(cfg, DOC)
    p = panel(current)
    assert p["route"] == route and p["frontier"] == best
    assert current["calls"] == 1 and current["review_sha256"] == _digest(current["review"])
    assert panel(flow.decline())["outcome"] == "declined"


def test_tied_ranking_explained_without_new_review(cfg):
    flow, tied = start(cfg, TIE)
    assert tied["status"] == "stopped" and tied["reason"] == "ambiguous_ranking"
    assert len(tied["local_options"]) == 2 and panel(tied)["prior"] is None
    assert panel(tied)["original_offer"] is None and panel(tied)["route"] == "clarify"
    assert panel(tied)["pairs"][0]["relation"] == "different_citations"
    assert "review_sha256" not in tied
    for o in tied["local_options"]:
        assert flow.resume(reviewed_sha256=_digest(o))["status"] == "blocked"


@pytest.mark.parametrize("values,n", [("1,1\n2,1\n3,1\n", 1), ("1,0\n2,1\n3,0\n", 2),
                                      ("1,\n2,\n3,\n", 0)])
def test_classifier_screen_is_separate_from_training(cfg, values, n):
    (cfg.workspace / "datasets/customers.csv").write_text("score,purchased\n" + values, encoding="utf-8")
    flow, pending = start(cfg, DATA)
    p = panel(pending)
    assert p["options"][0]["facts"]["distinct_labels"] == n
    assert (p["route"] == "no_viable_option") == (n < 2)
    assert bool(pending["local_options"]) == (n > 1)
    assert flow.decline()["calls"] == 1


def test_static_check_never_runs_source(cfg, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    source = "open('executed.txt', 'w'"
    f, r = start(cfg, ("Check Python syntax of " + source, "check_python_syntax", {"source": source}))
    assert panel(r)["options"][0]["facts"] == {"closers_added": 1, "statements": 1}
    assert review(f, r, ("source", source + ")"))["verified"]
    assert not (tmp_path / "executed.txt").exists()


def test_policy_does_not_dispatch_ticket(cfg):
    f, r = start(cfg, TICKET)
    assert panel(r)["options"][0]["facts"] == dict(queue_resolved=True, dispatched=False)
    assert review(f, r, FIX[1])["runs"][1]["steps"][0]["outcome"]["result"]["dispatched"] is False


@pytest.mark.parametrize("task,filename", [(DATA, "datasets/customers.csv"), (DOC, "documents/guide.md"),
                                           (TICKET, "business/routing.json")])
def test_drift_after_review_prevents_second_dispatch(cfg, task, filename):
    f, r = start(cfg, task)
    path = cfg.workspace / filename
    path.write_bytes(path.read_bytes() + b"\n")
    final = f.resume(reviewed_sha256=r["review_sha256"])
    assert final["calls"] == 1 and final["reason"] == "artifact_changed"
    assert panel(final)["outcome"] == "not_verified"


@pytest.mark.parametrize("task", [MODULE, SCOPE])
def test_no_candidate_cannot_grant_authority(cfg, task):
    if task == MODULE:
        (cfg.workspace / "sources/intake.py").write_text("a = [1, 2", encoding="utf-8")
    flow, r = start(cfg, task)
    assert r["status"] == "stopped" and r["local_options"] == [] and panel(r)["options"] == []
    assert flow.resume(reviewed_sha256=_digest(r))["status"] == "blocked"


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_cross_domain_prefix_and_partial_proofs(cfg, limit):
    f, r = start(cfg, *CASES[4].actions, limit=limit)
    for i, fix in enumerate(FIX[:limit]):
        p = panel(r)
        assert p["prefix_checks"] == i+1 and p["blocked_steps"] == 2-i
        assert p["options"][0]["calls"] == 3-i
        assert all(x["outcome"] == "awaiting_final_audit" for x in r["alternatives"]["comparisons"][:-1])
        r = review(f, r, fix)
    assert r["verified"] is (limit == 3)
    assert all((p["outcome"] == "verified_local_effect") is (limit == 3)
               for p in r["alternatives"]["comparisons"])
    if limit == 3:
        assert r["calls"] == 7 and r["audit"]["reused"] == 3


@pytest.mark.parametrize("stage", ["evaluate", "load", "rank", "branch", "trial", "frontier", "replay", "catalog"])
def test_optional_observer_fails_closed_without_redispatch(cfg, stage, monkeypatch):
    def fail(*args, **kw):
        raise RuntimeError("private raw data")
    if stage == "evaluate":
        monkeypatch.setattr(recovery_alternatives, "evaluate", fail)
    elif stage == "catalog":
        monkeypatch.setattr(trial, "LIMITS", {})
    elif stage == "trial":
        monkeypatch.setitem(trial.TRIALS, ("business_automation", "route_ticket", 1), fail)
    elif stage == "rank":
        monkeypatch.setattr(trial, "_inputs", fail)
    else:
        monkeypatch.setattr(trial, {"load": "_load", "branch": "_validate_branch"}.get(stage, stage), fail)
    flow, r = start(cfg, TICKET)
    assert panel(r)["route"] == "comparison_unavailable" and not r["local_options"]
    assert r["calls"] == 1 and r["review_sha256"] == _digest(r["review"])
    assert "private raw data" not in json.dumps(r)
    assert review(flow, r, FIX[1])["calls"] == 2


def test_changed_source_during_comparison_withholds_all(cfg, monkeypatch):
    source = cfg.workspace / "documents/guide.md"
    original = trial._search
    def changed(*args):
        source.write_bytes(source.read_bytes() + b"\n")
        return original(*args)
    monkeypatch.setitem(trial.TRIALS, ("research_assistant", "search_document", 1), changed)
    f, r = start(cfg, DOC)
    assert panel(r)["route"] == "comparison_unavailable" and r["local_options"] == []
    assert review(f, r, FIX[0])["calls"] == 1


def test_history_is_strategy_level_only(cfg):
    enroll(cfg, CASES[2])
    f, r = start(cfg, DOC)
    p = panel(r)
    assert p["prior"]["current_verified"] == 4 and p["prior"]["advice"] == "review_correction"
    assert p["route"] == "clarify" and p["frontier"] == [1, 2]
    assert f.decline()["calls"] == 1


def test_negative_history_veto(cfg):
    f, r = start(cfg, DOC, TICKET)
    assert review(f, r, FIX[0])["status"] == "stopped"
    (cfg.workspace / "documents/guide.md").write_text("return  window", encoding="utf-8")
    f, r = start(cfg, DOC)
    assert panel(r)["route"] == "investigate_history"
    assert f.decline()["calls"] == 1


@pytest.mark.parametrize("faults", [1, 2])
def test_retry_authority_unchanged(cfg, faults):
    f, r = start(cfg, MODULE, faults=faults)
    assert r["verified"] is (faults == 1) and r["retries"] == 1 and r["calls"] == 2
    assert not r["local_options"]


@pytest.mark.parametrize("flow_type", [StrategyFlow, AutonomyFlow])
def test_previous_api_unchanged(cfg, flow_type):
    flow, pending = begin(cfg, [TICKET], flow_type=flow_type)
    assert "alternatives" not in pending and "local_options" not in pending
    assert review(flow, pending, FIX[1])["verified"]


@pytest.mark.parametrize("kind", ["none", "digest", "objective", "modified", "forged", "budget"])
def test_approval_and_budget_still_required(cfg, kind, monkeypatch):
    flow = AlternativeFlow(cfg, budget=RunBudget(0 if kind == "budget" else 2))
    args = prepare(flow, [TICKET])
    if kind == "none":
        args["approval"] = None
    elif kind == "digest":
        args["approval"] = ExecutionApproval("0"*64)
    elif kind == "objective":
        args["objective"] += " changed"
    elif kind == "modified":
        args["plan"]["execution_authorized"] = True
    elif kind == "forged":
        args["approval"] = {"plan_sha256": args["approval"].plan_sha256}
    seen = capture(flow, monkeypatch)
    r = flow.start(**args)
    assert not r["verified"] and not seen and not r.get("local_options")
    assert not r["alternatives"]["execution_authorized"]


def cli(cfg, tmp_path, task=TICKET):
    p = plan_for(AlternativeFlow(cfg).service, [task])
    path = tmp_path / "read only.json"
    path.write_text(json.dumps(p["plan"]), encoding="utf-8")
    return [p["plan"]["objective"], "--plan-file", str(path), "--expected-sha256",
            p["plan_sha256"], "--execute"]


@pytest.mark.parametrize("action", ["approve", "option", "blank", "eof", "interrupt"])
def test_terminal_review_scope(cfg, tmp_path, action, capsys, monkeypatch):
    args = cli(cfg, tmp_path, DOC)
    out = tmp_path / "result.json"
    page = out.with_suffix(".html")
    def respond(prompt):
        r = json.loads(capsys.readouterr().out)
        assert r["comparison"]["route"] == "clarify" and len(r["local_options"]) == 2
        if action == "eof":
            raise EOFError
        if action == "interrupt":
            raise KeyboardInterrupt
        return {"approve": r["review_sha256"], "option": "1", "blank": ""}[action]
    monkeypatch.setattr("builtins.input", respond)
    code = alternatives_cli.main(args + ["--report", str(out), "--html", str(page)])
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["workflow_verified"] is (action == "approve")
    assert result["calls"] == (2 if action == "approve" else 1)
    assert code == (0 if action == "approve" else 2)
    for path in [out, page]:
        raw = path.read_text(encoding="utf-8")
        assert "guide.md" not in raw and "return  window" not in raw and "review_sha256" not in raw


@pytest.mark.parametrize("problem", ["occupied", "inside", "extension", "same_plan"])
@pytest.mark.parametrize("option", ["--report", "--html"])
def test_invalid_exports_prevent_dispatch(cfg, tmp_path, option, problem):
    args = cli(cfg, tmp_path)
    folder = cfg.workspace if problem == "inside" else tmp_path
    name = "output.html" if option == "--html" else "output.json"
    dest = folder / name
    if problem == "occupied":
        dest.write_bytes(b"keep")
    elif problem == "extension":
        dest = dest.with_suffix(".txt")
    elif problem == "same_plan":
        dest = tmp_path / "read only.json"
    previous = dest.read_bytes() if dest.exists() else None
    with pytest.raises(SystemExit) as stop:
        alternatives_cli.main(args + [option, str(dest)])
    assert stop.value.code == 2 and not AlternativeFlow(cfg).graph.path.exists()
    assert (dest.read_bytes() if dest.exists() else None) == previous


@pytest.mark.parametrize("remove", ["--plan-file", "--execute", "--expected-sha256"])
def test_cli_requires_full_review(cfg, tmp_path, remove):
    args = cli(cfg, tmp_path)
    index = args.index(remove)
    del args[index:index + (1 if remove == "--execute" else 2)]
    with pytest.raises(SystemExit) as stop:
        alternatives_cli.main(args)
    assert stop.value.code == 2 and not AlternativeFlow(cfg).graph.path.exists()


def test_demo_isolated_and_escaped(tmp_path):
    data = exercise(tmp_path)
    assert len(data["examples"]) == 14 and not data["execution_authorized"]
    data["examples"][0]["title"] = "<script>alert(1)</script>"
    text = render(data)
    assert text.count("<article ") == 14 and "&lt;script&gt;" in text and "<script" not in text
    assert "default-src 'none'" in text and "item_return" not in text
    assert "return   window" not in text and "customers.csv" not in text
