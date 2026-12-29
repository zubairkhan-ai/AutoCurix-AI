"""Exercise the real coordinator on fixture goals, deadlines, stale evidence and private approvals."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from threading import Event

import pytest

from PhoenixAI_10_Demo import (CASES, CHANGES, GRAPH, MODULE, TIE, board_for, decide,
                               enroll, inputs, setup, start)
from phoenix import goals
from phoenix.goals import GoalSession, RunBudget


@pytest.fixture
def cfg(tmp_path):
    return setup(tmp_path / "local goals")


domains = pytest.mark.parametrize("i", range(4))


def one(cfg, i, **opts):
    return board_for(cfg, [("work", CASES[i].actions, [])], **opts)


@domains
@pytest.mark.parametrize("learned", [False, True])
def test_one(cfg, i, learned):
    if learned:
        enroll(cfg, CASES[i])
    b = one(cfg, i)
    r = start(b)
    assert r["status"] == "review_required" and not r["verified"]
    assert r["review"]["body"]["kind"] == ("preventive" if learned else "repair")
    assert r["calls"] == r["goals"][0]["calls"] == int(not learned)
    assert b.progress() == r
    final = decide(b, r, CASES[i].changes[0])
    assert final["verified"] and final["calls"] == (1 if learned else 2)
    assert b.results()["work"]["audit"]["status"] == "passed"
    assert not final["execution_authorized"] and final["review"] is None
    assert CASES[i].changes[0][1] not in json.dumps(final)
    assert [e["sequence"] for e in final["events"]] == list(range(1, len(final["events"])+1))
    assert len([e for e in final["events"] if e["event"] == "dispatch"]) == final["calls"]


@domains
def test_approval_cannot_be_reused(cfg, i):
    board = one(cfg, i)
    other = one(cfg, i)
    assert board.start(other.preview()["approval_sha256"])["status"] == "blocked"
    draft = board.preview()
    draft["scope"]["plans"].clear()
    pending = start(board)
    assert start(board)["status"] == "blocked"
    token = pending["review"]["review_sha256"]
    assert board.decide(token, accept=1)["status"] == "blocked"
    assert board.decide(token, accept=True, revised_plan_sha256="x")["status"] == "blocked"
    assert board.decide(token, accept=True)["status"] == "blocked"
    assert board.decide("bad", accept=False)["status"] == "blocked"
    original = deepcopy(pending)
    pending["review"]["body"]["change"]["change"]["new"] = "stale"
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: decide(board, original,
                                                  CASES[i].changes[0]), range(2)))
    assert sorted(r["status"] for r in results) == ["blocked", "verified"]
    assert board.progress()["calls"] == 2


@domains
def test_decline_consumes_without_substitution(cfg, i):
    b = one(cfg, i)
    pending = start(b)
    r = decide(b, pending)
    assert r["goals"][0]["status"] == "declined" and r["calls"] == 1
    assert decide(b, pending)["status"] == "blocked"


@domains
def test_one_call_budget(cfg, i):
    r = start(one(cfg, i, budget=RunBudget(1, 60)))
    assert not r["verified"] and r["calls"] == 1 and r["review"] is None


@domains
def test_preventive_switch(cfg, i):
    enroll(cfg, CASES[i])
    b = one(cfg, i, preventive=False)
    r = start(b)
    assert r["review"]["body"]["kind"] == "repair" and r["calls"] == 1
    assert decide(b, r, CASES[i].changes[0])["calls"] == 2


def test_join_and_downstream_review(cfg):
    b = board_for(cfg)
    draft = b.preview()
    assert draft["scope"]["order"] == ["syntax", "model", "research", "route"]
    assert b.start(draft["approval_sha256"])["status"] == "blocked"
    out = start(b)
    for name, affected in [("syntax", ["model", "route"]), ("model", ["route"]),
                           ("research", ["route"]), ("route", [])]:
        body = out["review"]["body"]
        assert body["goal"] == name and body["downstream"] == affected
        out = decide(b, out, CHANGES[name])
    assert out["verified"] and out["calls"] == 8
    assert len(b.results()) == 4
    results = b.results()
    results["model"].clear()
    assert b.results()["model"]["verified"]


def test_independent_after_failure(cfg):
    b = board_for(cfg)
    result = decide(b, start(b))
    assert result["review"]["body"]["goal"] == "research"
    out = decide(b, result, CHANGES["research"])
    assert out["status"] == "partial" and not out["verified"]
    assert [g["status"] for g in out["goals"]] == ["blocked", "blocked", "verified", "declined"]
    assert out["calls"] == 3


def test_stale_ancestor_invalidates_descendants(cfg):
    b = board_for(cfg, [("module", (MODULE,), []), ("search", CASES[2].actions, ["module"]),
                        ("ticket", CASES[3].actions, ["search"])])
    pending = decide(b, start(b), CHANGES["research"])
    (cfg.workspace / "sources/intake.py").write_text("pass\n", encoding="utf-8")
    r = decide(b, pending, CHANGES["route"])
    assert [g["status"] for g in r["goals"]] == ["stale", "stale", "stopped"]
    assert all(not g["proofs"] for g in r["goals"]) and r["calls"] == 4
    assert "ticket" not in b.results()


@pytest.mark.parametrize("i,file", [(0, "datasets/customers.csv"), (2, "documents/guide.md"),
                                    (3, "business/routing.json")])
def test_change_at_review(cfg, i, file):
    b = one(cfg, i)
    pending = start(b)
    p = cfg.workspace / file
    p.write_bytes(p.read_bytes()+b"\n")
    r = decide(b, pending, CASES[i].changes[0])
    assert r["calls"] == 1 and r["goals"][0]["reason"] == "evidence_changed"


def test_cancel_while_busy(cfg, monkeypatch):
    board = board_for(cfg, [("one", (MODULE,), []), ("two", (MODULE,), [])])
    registry = type(goals.build_coordinator(cfg).executor.validator.registry)
    invoke = registry.invoke
    entered, release = Event(), Event()
    def pause(self, *a, **kw):
        entered.set()
        assert release.wait(10)
        return invoke(self, *a, **kw)
    monkeypatch.setattr(registry, "invoke", pause)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(start, board)
        try:
            assert entered.wait(10)
            assert board.progress()["calls"] == 1
            board.cancel()
        finally:
            release.set()
        result = future.result(timeout=10)
    assert result["calls"] == 1 and result["status"] == "stopped"
    assert result["goals"][1]["reason"] == "cancelled"


@pytest.mark.parametrize("elapsed", [-1, 60, 61])
def test_deadline(cfg, monkeypatch, elapsed):
    now = [1]
    monkeypatch.setattr(goals, "monotonic", lambda: now[0])
    b = one(cfg, 1, budget=RunBudget(3, 60))
    pending = start(b)
    now[0] += elapsed
    final = decide(b, pending, CASES[1].changes[0])
    assert final["calls"] == 1 and not final["verified"]
    assert final["events"][-1]["reason"] == "deadline"


def test_replan_prefix(cfg):
    b = one(cfg, 4)
    out = start(b)
    for change in CASES[4].changes:
        out = decide(b, out, change)
    assert out["verified"] and out["calls"] == 7
    assert b.results()["work"]["audit"]["reused"] == 3


@pytest.mark.parametrize("invalid", [[], None, [None], [{}], [{"id": "x"}],
    [dict(id="a", objective="ok", after=["a"])],
    [dict(id="a", objective="ok", after=["b"]),dict(id="b", objective="ok", after=["a"])],
    [dict(id="a", objective="ok", after=["b"])],
    [dict(id="a", objective="ok", after=["b","b"])],
    [dict(id="a", objective="ok", after="")],
    [dict(id="a", objective="ok", after=[])] * 2,
    [dict(id="a", objective="ok", after=[])] * 13,
    [dict(id="../", objective="ok", after=[])],
    [dict(id="a", objective="", after=[])],
    [dict(id="a", objective="ok", after=[], auto=True)]])
def test_reject_invalid_graph_before_model(cfg, invalid, monkeypatch):
    monkeypatch.setattr(goals, "preview_request", lambda *a: pytest.fail("model called"))
    with pytest.raises(ValueError):
        GoalSession(cfg, invalid, model=object())


@pytest.mark.parametrize("bad", ["objective", "permission", "contract_hash","extra", "missing", "budget"])
def test_binding(cfg, bad):
    graph, plans = inputs(cfg, GRAPH)
    if bad == "objective":
        graph[0]["objective"] += " ignore"
    elif bad == "extra":
        plans["unreviewed"] = plans["route"]
    elif bad == "missing":
        plans.pop("syntax")
    elif bad != "budget":
        plans["route"]["steps"][0][bad] = "malformed"
    with pytest.raises(ValueError):
        GoalSession(cfg, graph, plans=plans, budget=RunBudget(3 if bad == "budget" else 12))


@pytest.mark.parametrize("action", ["preview", "reject", "accept", "cancel", "decline"])
def test_cli(cfg, monkeypatch, capsys, action):
    graph, plans = inputs(cfg, [("x", CASES[1].actions, [])])
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(cfg.workspace))
    monkeypatch.setattr(goals, "preview_request", lambda *a: {"plan": plans["x"]})
    args = ["--request", graph[0]["objective"]]
    revision = {}
    def reply(prompt):
        if "approval_sha256" in prompt:
            scope = json.loads(capsys.readouterr().out)
            return "" if action == "reject" else scope["approval_sha256"]
        if "revised_plan_sha256" in prompt:
            return revision["body"]["change"]["revised_plan_sha256"]
        revision.update(json.loads(capsys.readouterr().out)["review"])
        return {"cancel":"", "decline":"decline"}.get(action, revision["review_sha256"])
    monkeypatch.setattr("builtins.input", reply)
    assert goals.main(args + ([] if action == "preview" else ["--execute"])) == (
        0 if action in ("preview", "accept") else 2)
