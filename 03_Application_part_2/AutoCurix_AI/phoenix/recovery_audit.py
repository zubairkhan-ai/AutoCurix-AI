"""6H. Reconcile completed reads, reused artifacts and the reviewed full plan."""
from dataclasses import dataclass

from .recovery_ranking import CHECKS
from .reviewed_repair import _require, _validate, _revise, _digest, _remaining
from .verification import key


@dataclass(frozen=True)
class Proof:
    """The exact dispatched segment and original slot for a successful operation."""
    step: dict
    record: dict
    run: str


def check_revision(service, plan, index, revision):
    """Reconstruct the one allowed change from its literal and revalidate both scopes."""
    change = revision["change"]
    step = plan["steps"][index]
    _require(change["step_id"] == step["id"] and step["arguments"][change["field"]] == change["old"],
             "change_binding_mismatch")
    expected = _revise(plan, index, change["field"], change["new"])
    _require(_digest(expected) == _digest(revision["revised_plan"]), "change_scope_mismatch")
    return _validate(service.executor.validator, expected, revision["revised_plan_sha256"])["plan"]


def replay(service, full, proofs, corrected, *, prefix=False):
    """Check results again against full-plan arguments. Never dispatch tools."""
    steps = full["steps"]
    _require(len(proofs) <= len(steps) and (prefix or len(proofs) == len(steps)), "incomplete_proof")
    seen, artifacts, checks = set(), [], []
    for step, proof in zip(steps[:len(proofs)], proofs, strict=True):
        sent, row = proof.step, proof.record
        _require(step["id"] not in seen and set(step["depends_on"]) <= seen, "dependency_proof_missing")
        seen.add(step["id"])
        # Residual plans renumber tasks. Contracts and exact typed arguments stay bound.
        fields = ("domain", "capability", "contract_version", "contract_hash", "arguments",
                  "permission", "approval_required")
        _require(_digest([sent[k] for k in fields]) == _digest([step[k] for k in fields])
                 and row["step_id"] == sent["id"] and row["task_id"] == sent["task_id"]
                 and row["depends_on"] == sent["depends_on"]
                 and row["capability"] == step["capability"] == row["outcome"]["tool"]
                 and row["domain"] == step["domain"] and row["permission"] == step["permission"]
                 and row["status"] == "succeeded" and row["outcome"]["status"] == "ok",
                 "step_binding_mismatch")
        verdict, artifact = service.verifier.verify(step, row["outcome"]["result"])
        _require(verdict["status"] == "passed" and _digest(verdict) == _digest(row["verification"]),
                 "postcondition_failed")
        sid = step["id"]
        if sid in corrected:
            proof_code, input_sha = corrected[sid]
            _require(verdict["code"] == CHECKS[key(step)].proof == proof_code, "wrong_verifier")
            if artifact is not None:
                _require(artifact.sha256 == input_sha, "changed_recovery_input")
        if prefix:
            _require(artifact is not None, "no_reusable_artifact")
        if artifact is not None:
            _require(artifact.unchanged(), "artifact_changed")
            artifacts.append(artifact)
        checks.append({"step_id": sid, "domain": step["domain"], "proof": verdict["code"],
                       "corrected": sid in corrected, "status": "passed"})
    _require(prefix or set(corrected) <= seen, "missing_correction")
    return checks, artifacts


def audit(service, original, changes, proofs, corrected, pins, runs, max_calls, max_retries):
    """Issue a fresh success decision only after independent structural and result checks."""
    current = original
    _require(len(changes) == len(corrected) == len(runs) - 1, "incomplete_history")
    _require(len({r["run_id"] for r in runs}) == len(runs), "repeated_run")
    calls = retries = 0
    offset = 0
    expected_proofs = []
    for i, result in enumerate(runs):
        if i:
            rev = changes[i-1]
            offset = rev["index"]
            _require(rev["failed_run"] == runs[i-1]["run_id"], "broken_history")
            current = check_revision(service, current, offset, rev)
            plan = rev["remaining_plan"]
            rebuilt = _remaining(current, offset, service.executor.validator)
            _validate(service.executor.validator, rebuilt, rev["remaining_plan_sha256"])
            _require(_digest(plan) == _digest(rebuilt) and rev["revision_number"] == i
                     and rev["reused"] == [s["id"] for s in current["steps"][:offset]]
                     and result["budget"]["max_retries"] == rev["max_retries"]
                     and result["approval_scope"].get("retry_steps", []) == rev["retry_steps"]
                     and not result["approval_scope"]["approved_steps"], "revision_scope_mismatch")
        else:
            plan = original
        _validate(service.executor.validator, plan, result["plan_sha256"])
        _require(result["execution_authorized"] is True, "unapproved_segment")
        completed = len(plan["steps"])
        if i < len(changes):
            change = changes[i]
            completed = change["index"] - offset
            _require(0 <= completed < len(plan["steps"]) and result["reason"] == "tool_failed"
                     and result["status"] == "failed" and result["verified"] is False
                     and result["steps"][completed]["status"] == "failed"
                     and result["steps"][completed]["outcome"]["retryable"] is False
                     and result["failed_step_id"] == plan["steps"][completed]["id"]
                     and result["steps"][completed]["outcome"]["failure_code"] == change["failure_code"]
                     and all(r["status"] == "skipped" for r in result["steps"][completed+1:]),
                     "invalid_failure_boundary")
        else:
            _require(result["status"] == "succeeded" and result["verified"] is True, "unfinished_run")
        count = extra = 0
        for j, (step, row) in enumerate(zip(plan["steps"], result["steps"], strict=True)):
            _require(row["step_id"] == step["id"] and row["capability"] == step["capability"]
                     and row["domain"] == step["domain"] and row["permission"] == step["permission"]
                     and row["depends_on"] == step["depends_on"], "invalid_step_lineage")
            if j < completed:
                expected_proofs.append((result["run_id"], step["id"]))
            prior = row.get("prior_failures", [])
            _require(type(row["attempts"]) is int and row["attempts"] == len(prior) + int("outcome" in row), "attempt_mismatch")
            if prior:
                _require(step["id"] in result["approval_scope"]["retry_steps"]
                         and all(service.recovery.eligible(step, f) for f in prior), "invalid_retry")
            count += row["attempts"]
            extra += len(prior)
        budget = result["budget"]
        _require(count == budget["calls_used"] <= budget["max_calls"]
                 and extra == budget["retries_used"] <= budget["max_retries"], "budget_mismatch")
        calls += count
        retries += extra
    _require(calls <= max_calls and retries <= max_retries, "budget_exceeded")
    _require(expected_proofs == [(p.run, p.step["id"]) for p in proofs], "proof_order_mismatch")
    checks, artifacts = replay(service, current, proofs, corrected)
    _require(all(a.unchanged() for a in (*pins, *artifacts)), "artifact_changed")
    return {"status": "passed", "checks": checks, "calls": calls, "retries": retries,
            "replans": len(changes), "reused": offset, "verified_steps": len(checks)}
