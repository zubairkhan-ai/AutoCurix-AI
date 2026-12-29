"""Qwen chooses each operation. Local fixtures alone determine the corrective action."""
import pytest

from checks.diagnosis_live import PAIRS
from checks.strategies_live import runtime, plan
from phoenix.config import Config
from phoenix.domains import preview_tasks
from phoenix.execution import ExecutionApproval
from phoenix.recovery_flow import RecoveryFlow


def start(flow, preview):
    return flow.start(preview["plan"], objective=preview["plan"]["objective"],
                      approval=ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True))


@pytest.mark.parametrize("case,expected",
                         tuple(zip(PAIRS, ["Converted", None, "Payment   terms", "late_delivery"], strict=True)),
                         ids=["data_science", "software", "research", "business"])
def test_live_flow(tmp_path, case, expected):
    # The same live plan runs on two local inputs. Only one supports a confirmed cause.
    session = runtime(tmp_path / "positive", True)
    runtime(tmp_path / "negative", False)
    preview = plan(session, case)
    other = start(RecoveryFlow(Config(tmp_path / "negative")), preview)
    assert other["status"] == "stopped" and other["calls"] == 1
    assert other["rankings"][0]["code"] == case[3] and not other["rankings"][0]["options"]
    flow = RecoveryFlow(Config(tmp_path / "positive"))
    first = start(flow, preview)
    assert not first["verified"] and first["rankings"][0]["code"] == case[3]
    if expected is None:
        assert first["reason"] == "manual_source_review" and "review" not in first
        assert (tmp_path / "positive/sources/router.py").read_text(encoding="utf-8") == "a = [1, 2"
        return
    assert first["status"] == "review_required" and first["execution_authorized"] is False
    assert first["review"]["change"]["new"] == expected
    assert flow.resume(reviewed_sha256=preview["plan_sha256"])["status"] == "blocked"
    done = flow.resume(reviewed_sha256=first["review_sha256"])
    assert done["verified"] and done["calls"] == 2 and done["replans"] == 1
    assert done["audit"]["checks"][0]["proof"] == first["review"]["expected_proof"]


def test_live_four_domains(tmp_path):
    session = runtime(tmp_path, True)
    (tmp_path / "sources/router.py").write_text("def process(ticket):\n    return ticket\n", encoding="utf-8")
    tasks = []
    for index in (1, 2, 3, 0):
        pair = PAIRS[index]
        step, = plan(session, pair)["plan"]["steps"]
        tasks.append(dict(source=("and then " if tasks else "") + pair[0],
                          capability=step["capability"], arguments=step["arguments"]))
    # The host fixes only the order and initial approvals of these live selections.
    flow = RecoveryFlow(Config(tmp_path), max_replans=3)
    preview = preview_tasks(flow.service, " ".join(a["source"] for a in tasks), tasks)
    assert preview["status"] == "review_required" and not preview["execution_authorized"]
    current = start(flow, preview)
    for i, value in enumerate(("Payment   terms", "late_delivery", "Converted"), 1):
        assert current["status"] == "review_required", current.get("reason")
        review = current["review"]
        assert review["change"]["new"] == value and len(review["reused"]) == i
        assert not review["execution_authorized"]
        current = flow.resume(reviewed_sha256=current["review_sha256"])
    assert current["verified"] and current["calls"] == 7 and current["replans"] == 3
    assert len({c["domain"] for c in current["audit"]["checks"]}) == 4
    assert current["runs"][2]["steps"][0]["outcome"]["result"]["dispatched"] is False
