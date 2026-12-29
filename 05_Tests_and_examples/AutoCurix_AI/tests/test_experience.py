"""Learning uses independently observed outcomes. A prior never authorizes a new plan."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json

import pytest

from PhoenixAI_9_Demo import CASES, TIE, accept, probe, setup, teach, single_class
from PhoenixAI_8EF_Demo import approved, enroll, prepare
from phoenix.adaptive_recovery import AdaptiveFlow
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.execution import ExecutionApproval
from phoenix.experience import ExperienceSession, main
from phoenix.graph_maintenance import snapshot


@pytest.fixture
def cfg(tmp_path):
    return setup(tmp_path / "local history")


domains = pytest.mark.parametrize("case", CASES[:4], ids=lambda c: c.name)


@domains
def test_learning_curve(cfg, case):
    for n in range(5):
        session, pending = probe(cfg, case)
        assert pending["experience"]["verified"] == n
        assert pending["execution_authorized"] is False
        if n < 4:
            assert pending["status"] == "withheld" and "review" not in pending
            teach(cfg, case, dependent=n == 3)
    assert pending["experience"]["matched"] == 3
    graph = AdaptiveFlow(cfg).graph
    before = snapshot(graph)
    result = accept(session, pending, case.changes[0])
    assert result["status"] == "verified" and result["calls"] == 1
    assert result["workflow"]["replans"] == result["workflow"]["retries"] == 0
    assert snapshot(graph) == before
    assert accept(session, pending, case.changes[0])["status"] == "blocked"


@domains
def test_repetition_alone_cannot_promote(cfg, case):
    for _ in range(4):
        teach(cfg, case)
    _, view = probe(cfg, case)
    assert view["reason"] == "insufficient_support" and view["experience"]["contexts"] == 1


@domains
def test_review_copy_and_concurrency(cfg, case):
    enroll(cfg, case)
    session, view = probe(cfg, case)
    digest = view["review"]["revised_plan_sha256"]
    view["review"]["revised_plan"]["steps"].clear()
    view["experience"]["verified"] = 800
    def call(_):
        return session.accept(reviewed_sha256=view["review_sha256"], approval=ExecutionApproval(digest))
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(call, range(2)))
    assert sorted(r["status"] for r in results) == ["blocked", "verified"]
    assert sum(r.get("calls", 0) for r in results) == 1
    assert next(r for r in results if r["status"] == "verified")["experience"]["verified"] == 4


@domains
def test_history_drift(cfg, case):
    enroll(cfg, case)
    f, v = probe(cfg, case)
    teach(cfg, case)
    assert accept(f, v, case.changes[0])["reason"] == "stale_review"


@domains
def test_history_window(cfg, case):
    enroll(cfg, case)
    f = ExperienceSession(cfg, window=3)
    result = f.preview(**prepare(f, case.actions))
    assert result["experience"]["verified"] == 3 and result["status"] == "withheld"


@pytest.mark.parametrize("ttl", [0, -1, True, 1.5, 301, None])
def test_invalid_ttl(cfg, ttl):
    f = ExperienceSession(cfg)
    assert f.preview(**prepare(f, CASES[0].actions), ttl_seconds=ttl)["reason"] == "invalid_ttl"


@pytest.mark.parametrize("wrong", ["token", "old", "extra", "missing", "dependency", "replaced", "decline", "expired"])
def test_authority(cfg, wrong, monkeypatch):
    case = CASES[3]
    enroll(cfg, case)
    f, v = probe(cfg, case)
    s = v["review"]
    token = v["review_sha256"]
    approval = ExecutionApproval(s["revised_plan_sha256"])
    if wrong == "token":
        token = "0" * 64
    elif wrong == "old":
        approval = ExecutionApproval(s["original_plan_sha256"])
    elif wrong == "extra":
        approval = replace(approval, approved_steps=("other",))
    elif wrong == "missing":
        approval = None
    elif wrong == "dependency":
        approval = replace(approval, dependencies_reviewed=True)
    elif wrong == "replaced":
        assert f.preview(**prepare(f, case.actions))["review_sha256"] != token
    elif wrong == "decline":
        assert f.decline()["status"] == "declined"
    else:
        monkeypatch.setattr("phoenix.controlled_autonomy.monotonic", lambda: float("inf"))
    assert f.accept(reviewed_sha256=token, approval=approval)["status"] == "blocked"
    assert accept(f, v, case.changes[0])["status"] == "blocked"


@pytest.mark.parametrize("index,path", [(0, "datasets/customers.csv"), (2, "documents/guide.md"),
                                        (3, "business/routing.json")])
def test_input_changed(cfg, index, path):
    case = CASES[index]
    enroll(cfg, case)
    f, v = probe(cfg, case)
    target = cfg.workspace / path
    target.write_bytes(target.read_bytes() + b"\n")
    assert accept(f, v, case.changes[0])["reason"] == "stale_review"


def test_counterexample_blocks_even_after_later_success(cfg):
    case = CASES[0]
    enroll(cfg, case)
    path = cfg.workspace / "datasets/customers.csv"
    raw = path.read_bytes()
    single_class(cfg)
    assert probe(cfg, case)[1]["reason"] == "insufficient_classes"
    assert not approved(AutonomyFlow, cfg, case)[1]["verified"]
    path.write_bytes(raw)
    enroll(cfg, case)
    f = ExperienceSession(cfg, window=4)
    result = f.preview(**prepare(f, case.actions))
    assert result["reason"] == "counterexample" and result["experience"]["counterexamples"] >= 1


def test_never_copy_old_literals(cfg):
    enroll(cfg, CASES[3])
    (cfg.workspace / "business/routing.json").write_text(
        '{"late_payment":{"queue":"Finance","response_hours":3}}', encoding="utf-8")
    f = ExperienceSession(cfg)
    action = ("Route ticket OP-9 with category late-payment", "route_ticket",
              {"category":"late-payment", "ticket":"OP-9"})
    v = f.preview(**prepare(f, [action]))
    assert "item_return" not in json.dumps(v)
    assert "late_payment" not in json.dumps(v["experience"])
    result = accept(f, v, ("category", "late_payment"))
    assert result["status"] == "verified"
    assert result["workflow"]["runs"][0]["steps"][0]["outcome"]["result"]["dispatched"] is False


def test_unseen_context_and_different_domain(cfg):
    enroll(cfg, CASES[3])
    assert probe(cfg, CASES[0])[1]["reason"] == "no_precedent"
    path = cfg.workspace / "business/routing.json"
    rules = json.loads(path.read_text())
    rules["extra"] = rules["item_return"]
    path.write_text(json.dumps(rules))
    assert probe(cfg, CASES[3])[1]["reason"] == "unfamiliar_context"


def test_approval_and_ambiguity(cfg):
    f = ExperienceSession(cfg)
    args = prepare(f, [TIE])
    assert f.preview(**dict(args, approval=None))["reason"] == "original_read_approval_required"
    assert f.preview(**args)["reason"] == "no_unique_edit"


def test_unreadable_history(cfg, monkeypatch):
    def broken(*args):
        raise ValueError("private incident")
    monkeypatch.setattr("phoenix.experience.snapshot", broken)
    result = probe(cfg, CASES[0])[1]
    assert result["reason"] == "evidence_unavailable" and "private" not in json.dumps(result)


@pytest.mark.parametrize("action", ["approve", "decline", "wrong"])
def test_terminal(cfg, tmp_path, action, monkeypatch, capsys):
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(cfg.workspace))
    enroll(cfg, CASES[3])
    args = prepare(ExperienceSession(cfg), CASES[3].actions)
    file = tmp_path / "sample.json"
    file.write_text(json.dumps(args["plan"]))
    view = {}
    def answer(prompt):
        if not view:
            view.update(json.loads(capsys.readouterr().out))
            return "" if action == "decline" else view["review_sha256"]
        return "x" if action == "wrong" else view["review"]["revised_plan_sha256"]
    monkeypatch.setattr("builtins.input", answer)
    code = main([args["objective"], "--execute", "--plan-file", str(file),
                 "--expected-sha256", args["approval"].plan_sha256])
    assert code == (0 if action == "approve" else 2)
