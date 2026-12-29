"""Controlled, sequential execution of a previously reviewed dependency plan.

Trust the application that supplies the validator, registry and approval. Never
take authority from a plan, a model response or a previous validation report.
"""
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Protocol, runtime_checkable
from uuid import uuid4

from .controlled_recovery import RecoveryPolicy
from .plan_validation import PlanValidator


class Supervision(Protocol):
    """Veto-only extension. A separate trusted instance is supplied for each run."""

    def preflight(self, steps: list[dict]) -> str | None: ...
    def before_step(self, sid: str) -> str | None: ...
    def verify(self, sid: str, payload: dict) -> dict: ...


@runtime_checkable
class RecoverySupervision(Supervision, Protocol):
    """Additional vetoes for an explicit, plan-bound recovery decision."""

    def enable_recovery(self, policy: RecoveryPolicy) -> bool: ...
    def retry_eligible(self, sid: str, outcome: dict) -> bool: ...
    def wait_for_retry(self, retries: int, remaining: int) -> str | None: ...


@dataclass(frozen=True)
class ExecutionApproval:
    """Decision from the caller for one exact plan. Step IDs are not tool names."""

    plan_sha256: str
    approved_steps: tuple[str, ...] = ()
    dependencies_reviewed: bool = False
    recovery: RecoveryPolicy | None = None


def _blocked(reason, **detail):
    return {"schema_version": 1, "status": "blocked", "execution_authorized": False,
            "reason": reason, "detail": detail, "steps": []}


def _check_reviews(report, decision):
    # An unknown review type is a stop condition, including in future schemas.
    unresolved = [item for item in report["reviews"]
                  if item["code"] not in {"approval_required", "dependency_review"}]
    if unresolved:
        return _blocked("unresolved_review", reviews=unresolved)
    plan = report["plan"]
    if plan["dependency_review_required"] and not decision.dependencies_reviewed:
        return _blocked("dependency_review_required")
    required = {s["id"] for s in plan["steps"] if s["approval_required"]}
    approved = set(decision.approved_steps)
    if len(approved) != len(decision.approved_steps) or approved - required:
        return _blocked("invalid_step_approval")
    if required - approved:
        return _blocked("approval_required", step_ids=sorted(required - approved))
    return None


