"""Coordinate a reviewed plan without granting new execution rights."""
from dataclasses import dataclass
import math
import re
from time import monotonic, sleep

from .controlled_recovery import RecoveryAgent
from .diagnosis import DiagnosisAgent
from .execution import ExecutionEngine
from .verification import VerifierAgent


@dataclass(frozen=True)
class RunBudget:
    """Limits top-level dispatches and elapsed execution time at step boundaries."""
    max_calls: int = 12
    max_seconds: float = 300

    def __post_init__(self):
        if type(self.max_calls) is not int or not 0 <= self.max_calls <= 48:
            raise ValueError("Expected 0 to 48 dispatches")
        if (type(self.max_seconds) not in (int, float)
                or not 0 <= self.max_seconds <= 86400 or not math.isfinite(self.max_seconds)):
            raise ValueError("Expected a finite duration of 0 to 86400 seconds")


class _RunState:
    """One per request. Phase 4D owns dispatch and the authoritative step records."""

    def __init__(self, verifier, budget, clock, recovery, diagnosis, sleeper, memory=None):
        self.memory = memory
        self.pending = None
        self.recovery = recovery
        self.diagnosis = diagnosis
        self.sleeper = sleeper
        self.policy = None
        self.verifier = verifier
        self.budget = budget
        self.clock = clock
        self.start = clock()
        self.steps = {}
        self.artifacts = {}
        self.unchecked = []
        self.calls = 0

    def expired(self):
        return self.clock() - self.start >= self.budget.max_seconds

    def preflight(self, steps):
        # Called only after the engine revalidates the plan and all approvals.
        self.steps = {s["id"]: s for s in steps}
        if len(steps) > self.budget.max_calls:
            return "call_budget_exceeded"
        if self.expired():
            return "time_budget_exhausted"
        self.unchecked = [s["id"] for s in steps if not self.verifier.supports(s)]
        if self.unchecked:
            return "unknown_verifier"
        return None

    def enable_recovery(self, policy):
        if not all(self.recovery.supports(self.steps[sid]) for sid in policy.step_ids):
            return False
        self.policy = policy
        return True

    def retry_eligible(self, sid, outcome):
        step = self.steps[sid]
        eligible = (self.recovery.eligible(step, outcome)
                    and self.diagnosis.tool_finding(step, outcome).action == "review_retry")
        if eligible and self.memory is not None:
            self.pending = step, outcome
        return eligible

    def wait_for_retry(self, retries, remaining):
        # Reserve a first attempt for each subsequent step. A retry must not
        # turn a feasible plan into a guaranteed partial execution.
        if self.calls + 1 + remaining > self.budget.max_calls:
            return "call_budget_exceeded"
        delay = self.recovery.delay(retries)
        if self.memory is not None and retries == 0 and self.pending is not None:
            # Advice can only select a bounded wait after the engine authorizes a retry.
            # Recheck elapsed time after the lookup. Prefer the original wait on tight budgets.
            if self.memory.propose(*self.pending):
                longer = self.recovery.delay(1)
                if self.clock() - self.start + longer < self.budget.max_seconds:
                    delay = longer
            self.memory.selected(delay)
        if self.clock() - self.start + delay >= self.budget.max_seconds:
            return "time_budget_exhausted"
        try:
            self.sleeper(delay)
        except Exception:
            return "retry_wait_failed"
        return "time_budget_exhausted" if self.expired() else None

    def before_step(self, sid):
        if self.calls >= self.budget.max_calls:
            return "call_budget_exceeded"
        if self.expired():
            return "time_budget_exhausted"
        for parent in self.steps[sid]["depends_on"]:
            artifact = self.artifacts.get(parent)
            if artifact is not None and not artifact.unchanged():
                return "artifact_changed"
        if self.expired():
            return "time_budget_exhausted"
        self.calls += 1
        return None

    def verify(self, sid, payload):
        verdict, artifact = self.verifier.verify(self.steps[sid], payload)
        if verdict["status"] == "passed":
            if artifact is not None:
                self.artifacts[sid] = artifact
            if self.expired():
                return {**verdict, "status": "failed", "code": "time_budget_exhausted",
                        "outcome_check": verdict["code"]}
        return verdict

    def finish(self, result, objective, approval):
        """Augment the engine's records without duplicating outcomes or raw arguments."""
        attempts = retries = 0
        for index, record in enumerate(result["steps"]):
            sid = record["step_id"]
            step = self.steps[sid]
            previous = len(record.get("prior_failures", ()))
            attempted = int("outcome" in record) + previous
            attempts += attempted
            retries += previous
            record.update(task_id=step["task_id"], domain=step["domain"],
                          permission=step["permission"], depends_on=step["depends_on"],
                          attempts=attempted, evidence_refs=[
                              f"#/steps/{index}/{field}" for field in ("prior_failures", "outcome", "verification")
                              if field in record])
        result["budget"] = {"max_calls": self.budget.max_calls, "calls_used": attempts,
                            "max_seconds": self.budget.max_seconds,
                            "elapsed_seconds": round(self.clock() - self.start, 6),
                            "max_retries": self.policy.max_retries if self.policy else 0,
                            "retries_used": retries}
        if self.steps:
            result.update(objective=objective, plan_sha256=approval.plan_sha256,
                          approval_scope={"approved_steps": list(approval.approved_steps),
                                          "dependencies_reviewed": approval.dependencies_reviewed})
        if self.unchecked:
            result["detail"]["step_ids"] = self.unchecked
        verified = bool(self.steps) and len(result["steps"]) == len(self.steps) and all(
            r["status"] == "succeeded" and r.get("verification", {}).get("status") == "passed"
            for r in result["steps"])
        if result["status"] == "succeeded" and not verified:
            result.update(status="failed", reason="incomplete_verification")
        result["verified"] = result["status"] == "succeeded"
        if result["status"] == "succeeded":
            result.update(route="complete", diagnosis=None)
        else:
            report = self.diagnosis.diagnose(result, self.steps)
            result.update(route=report["next_action"], diagnosis=report)
        if self.policy:
            result["approval_scope"]["retry_steps"] = list(self.policy.step_ids)
            recovered = [r["step_id"] for r in result["steps"] if r.get("prior_failures")
                         and r.get("verification", {}).get("status") == "passed"]
            result["recovery"] = {
                "status": ("escalated" if not result["verified"] else
                           "recovered" if recovered else "not_needed"),
                "recovered_steps": recovered,
                "next_action": result["route"],
            }
        if self.memory is not None and result.get("execution_authorized") is True:
            result["memory"] = self.memory.finish(result, self.steps, self.recovery)
        return result


class Coordinator:
    """Supervise an exact plan with a fresh shared state for every invocation."""

    def __init__(self, executor: ExecutionEngine, verifier: VerifierAgent,
                 diagnosis: DiagnosisAgent, *, budget=RunBudget(), clock=monotonic,
                 repeatable_reads=(), sleeper=sleep, memory=None):
        self.memory = memory
        self.recovery = RecoveryAgent(repeatable_reads)
        self.sleeper = sleeper
        self.executor = executor
        self.verifier = verifier
        self.diagnosis = diagnosis
        self.budget = budget
        self.clock = clock

    def execute(self, plan, *, objective, approval=None, resolves=None):
        if resolves is not None and (self.memory is None or type(resolves) is not str
                                     or not re.fullmatch("[0-9a-f]{32}", resolves)):
            raise ValueError("A correction link requires memory and a valid prior run ID")
        session = self.memory.session(resolves) if self.memory is not None else None
        state = _RunState(self.verifier, self.budget, self.clock, self.recovery,
                          self.diagnosis, self.sleeper, session)
        result = self.executor.execute(plan, objective=objective, approval=approval, supervision=state)
        return state.finish(result, objective, approval)
