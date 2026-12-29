"""Exercise the original executor with the independent research adapter from 5B."""
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from phoenix import execution
from phoenix.coordination import RunBudget
from phoenix.recovery_memory import RecoveryMemory, _signature, _timing
from test_controlled_recovery import FIRST, SECOND, approve, instrument, run, temporary


def fault(kind="resource_busy"):
    return temporary(evidence={"io_condition": kind, "input": "private-payload"})


def observe(root, responses, *, cap=2, budget=RunBudget(), enabled=True):
    service, plan, calls, waits = instrument(root, responses, budget=budget)
    if enabled:
        service.memory = RecoveryMemory(root / "memory")
    approval = approve(service, plan, (FIRST, SECOND), cap or 1)
    if cap == 0:
        approval = replace(approval, recovery=None)
    return run(service, plan, approval), calls, waits


def warm(root):
    for index in range(3):
        result, calls, waits = observe(root, [fault(), fault(), None])
        assert result["verified"] and calls == [23, 23, 23, 19] and waits == [0.2, 0.4]
        assert result["memory"]["timing"]["prior_runs"] == index
        assert result["memory"]["observation"] == "late"


def test_learns_after_distinct_runs_and_ages_out(tmp_path):
    warm(tmp_path)
    for _ in range(4):
        result, calls, waits = observe(tmp_path, [fault(), None])
        assert result["verified"] and waits == [0.4] and calls == [23, 23, 19]
        assert result["memory"]["observation"] == "adapted"
    probe, _, waits = observe(tmp_path, [fault(), None])
    assert waits == [0.2] and probe["memory"]["timing"]["reason"] == "recheck_default"
    assert probe["memory"]["timing"]["prior_runs"] == 4


def test_actual_process_restart_recalls_historical_outcomes(tmp_path):
    warm(tmp_path)
    root = Path(__file__).resolve().parents[1]
    code = """import sys
from pathlib import Path
sys.path.insert(0, str(Path('tests').resolve()))
from test_recovery_memory import observe, fault
r, calls, waits = observe(Path(sys.argv[1]), [fault(), None])
print(json.dumps([r['verified'], waits, r['memory']['timing']['prior_runs']]))
"""
    reply = subprocess.run([sys.executable, "-c", "import json\n" + code, str(tmp_path)],
                           cwd=root, capture_output=True, text=True, timeout=60, check=True)
    assert json.loads(reply.stdout) == [True, [0.4], 3]


def test_no_memory_leaves_exact_retry_semantics(tmp_path):
    warm(tmp_path)
    result, calls, waits = observe(tmp_path, [fault(), None], enabled=False)
    assert result["verified"] and waits == [0.2] and calls == [23, 23, 19]
    assert "memory" not in result
    result, _, waits = observe(tmp_path, [fault(), None])
    assert result["memory"]["timing"]["prior_runs"] == 3 and waits == [0.4]


def test_no_approval_no_effects_or_learning(tmp_path):
    service, plan, calls, waits = instrument(tmp_path, [fault()])
    service.memory = RecoveryMemory(tmp_path / "history")
    for decision in (None, replace(approve(service, plan, (FIRST,)), plan_sha256="0"*64)):
        result = run(service, plan, decision)
        assert result["status"] == "blocked" and "memory" not in result
    assert not service.memory.store.path.exists() and not calls and not waits


def test_learning_cannot_grant_retries_or_add_calls(tmp_path):
    warm(tmp_path)
    result, calls, waits = observe(tmp_path, [fault()], cap=0)
    assert result["route"] == "review_retry" and calls == [23] and waits == []
    assert result["memory"] == {"status": "no_observation"}
    result, calls, waits = observe(tmp_path, [fault(), fault(), None], cap=1)
    assert result["route"] == "review_budget" and calls == [23, 23] and waits == [0.4]
    assert result["memory"]["observation"] == "exhausted"


def test_failures_weaken_learned_preference(tmp_path):
    warm(tmp_path)
    for _ in range(3):
        result, _, _ = observe(tmp_path, [fault(), fault()], cap=1)
        assert result["memory"]["observation"] == "exhausted"
    result, _, waits = observe(tmp_path, [fault(), None])
    history = result["memory"]["timing"]
    assert history["reason"] == "persistent_failure" and history["exhausted"] == 3
    assert waits == [0.2] and result["verified"]


@pytest.mark.parametrize("name", ["domain", "capability", "contract_version", "contract_hash"])
def test_incompatible_operations_have_separate_history(tmp_path, name):
    _, plan, _, _ = instrument(tmp_path, [])
    step = plan["steps"][0]
    changed = {**step, name: 2 if name == "contract_version" else "other"}
    assert _signature(step, "code", "busy") != _signature(changed, "code", "busy")


