"""Learn from completed supervisor observations, never from model suggestions."""
import hashlib
import json
import re

from .experience_store import ExperienceStore
from .verification import key


_CONDITIONS = ("resource_busy", "read_timeout", "sharing_violation")
_TRIALS = ("early", "late", "adapted", "other", "exhausted")
_WINDOW = 4


def _digest(*parts):
    data = json.dumps(parts, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def _signature(step, *parts):
    return _digest(key(step), step["contract_hash"], *parts)


def _condition(outcome):
    evidence = outcome["evidence"]
    if "io_condition" not in evidence:
        return "generic"
    value = evidence["io_condition"]
    return value if type(value) is str and value in _CONDITIONS else None


def _proof(run, steps, step, field):
    # Compare a caller-linked, corrected call without retaining argument values.
    args = dict(step["arguments"])
    value = args.pop(field)
    # Bind the ordered, validated workflow, including dependencies and other steps.
    # Prose and the reviewed digest may change when a user corrects the value.
    snapshot = [{**s, "arguments": args} if s["id"] == step["id"] else s
                for s in steps.values()]
    context = _digest(run, step["id"], field, snapshot)
    return field, context, _digest(run, value)


def _timing(history):
    """A longer first wait is a bounded hypothesis, not an inferred permission."""
    if any(entry not in _TRIALS for entry in history):
        raise ValueError("Invalid timing history")
    late = history.count("late")
    adapted = history.count("adapted")
    exhausted = history.count("exhausted")
    # Require recent independent evidence under the original schedule. When all
    # such samples age out we measure the default again to avoid self-reinforcement.
    if exhausted >= 3:
        reason = "persistent_failure"
    elif late and late + adapted >= 3:
        reason = "late_recoveries"
    elif len(history) < 3:
        reason = "insufficient_history"
    elif adapted and not late:
        reason = "recheck_default"
    else:
        reason = "default"
    return {"prior_runs": len(history), "verified_recoveries": len(history) - exhausted,
            "late_recoveries": late, "adapted_successes": adapted, "exhausted": exhausted,
            "reason": reason}


class RecoveryMemory:
    """Opt-in per-workspace configuration. Trusted adapters name reviewable fields."""

    def __init__(self, directory, *, repair_fields=None):
        self.store = ExperienceStore(directory)
        self.fields = dict(repair_fields or {})
        if any(not isinstance(f, str) or not re.fullmatch("[a-z][a-z0-9_]{0,79}", f)
               for f in self.fields.values()):
            raise ValueError("Expected static review field names")

    def session(self, resolves=None):
        return _Session(self.store, self.fields, resolves)


class _Session:
    """A fresh session per execute. Read before the wait, learn only after finalization."""

    def __init__(self, store, fields, resolves):
        self.store = store
        self.fields = fields
        self.resolves = resolves
        self.report = {"status": "no_observation"}
        self.trial = None

    def propose(self, step, outcome):
        # The executor already admitted this exact repeatable read. Only the
        # first retry in a run has a comparable starting delay across plans.
        try:
            condition = _condition(outcome)
            if condition is None:
                return False
            signature = _signature(step, "TEMPORARY_EXECUTION", condition)
            decision = _timing(self.store.recent(signature, _WINDOW))
            self.trial = (step["id"], signature, condition)
            self.report["timing"] = {**decision, "step_id": step["id"], "condition": condition}
            return decision["reason"] == "late_recoveries"
        except Exception:
            # Optional persistence cannot veto an authorized Phase 5B dispatch.
            self.report["status"] = "unavailable"
            return False

    def selected(self, seconds):
        if self.trial:
            timing = self.report["timing"]
            timing["first_wait_ms"] = round(seconds * 1000)
            timing["adjusted"] = timing["first_wait_ms"] == 400
            if timing["reason"] == "late_recoveries" and not timing["adjusted"]:
                timing["reason"] = "limited_time"

    def _retry_result(self, result, steps, recovery):
        sid, signature, condition = self.trial
        step = steps[sid]
        record = next(r for r in result["steps"] if r["step_id"] == sid)
        failures = list(record.get("prior_failures", ()))
        if not failures:
            return
        if result["verified"]:
            if record["verification"]["status"] != "passed":
                return
            longer = self.report["timing"]["adjusted"]
            if len(failures) == 1:
                outcome = "adapted" if longer else "early"
            elif len(failures) == 2 and not longer:
                outcome = "late"
            else:
                outcome = "other"
        elif (result.get("reason") == "retry_budget_exhausted"
              and result.get("failed_step_id") == sid):
            failures.append(record["outcome"])
            outcome = "exhausted"
        else:
            return
        if any(not recovery.eligible(step, f) or _condition(f) != condition for f in failures):
            return
        if self.store.record(result["run_id"], signature, outcome):
            self.report.update(status="recorded", observation=outcome)

    def _input_failure(self, result, steps):
        sid = result["failed_step_id"]
        step = steps[sid]
        failure = next(r["outcome"] for r in result["steps"] if r["step_id"] == sid)
        route = result["route"]
        code = failure["failure_code"]
        field = self.fields.get((step["domain"], code, route))
        if (not field or step["permission"] != "read" or field not in step["arguments"]
                or failure.get("retryable") is not False):
            return
        signature = _signature(step, code, route, field)
        history = self.store.recent(signature, 32)
        if any(entry not in ("pending", "corrected") for entry in history):
            raise ValueError("Invalid correction history")
        corrected = history.count("corrected")
        self.report["input"] = {"step_id": sid, "prior_failures": len(history),
                                "verified_corrections": corrected}
        if corrected:
            self.report["input"]["suggestion"] = {"action": "review_field", "field": field}
        run = result["run_id"]
        _, context, original = _proof(run, steps, step, field)
        if self.store.record(run, signature, "pending", field=field, context=context, original=original):
            self.report.update(status="recorded", observation="pending")

    def _resolve(self, result, steps):
        self.report["resolution"] = "unmatched"
        if (type(self.resolves) is not str or not re.fullmatch("[0-9a-f]{32}", self.resolves)
                or self.resolves == result["run_id"]):
            return
        proof = self.store.pending(self.resolves)
        if not proof:
            return
        field, context, original = proof
        if not all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v)
                   for v in (context, original)):
            raise ValueError("Invalid correction record")
        for step in steps.values():
            if (step["permission"] != "read" or field not in step["arguments"]
                    or field not in self.fields.values()):
                continue
            _, current, value = _proof(self.resolves, steps, step, field)
            if current == context and value != original:
                if self.store.resolve(self.resolves, proof, result["run_id"]):
                    self.report.update(status="recorded", observation="corrected",
                                       resolution="linked", field=field)
                return

    def finish(self, result, steps, recovery):
        if self.report["status"] == "unavailable":
            return self.report
        try:
            if self.resolves is not None:
                self.report["resolution"] = "mixed_recovery" if result["verified"] else "unverified"
            if result["verified"] and self.resolves is not None and not result["budget"]["retries_used"]:
                self._resolve(result, steps)
            elif result.get("reason") == "tool_failed":
                self._input_failure(result, steps)
            elif self.trial:
                self._retry_result(result, steps, recovery)
        except Exception:
            # A store failure after dispatch must never cause the tool to run again.
            self.report["status"] = "unavailable"
        return self.report