def _event(stream, event, **fields):
    """Persist intent before dispatch. Keep arguments, raw errors and results out of logs."""
    record = {"time": datetime.now(timezone.utc).isoformat(), "event": event, **fields}
    stream.write(json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


class ExecutionEngine:
    """Sole dispatcher. Repeat only a separately approved, supervised read."""

    def __init__(self, validator: PlanValidator, *, log_dir, prepare=None):
        self.validator = validator
        self.log_dir = Path(log_dir)
        self.prepare = prepare

    def execute(self, plan, *, objective, approval=None, supervision: Supervision | None = None):
        """Optional per-run supervision can veto steps, never authorize them."""
        if approval is None:
            return _blocked("execution_approval_required")
        if (type(approval) is not ExecutionApproval
                or type(approval.plan_sha256) is not str
                or not re.fullmatch("[0-9a-f]{64}", approval.plan_sha256)
                or type(approval.dependencies_reviewed) is not bool
                or (approval.recovery is not None and type(approval.recovery) is not RecoveryPolicy)
                or type(approval.approved_steps) is not tuple
                or any(type(i) is not str for i in approval.approved_steps)):
            return _blocked("invalid_approval")

        # Always use the validator's detached snapshot. It checks the objective,
        # current contracts, arguments, graph, order and independent digest.
        report = self.validator.validate(plan, objective=objective, expected_sha256=approval.plan_sha256)
        if report["status"] == "blocked":
            return _blocked(report["reason"], **report["detail"])
        if report["status"] not in ("valid", "review_required"):
            return _blocked("unexpected_validation_status")
        denial = _check_reviews(report, approval)
        if denial:
            return denial
        steps = report["plan"]["steps"]
        if supervision is not None:
            reason = supervision.preflight(deepcopy(steps))
            if reason:
                return _blocked(reason)
        policy = approval.recovery
        if policy is not None:
            # A legacy executor or supervisor cannot silently accept a retry grant.
            if not isinstance(supervision, RecoverySupervision):
                return _blocked("recovery_unavailable")
            allowed = {s["id"] for s in steps if s["permission"] == "read" and not s["approval_required"]}
            if not set(policy.step_ids) <= allowed or supervision.enable_recovery(policy) is not True:
                return _blocked("invalid_recovery_scope")
        run_id = uuid4().hex
        try:
            if self.prepare:
                self.prepare()
            if self.log_dir.resolve() != self.log_dir.absolute():
                return _blocked("unsafe_log_directory")
            self.log_dir.mkdir(parents=True, exist_ok=True)
            path = self.log_dir / f"execution_{run_id}.jsonl"
            stream = path.open("x", encoding="utf-8")
        except (OSError, RuntimeError):
            return _blocked("workspace_unavailable")

        records = [{"step_id": s["id"], "capability": s["capability"], "status": "skipped"}
                   for s in steps]
        result = {"schema_version": 1, "run_id": run_id, "plan_sha256": report["plan_sha256"],
                  "status": "succeeded", "execution_authorized": True, "steps": records}
        try:
            with stream:
                _event(stream, "run_started", run_id=run_id, plan_sha256=report["plan_sha256"],
                       approved_steps=approval.approved_steps,
                       dependencies_reviewed=approval.dependencies_reviewed, step_count=len(steps))
                if policy is not None:
                    _event(stream, "recovery_enabled", step_ids=policy.step_ids,
                           max_retries=policy.max_retries)
                self._dispatch(report["plan"], records, result, stream, approval, supervision)
                _event(stream, "run_finished", status=result["status"],
                       skipped=[r["step_id"] for r in records if r["status"] == "skipped"])
        except OSError:
            # Earlier effects may already exist. Never repeat an uncertain call.
            if all(r["status"] == "skipped" for r in records):
                return _blocked("journal_unavailable", run_id=run_id)
            result.update(status="failed", reason="journal_failure")
        return result

    def _invoke(self, step, allowed, supervision):
        name = step["capability"]
        try:
            outcome = self.validator.registry.invoke(name, deepcopy(step["arguments"]), approved=allowed)
            if supervision is not None:
                # Older handlers may reuse a response object across calls.
                # Freeze the observation before releasing a dependent step.
                outcome = deepcopy(outcome)
            if (not isinstance(outcome, dict) or outcome.get("tool") != name
                    or outcome.get("status") not in ("ok", "tool_failed")
                    or (outcome["status"] == "ok" and not isinstance(outcome.get("result"), dict))
                    or (outcome["status"] == "tool_failed" and not isinstance(outcome.get("failure_code"), str))):
                raise ValueError("Invalid registry response")
        except Exception as exc:
            outcome = {"schema_version": 1, "status": "tool_failed", "tool": name,
                       "failure_code": "DISPATCH_FAILED", "failure_id": str(uuid4()),
                       "error": "Capability dispatch or response validation failed",
                       "stage": "dispatch", "category": "CAPABILITY", "retryable": False,
                       "recovery_candidates": [],
                       "evidence": {"exception_type": type(exc).__name__}}
        return outcome

    def _retry_gate(self, plan, index, approval, supervision, outcome, retries, stream):
        """Return a stop reason or pass all gates for exactly one extra read."""
        policy = approval.recovery
        sid = plan["steps"][index]["id"]
        if policy is None or sid not in policy.step_ids:
            return "tool_failed"
        if supervision.retry_eligible(sid, deepcopy(outcome)) is not True:
            return "tool_failed"
        if retries >= policy.max_retries:
            return "retry_budget_exhausted"

        _event(stream, "retry_scheduled", step_id=sid, retry=retries + 1,
               failure_code="TEMPORARY_EXECUTION")
        reason = supervision.wait_for_retry(retries, len(plan["steps"]) - index - 1)
        if reason:
            return reason
        # Re-run current contracts, path policy, digest and review checks after waiting.
        report = self.validator.validate(plan, objective=plan["objective"],
                                         expected_sha256=approval.plan_sha256)
        if report["status"] not in ("valid", "review_required") or _check_reviews(report, approval):
            return "recovery_revalidation_failed"
        _event(stream, "retry_intent", step_id=sid, retry=retries + 1)
        # Phase 5A's clock and parent artifact checks apply on every dispatch.
        return supervision.before_step(sid)

    def _dispatch(self, plan, records, result, stream, approval, supervision=None):
        steps = plan["steps"]
        completed = set()
        retries = 0
        for index, (step, record) in enumerate(zip(steps, records)):
            sid, name = step["id"], step["capability"]
            if not completed.issuperset(step["depends_on"]):
                result.update(status="failed", reason="dependency_not_satisfied", failed_step_id=sid)
                return
            if supervision is not None:
                reason = supervision.before_step(sid)
                if reason:
                    result.update(status="failed", reason=reason, stopped_before_step_id=sid)
                    _event(stream, "step_withheld", step_id=sid, reason=reason)
                    return
            _event(stream, "step_started", step_id=sid, capability=name, permission=step["permission"])
            allowed = (name,) if sid in approval.approved_steps else ()
            outcome = self._invoke(step, allowed, supervision)
            while outcome["status"] == "tool_failed":
                # Retain the evidence even if writing a subsequent journal event fails.
                record.update(status="failed", outcome=outcome)
                reason = self._retry_gate(plan, index, approval, supervision, outcome, retries, stream)
                if reason is None:
                    retries += 1
                    record.setdefault("prior_failures", []).append(outcome)
                    outcome = self._invoke(step, (), supervision)
                    continue
                result.update(status="failed", reason=reason, failed_step_id=sid)
                code = outcome.get("failure_code")
                if type(code) is not str or not re.fullmatch("[A-Z][A-Z0-9_]{0,79}", code):
                    code = "TOOL_FAILED"
                if reason != "tool_failed":
                    _event(stream, "retry_stopped", step_id=sid, reason=reason)
                _event(stream, "step_failed", step_id=sid, failure_code=code)
                return
            if supervision is not None:
                # A tool may have produced a real side effect even if its result
                # fails verification. Retain both pieces of evidence separately.
                try:
                    verdict = supervision.verify(sid, outcome["result"])
                    if (type(verdict) is not dict or verdict.get("status") not in ("passed", "failed")
                            or type(verdict.get("code")) is not str
                            or not re.fullmatch("[a-z][a-z0-9_]{0,79}", verdict["code"])):
                        raise ValueError("Invalid verifier verdict")
                except Exception:
                    verdict = {"status": "failed", "code": "verifier_error"}
                record["verification"] = verdict
                if verdict["status"] != "passed":
                    record.update(status="failed", outcome=outcome)
                    result.update(status="failed", reason="verification_failed", failed_step_id=sid)
                    _event(stream, "verification_failed", step_id=sid, code=verdict["code"])
                    return
            record.update(status="succeeded", outcome=outcome)
            if supervision is not None:
                _event(stream, "step_verified", step_id=sid, code=verdict["code"])
            completed.add(sid)
            _event(stream, "step_succeeded", step_id=sid)
