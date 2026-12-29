"""Real Ollama plans. The test harness owns approvals. All local files are temporary."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.strategies_live import runtime
from PhoenixAI_10_Demo import start, decide
from phoenix.config import Config
from phoenix.goals import GoalSession
from phoenix.llm import OllamaClient


def build(root, specs):
    runtime(root, True)
    (root / "sources/router.py").write_text("def route(x): return x\n", encoding="utf-8")
    goals = [dict(id=n, objective=PAIRS[i][0], after=parents) for n, i, parents in specs]
    board = GoalSession(Config(root), goals, model=OllamaClient(Config.from_env()))
    preview = board.preview()
    for name, i, _ in specs:
        step, = preview["scope"]["plans"][name]["steps"]
        assert (step["capability"], step["arguments"]) == PAIRS[i][1:3]
    return board


EDITS = [("target", "Converted"), None, ("query", "Payment   terms"), ("category", "late_delivery")]


@pytest.mark.parametrize("index", range(4), ids=["data", "software", "research", "business"])
def test_live_goal(tmp_path, index):
    board = build(tmp_path, [("goal", index, [])])
    result = start(board)
    if EDITS[index]:
        result = decide(board, result, EDITS[index])
    assert result["verified"] and result["calls"] == 1 + int(bool(EDITS[index]))
    assert board.results()["goal"]["audit"]["status"] == "passed"


def test_live_join(tmp_path):
    board = build(tmp_path, [("route", 3, ["research", "model"]), ("model", 0, ["module"]),
                             ("module", 1, []), ("research", 2, [])])
    result = start(board)
    for i in [0, 2, 3]:
        result = decide(board, result, EDITS[i])
    assert result["verified"] and result["calls"] == 7
    assert len(board.results()) == 4


def test_live_isolate(tmp_path):
    board = build(tmp_path, [("research", 2, []), ("route", 3, ["research"]), ("module", 1, [])])
    final = decide(board, start(board))
    assert [r["status"] for r in final["goals"]] == ["declined", "blocked", "verified"]
    assert final["calls"] == 2 and not final["verified"]


def test_live_stale(tmp_path):
    board = build(tmp_path, [("module", 1, []), ("route", 3, ["module"])])
    pending = start(board)
    (tmp_path / "sources/router.py").write_text("pass\n", encoding="utf-8")
    result = decide(board, pending, EDITS[3])
    assert result["calls"] == 2 and result["goals"][0]["status"] == "stale"
    assert not result["verified"]
