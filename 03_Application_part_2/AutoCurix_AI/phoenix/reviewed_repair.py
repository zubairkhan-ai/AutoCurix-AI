"""One reviewed input correction after a supervised failure, in the same process.

A session owns the initial execution. No JSON report can supply a checkpoint.
The original dispatcher sees a second, independently validated read-only plan.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
import re
from threading import Lock

from .coordination import RunBudget, _RunState
from .dependencies import infer_dependencies
from .execution import ExecutionApproval


@dataclass(frozen=True)
class CorrectionRule:
    """Trusted adapter metadata. The optional evidence key names a list of choices."""
    field: str
    choices_key: str | None = None


class _Stop(Exception):
    pass


def _require(condition, reason):
    if not condition:
        raise _Stop(reason)


def _blocked(reason):
    return {"schema_version": 1, "status": "blocked", "reason": reason,
            "execution_authorized": False, "verified": False, "steps": []}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode("ascii")).hexdigest()


def _validate(validator, plan, expected=None):
    report = validator.validate(plan, objective=plan["objective"], expected_sha256=expected)
    _require(report["status"] in ("valid", "review_required"), report.get("reason", "invalid_plan"))
    _require(all(r["code"] in {"approval_required", "dependency_review"} for r in report["reviews"]),
             "unresolved_review")
    return report


def _revise(plan, index, field, replacement):
    """Replace one unambiguous argument literal in its task and original objective."""
    revised = deepcopy(plan)
    step = revised["steps"][index]
    old = step["arguments"][field]
    _require(type(replacement) is str and replacement == replacement.strip()
             and 0 < len(replacement) <= 1000 and replacement != old, "invalid_correction")
    source = revised["tasks"][index]["source"]
    matches = list(re.finditer(r"(?<!\w)" + re.escape(old) + r"(?!\w)", source))
    _require(len(matches) == 1, "ambiguous_literal")
    start, end = matches[0].span()
    text = source[:start] + replacement + source[end:]
    # Locate the validated span in task order. Never do global replacement.
    objective = revised["objective"]
    cursor = 0
    for task in revised["tasks"][:index + 1]:
        offset = objective.find(task["source"], cursor)
        _require(offset >= 0 and not objective[cursor:offset].strip(), "invalid_source_span")
        cursor = offset + len(task["source"])
    revised["objective"] = objective[:offset] + text + objective[cursor:]
    revised["tasks"][index]["source"] = text
    step["arguments"][field] = replacement
    return revised


def _remaining(plan, index, validator):
    """Build a standalone plan for the remaining reads and preserve their internal edges."""
    if index == 0:
        return deepcopy(plan)
    tasks = deepcopy(plan["tasks"][index:])
    steps = deepcopy(plan["steps"][index:])
    names = {}
    for number, (task, step) in enumerate(zip(tasks, steps, strict=True), 1):
        new_task = f"task_{number}"
        names[step["id"]] = new_task + ":" + step["capability"]
        task["id"] = step["task_id"] = new_task
        step["id"] = names[step["id"]]
        step["depends_on"] = []
    catalog = {c["name"]: c for c in validator.registry.discover()}
    residual = infer_dependencies({
        "schema_version": 1, "status": "planned", "execution_authorized": False,
        "objective": " ".join(t["source"] for t in tasks), "tasks": tasks, "steps": steps,
        "constraints": [], "constraint_review_required": False,
    }, catalog=catalog, roles=validator.roles)
    _require(residual["status"] == "planned", "cannot_rebuild_reads")
    for old, new in zip(plan["steps"][index:], residual["steps"], strict=True):
        expected = {names[s] for s in old["depends_on"] if s in names}
        _require(names[old["id"]] == new["id"] and set(new["depends_on"]) == expected,
                 "changed_dependencies")
    return residual


class _ReadGuard(_RunState):
    """Apply the normal run limits and recheck the reused artifacts at dispatch boundaries."""

    def __init__(self, service, budget, artifacts):
        super().__init__(service.verifier, budget, service.clock, service.recovery,
                         service.diagnosis, service.sleeper)
        self._kept = tuple(artifacts)

    def before_step(self, sid):
        if not all(a.unchanged() for a in self._kept):
            return "artifact_changed"
        return super().before_step(sid)

    def verify(self, sid, payload):
        verdict = super().verify(sid, payload)
        if not all(a.unchanged() for a in self._kept):
            return {"status": "failed", "code": "artifact_changed"}
        if self.expired():
            return {"status": "failed", "code": "time_budget_exhausted"}
        return verdict


class RepairSession:
    """Start once, inspect a failed run, preview one change, approve it separately."""

    def __init__(self, coordinator, rules):
        self._service = coordinator
        self._rules = dict(rules)
        self._lock = Lock()
        self._started = False
        self._consumed = False
        self._offer = None
        self._candidate = None

    def start(self, plan, *, objective, approval=None):
        with self._lock:
            if self._started:
                return _blocked("session_already_started")
            self._started = True
            self._start = self._service.clock()
            self._budget = self._service.budget
            report = self._service.executor.validator.validate(plan, objective=objective)
            if report["status"] == "blocked":
                return _blocked(report["reason"])
            self._plan = report["plan"]
            result = self._service.execute(self._plan, objective=objective, approval=approval)
            if result.get("reason") != "tool_failed":
                return result
            self._initial = result
            try:
                self._offer = self._inspect()
            except _Stop as stop:
                self._offer = _blocked(str(stop))
            return {**deepcopy(result), "repair": deepcopy(self._offer)}

    def _remaining_budget(self):
        calls = self._budget.max_calls - self._initial["budget"]["calls_used"]
        seconds = self._budget.max_seconds - (self._service.clock() - self._start)
        _require(calls >= len(self._plan["steps"]) - self._index, "call_budget_exceeded")
        _require(0 < seconds <= self._budget.max_seconds, "time_budget_exhausted")
        return RunBudget(calls, seconds)

    def _inspect(self):
        result, plan = self._initial, self._plan
        steps = plan["steps"]
        _require(result["execution_authorized"] is True and result["status"] == "failed",
                 "no_execution_evidence")
        _require([s["task_id"] for s in steps] == [t["id"] for t in plan["tasks"]],
                 "unsupported_task_layout")
        self._index = next(i for i, s in enumerate(steps) if s["id"] == result["failed_step_id"])
        step = steps[self._index]
        failure = result["steps"][self._index]["outcome"]
        _require(failure.get("retryable") is False and failure["tool"] == step["capability"]
                 and failure["status"] == "tool_failed", "ineligible_failure")
        rule = self._rules.get((step["domain"], failure["failure_code"], result["route"]))
        _require(isinstance(rule, CorrectionRule) and type(step["arguments"].get(rule.field)) is str,
                 "no_registered_correction")
        # Validated clarification evidence may describe a different field
        # (e.g. an artifact binding). Keep it intact on the revised workflow.
        fields = plan.get("clarification_evidence", {}).get("corrected_fields", {})
        _require(rule.field not in fields.get(step["capability"], ()), "conflicting_field_evidence")
        _require(all(self._service.recovery.supports(s) for s in steps[self._index:]),
                 "remaining_steps_not_repeatable_reads")
        _require(all(s["status"] == "skipped" for s in result["steps"][self._index + 1:]),
                 "unexpected_step_history")
        self._remaining_budget()
        self._recheck()
        offer = {"status": "correction_required", "execution_authorized": False,
                 "step_id": step["id"], "field": rule.field, "current": step["arguments"][rule.field],
                 "failure_code": failure["failure_code"], "action": result["route"]}
        if rule.choices_key is not None:
            choices = failure.get("evidence", {}).get(rule.choices_key)
            _require(type(choices) is list and 0 < len(choices) <= 256
                     and all(type(x) is str and 0 < len(x) <= 1000 for x in choices)
                     and len(set(choices)) == len(choices), "ambiguous_correction_choices")
            offer["choices"] = list(choices)
        return offer

    def _recheck(self):
        """Re-verify original producer outcomes against current inputs and actual files."""
        service = self._service
        _validate(service.executor.validator, self._plan, self._initial["plan_sha256"])
        kept = []
        for step, record in zip(self._plan["steps"][:self._index],
                                self._initial["steps"][:self._index], strict=True):
            _require(record["status"] == "succeeded" and record["step_id"] == step["id"]
                     and record.get("verification", {}).get("status") == "passed"
                     and "sha256" in record["verification"], "no_reusable_artifact")
            verdict, artifact = service.verifier.verify(step, record["outcome"]["result"])
            _require(artifact is not None and verdict == record["verification"]
                     and artifact.unchanged(), "artifact_changed")
            kept.append(artifact)
        return kept

    def propose(self, replacement):
        with self._lock:
            self._candidate = None
            if self._consumed or not self._offer or self._offer["status"] != "correction_required":
                return _blocked("no_pending_correction")
            try:
                self._remaining_budget()
                self._recheck()
                field = self._offer["field"]
                if "choices" in self._offer:
                    _require(type(replacement) is str and replacement in self._offer["choices"],
                             "unknown_correction_choice")
                revised = _revise(self._plan, self._index, field, replacement)
                validator = self._service.executor.validator
                full = _validate(validator, revised)
                suffix = _validate(validator, _remaining(full["plan"], self._index, validator))
                preview = {
                    "schema_version": 1, "status": "review_required", "execution_authorized": False,
                    "original_run_id": self._initial["run_id"],
                    "original_plan_sha256": self._initial["plan_sha256"],
                    "change": {"step_id": self._offer["step_id"], "field": field,
                               "old": self._offer["current"], "new": replacement},
                    "reused": [{"step_id": r["step_id"], "sha256": r["verification"]["sha256"]}
                               for r in self._initial["steps"][:self._index]],
                    "revised_plan": full["plan"], "revised_plan_sha256": full["plan_sha256"],
                    "remaining_plan": suffix["plan"], "remaining_plan_sha256": suffix["plan_sha256"],
                    "remaining_calls": self._remaining_budget().max_calls,
                }
                preview["repair_sha256"] = _digest(preview)
                self._candidate = preview
                return deepcopy(preview)
            except _Stop as stop:
                return _blocked(str(stop))

    def resume(self, *, reviewed_sha256=None):
        """The operator approves the exact revision and its remaining reads once."""
        with self._lock:
            candidate = self._candidate
            if self._consumed or candidate is None:
                return _blocked("no_pending_preview")
            if type(reviewed_sha256) is not str or reviewed_sha256 != candidate["repair_sha256"]:
                return _blocked("repair_approval_required")
            self._consumed = True
            service = self._service
            try:
                self._remaining_budget()
                kept = self._recheck()
                full = _validate(service.executor.validator, candidate["revised_plan"],
                                 candidate["revised_plan_sha256"])
                remaining = _remaining(full["plan"], self._index, service.executor.validator)
                _validate(service.executor.validator, remaining, candidate["remaining_plan_sha256"])
                _require(all(service.recovery.supports(s) for s in remaining["steps"]),
                         "remaining_steps_not_repeatable_reads")
                state = _ReadGuard(service, self._remaining_budget(), kept)
            except _Stop as stop:
                return _blocked(str(stop))
            # No write grant or retry policy is carried over to the new execution.
            approval = ExecutionApproval(candidate["remaining_plan_sha256"],
                                         dependencies_reviewed=remaining["dependency_review_required"])
            objective = remaining["objective"]
            raw = service.executor.execute(remaining, objective=objective, approval=approval,
                                           supervision=state)
            result = state.finish(raw, objective, approval)
            result["repair"] = {
                "status": "verified_correction" if result["verified"] else "stopped",
                "original_run_id": self._initial["run_id"], "repair_sha256": reviewed_sha256,
                "revised_plan_sha256": full["plan_sha256"], "reused": deepcopy(candidate["reused"]),
                "total_calls": self._initial["budget"]["calls_used"] + result["budget"]["calls_used"],
                "max_calls": self._budget.max_calls,
                "original_step_ids": [s["id"] for s in full["plan"]["steps"][self._index:]],
            }
            if result["verified"] and service.memory is not None:
                # 5C compares the complete corrected workflow, including reused steps.
                steps = {s["id"]: s for s in full["plan"]["steps"]}
                memory = service.memory.session(self._initial["run_id"])
                result["memory"] = memory.finish(result, steps, service.recovery)
            return result