@pytest.mark.parametrize("condition", ["read_timeout", "sharing_violation", None])
def test_fault_types_and_workspaces_are_independent(tmp_path, condition):
    warm(tmp_path)
    response = temporary() if condition is None else fault(condition)
    for root, failure in ((tmp_path, response), (tmp_path / "separate", fault())):
        result, _, waits = observe(root, [failure, None])
        assert result["memory"]["timing"]["prior_runs"] == 0 and waits == [0.2]


def test_time_and_call_limits_take_priority(tmp_path):
    warm(tmp_path)
    service, plan, calls, waits = instrument(tmp_path, [fault(), None], budget=RunBudget(3, 0.3))
    service.memory = RecoveryMemory(tmp_path / "memory")
    service.clock = lambda: sum(waits)
    result = run(service, plan, approve(service, plan, (FIRST,)))
    assert result["verified"] and waits == [0.2] and result["memory"]["timing"]["first_wait_ms"] == 200
    for budget in (RunBudget(2), RunBudget(3, 0.1)):
        result, calls, waits = observe(tmp_path, [fault()], budget=budget)
        assert not result["verified"] and calls == [23] and waits == []
        assert result["memory"]["status"] == "no_observation"


def test_later_retry_keeps_shared_budget_and_default_schedule(tmp_path):
    warm(tmp_path)
    result, calls, waits = observe(tmp_path, [fault(), None, fault(), None])
    assert result["verified"] and calls == [23, 23, 19, 19] and waits == [0.4, 0.4]
    assert result["budget"]["retries_used"] == 2
    assert result["memory"]["observation"] == "adapted"
    with closing(sqlite3.connect(RecoveryMemory(tmp_path / "memory").store.path)) as db:
        assert db.execute("SELECT count(*) FROM experience").fetchone() == (4,)


@pytest.mark.parametrize("responses", [
    [None, None],
    [fault(), {"status": "ok", "tool": "measure", "result": {"observed": 90}}],
    [fault(), None, temporary(retryable=False)],
    [fault(), fault("read_timeout"), None],
    [fault("arbitrary text"), None],
    [temporary(retryable=1)],
])
def test_no_false_positive_samples(tmp_path, responses):
    result, _, _ = observe(tmp_path, responses)
    assert result["memory"]["status"] == "no_observation"
    assert not (tmp_path / "memory").exists()


@pytest.mark.parametrize("event", ["retry_intent", "run_finished"])
def test_incomplete_journal_cannot_teach(tmp_path, monkeypatch, event):
    original = execution._event

    def fail(stream, name, **fields):
        if name == event:
            raise OSError("private")
        original(stream, name, **fields)

    monkeypatch.setattr(execution, "_event", fail)
    result, _, _ = observe(tmp_path, [fault(), None])
    assert result["reason"] == "journal_failure" and not result["verified"]
    assert not (tmp_path / "memory").exists()


def test_lookup_error_does_not_repeat_a_dispatch(tmp_path, monkeypatch):
    service, plan, calls, waits = instrument(tmp_path, [fault(), None])
    service.memory = RecoveryMemory(tmp_path / "memory")

    def broken(*args, **kwargs):
        raise OSError("Do not leak private details")

    monkeypatch.setattr(service.memory.store, "record", broken)
    result = run(service, plan, approve(service, plan, (FIRST,)))
    assert result["verified"] and calls == [23, 23, 19] and waits == [0.2]
    assert result["memory"]["status"] == "unavailable"
    assert "private" not in json.dumps(result["memory"])


def test_unreadable_database_falls_back_without_truncating(tmp_path):
    path = RecoveryMemory(tmp_path / "memory").store.path
    path.parent.mkdir()
    path.write_bytes(b"broken database")
    result, calls, waits = observe(tmp_path, [fault(), None])
    assert result["verified"] and calls == [23, 23, 19] and waits == [0.2]
    assert result["memory"] == {"status": "unavailable"}
    assert path.read_bytes() == b"broken database"


def test_locked_history_never_retries_a_finished_step(tmp_path):
    warm(tmp_path)
    with closing(sqlite3.connect(RecoveryMemory(tmp_path / "memory").store.path)) as db:
        db.execute("BEGIN EXCLUSIVE")
        result, calls, waits = observe(tmp_path, [fault(), None])
        assert result["verified"] and result["memory"]["status"] == "unavailable"
        assert calls == [23, 23, 19] and waits == [0.2]


def test_revalidation_cannot_be_bypassed_by_learned_delay(tmp_path):
    warm(tmp_path)
    service, plan, calls, waits = instrument(tmp_path, [fault(), None])
    service.memory = RecoveryMemory(tmp_path / "memory")

    def revoke(delay):
        waits.append(delay)
        service.executor.validator.policies["research"] = lambda *_: "disabled"

    service.sleeper = revoke
    result = run(service, plan, approve(service, plan, (FIRST,)))
    assert waits == [0.4] and calls == [23]
    assert result["reason"] == "recovery_revalidation_failed"
    assert result["memory"]["status"] == "no_observation"


def test_invalid_history_labels_are_rejected():
    with pytest.raises(ValueError):
        _timing(["late", "late", "late", "arbitrary"])
