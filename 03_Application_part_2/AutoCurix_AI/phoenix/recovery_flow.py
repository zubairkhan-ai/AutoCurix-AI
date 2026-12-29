"""6G. Opt-in, bounded recovery with a fresh decision for every revised workflow."""
from copy import deepcopy
from dataclasses import replace
from threading import Lock

from .controlled_recovery import RecoveryPolicy
from .coordination import RunBudget
from .domains import _repairs
from .execution import ExecutionApproval
from .recovery_audit import Proof, audit, check_revision, replay
from .recovery_ranking import Observations, dataset_pin, rank
from .reviewed_repair import (RepairSession, _ReadGuard, _Stop, _blocked, _digest,
                              _remaining, _require, _revise, _validate)


class _Guard(_ReadGuard):
    """Also observe dataset identities at authorized read boundaries."""

    def __init__(self, config, service, budget, kept):
        super().__init__(service, budget, kept)
        self.config = config
        self.observed = {}

    def before_step(self, sid):
        reason = super().before_step(sid)
        if reason:
            return reason
        try:
            self.observed[sid] = dataset_pin(self.config, self.steps[sid])
        except (OSError, ValueError, RuntimeError):
            # An unavailable fingerprint disables a tabular proposal. Hand the
            # actual read to its existing adapter for normal error classification.
            self.observed[sid] = None
        if self.expired():
            return "time_budget_exhausted"

    def verify(self, sid, payload):
        verdict = super().verify(sid, payload)
        pin = self.observed.get(sid)
        if pin is not None and not pin.unchanged():
            return {"status": "failed", "code": "input_changed"}
        return verdict


class _Segment(RepairSession):
    """Use the 6A inspection and proposal gates on a just-dispatched private run."""

    def __init__(self, service, plan, state, result):
        super().__init__(service, _repairs())
        self._started = True
        self._start, self._budget = state.start, state.budget
        self._initial, self._plan = result, plan
        try:
            self._offer = self._inspect()
        except _Stop as stop:
            self._offer = _blocked(str(stop))
        result["repair"] = deepcopy(self._offer)


class RecoveryFlow:
    """Single workflow. Only start and resume can dispatch. No serialized checkpoint API."""

    def __init__(self, config, *, budget=RunBudget(), max_replans=1, use_memory=False):
        if type(max_replans) is not int or not 0 <= max_replans <= 3:
            raise ValueError("Expected 0 to 3 reviewed replans")
        if type(budget) is not RunBudget or type(use_memory) is not bool:
            raise ValueError("Invalid budget or memory switch")
        self._config = replace(config, workspace=config.workspace.absolute())
        self._observations = Observations(self._config, budget=budget, use_memory=use_memory)
        self.service = self._observations.service
        self._lock = Lock()
        self._budget = budget
        self._limit = max_replans
        self._start = self._pending = None
        self._runs, self._proofs, self._changes, self._pins = [], [], [], []
        self._corrected = {}
        self._rankings = []
        self._approved = []
        self._retry_ids = ()
        self._max_retries = 0

    def _used(self, field):
        return sum(r["budget"][field] for r in self._runs)

    def _available(self):
        elapsed = self.service.clock() - self._start
        _require(0 <= elapsed < self._budget.max_seconds, "time_budget_exhausted")
        return RunBudget(self._budget.max_calls - self._used("calls_used"),
                         self._budget.max_seconds - elapsed)

    def _result(self, status, reason, **extra):
        # Never let a detached report mutate the session or authorize later calls.
        return deepcopy(dict(schema_version=1, status=status, reason=reason, execution_authorized=False,
                             verified=status == "verified", rankings=self._rankings,
                             calls=self._used("calls_used"), retries=self._used("retries_used"),
                             replans=len(self._changes), runs=self._runs, **extra))

    def evidence(self):
        """Detached timeline of executed segments. Only the final audit verifies the workflow."""
        with self._lock:
            return self._observations.snapshot()

    def start(self, plan, *, objective, approval=None):
        with self._lock:
            if self._start is not None:
                return _blocked("session_already_started")
            self._start = self.service.clock()
            report = self.service.executor.validator.validate(plan, objective=objective)
            if report["status"] == "blocked":
                return _blocked(report["reason"])
            self._original = self._full = report["plan"]
            if type(approval) is ExecutionApproval and type(approval.recovery) is RecoveryPolicy:
                self._retry_ids = approval.recovery.step_ids
                self._max_retries = approval.recovery.max_retries
            return self._guarded(self._run, self._full, approval)

    def _guarded(self, operation, *args):
        try:
            return operation(*args)
        except _Stop as stop:
            self._pending = None
            return self._result("stopped", str(stop))
        except (ValueError, KeyError, IndexError, TypeError, OSError, RuntimeError, OverflowError):
            self._pending = None
            return self._result("stopped", "recovery_evidence_unavailable")

    def _run(self, plan, approval):
        service = self.service
        state = _Guard(self._config, service, self._available(), self._pins)
        if service.memory is not None and not self._changes:
            # Use the existing retry advisor. Successful observations are
            # committed only after the whole-workflow verification barrier.
            memory = service.memory.session(None)
            state.memory = memory
        else:
            memory = None
        raw = service.executor.execute(plan, objective=plan["objective"], approval=approval,
                                       supervision=state)
        state.memory = None
        result = state.finish(raw, plan["objective"], approval)
        self._runs.append(result)
        if result["status"] == "blocked":
            return self._result("blocked", result["reason"])
        if memory is not None and not result["verified"]:
            result["memory"] = memory.finish(result, state.steps, service.recovery)
        if result.get("reason") != "tool_failed":
            self._observations.record("execution", result, plan)
        self._available()
        for step, row in zip(plan["steps"], result["steps"], strict=True):
            if row["status"] != "succeeded":
                break
            self._proofs.append(Proof(step, row, result["run_id"]))
            pin = state.observed.get(step["id"])
            if pin is not None and pin not in self._pins:
                self._pins.append(pin)
        if result["verified"]:
            return self._finish(memory)
        if result.get("reason") != "tool_failed":
            return self._result("stopped", result.get("reason", "execution_failed"))
        segment = _Segment(service, plan, state, result)
        self._observations.record("execution", result, plan)
        if len(self._changes) >= self._limit:
            return self._result("stopped", "replan_limit")
        if segment._offer.get("reason") == "unsupported_task_layout":
            return self._result("stopped", "unsupported_task_layout")
        index = len(self._proofs)
        sid = self._full["steps"][index]["id"]
        _require(sid not in self._corrected, "repeated_failure")
        pin = state.observed.get(result["failed_step_id"])
        ranking, proposed, binding = rank(self._observations, segment, self._config, pin)
        self._rankings.append(ranking)
        if proposed is None:
            return self._result("stopped", ranking["reason"])
        return self._offer(index, proposed, ranking, binding)

    def _offer(self, index, proposed, ranking, binding):
        service = self.service
        validator = service.executor.validator
        change = dict(proposed["change"], step_id=self._full["steps"][index]["id"])
        revised = _validate(validator, _revise(self._full, index, change["field"], change["new"]))
        full = revised["plan"]
        suffix = _validate(validator, _remaining(full, index, validator), proposed["remaining_plan_sha256"])
        remaining = suffix["plan"]
        _require(all(service.recovery.supports(s) for s in remaining["steps"]), "unsafe_suffix")
        _, kept = replay(service, full, self._proofs, self._corrected, prefix=True)
        for artifact in kept + ([binding] if binding else []):
            if artifact not in self._pins:
                self._pins.append(artifact)
        _require(all(p.unchanged() for p in self._pins), "artifact_changed")
        budget = self._available()
        _require(budget.max_calls >= len(remaining["steps"]), "call_budget_exceeded")
        mapping = {old["id"]: new["id"]
                   for old, new in zip(full["steps"][index:], remaining["steps"], strict=True)}
        retry = [mapping[sid] for sid in self._retry_ids if sid in mapping]
        extra = min(self._max_retries - self._used("retries_used"), budget.max_calls - len(mapping))
        # The reviewer approves the exact renumbered suffix, budgets, source
        # bindings and evidence. Neither original nor legacy approval is reused.
        review = dict(schema_version=1, execution_authorized=False, index=index,
                      original_plan_sha256=self._runs[0]["plan_sha256"],
                      failed_run=self._runs[-1]["run_id"], failure_code=ranking["code"],
                      change=change, revised_plan=full, revised_plan_sha256=revised["plan_sha256"],
                      remaining_plan=remaining, remaining_plan_sha256=suffix["plan_sha256"],
                      step_mapping=mapping, reused=[s["id"] for s in full["steps"][:index]],
                      expected_proof=ranking["proof"], option=ranking["option"],
                      protected_sha256=[p.sha256 for p in self._pins],
                      input_sha256=binding.sha256 if binding else None,
                      retry_steps=retry if extra else [], max_retries=extra if retry else 0,
                      remaining_calls=budget.max_calls, total_seconds_limit=self._budget.max_seconds,
                      revision_number=len(self._changes)+1, max_replans=self._limit)
        self._available()
        self._pending = review, _digest(review)
        return self._result("review_required", "separate_approval_required", review=review,
                            review_sha256=self._pending[1])

    def resume(self, *, reviewed_sha256=None):
        with self._lock:
            if self._pending is None:
                return _blocked("no_pending_review")
            review, expected = self._pending
            if type(reviewed_sha256) is not str or reviewed_sha256 != expected:
                return _blocked("revision_approval_required")
            self._pending = None
            return self._guarded(self._continue, review, expected)

    def _continue(self, review, expected):
        _require(_digest(review) == expected, "review_changed")
        index = review["index"]
        self._available()
        _require(all(a.unchanged() for a in self._pins), "artifact_changed")
        full = check_revision(self.service, self._full, index, review)
        replay(self.service, full, self._proofs, self._corrected, prefix=True)
        validator = self.service.executor.validator
        suffix = _remaining(full, index, validator)
        _validate(validator, suffix, review["remaining_plan_sha256"])
        _require(all(self.service.recovery.supports(s) for s in suffix["steps"]), "unsafe_suffix")
        _require(self._available().max_calls == review["remaining_calls"], "budget_changed")
        retries = review["max_retries"]
        policy = RecoveryPolicy(tuple(review["retry_steps"]), retries) if retries else None
        approval = ExecutionApproval(review["remaining_plan_sha256"],
                                     dependencies_reviewed=suffix["dependency_review_required"],
                                     recovery=policy)
        self._changes.append(deepcopy(review))
        self._approved.append(expected)
        self._full = full
        self._corrected[full["steps"][index]["id"]] = (review["expected_proof"], review["input_sha256"])
        return self._run(suffix, approval)

    def _finish(self, memory):
        _require([_digest(r) for r in self._changes] == self._approved, "review_changed")
        proof = audit(self.service, self._original, self._changes, self._proofs, self._corrected,
                      self._pins, self._runs, self._budget.max_calls, self._max_retries)
        self._available()
        final = self._runs[-1]
        if self.service.memory is not None:
            if len(self._changes) == 1 and proof["retries"] == 0:
                memory = self.service.memory.session(self._runs[0]["run_id"])
            if memory is not None:
                steps = {s["id"]: s for s in self._full["steps"]}
                final["memory"] = memory.finish(final, steps, self.service.recovery)
        return self._result("verified", "recovered" if self._changes or proof["retries"]
                            else "already_valid", audit=proof)


def main(argv=None):
    """Review one saved plan, then explicitly approve or decline each proposed change."""
    import json
    from .config import Config
    from .domains import _preview
    from .execution_demo import execution_parser
    from .evidence import open_report
    from pathlib import Path

    parser = execution_parser(main.__doc__)
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--max-replans", type=int, choices=range(4), default=1)
    parser.add_argument("--retry-step", action="append", default=[])
    parser.add_argument("--max-retries", type=int, choices=(1, 2, 3))
    parser.add_argument("--report", type=Path, help="New redacted JSON report outside the workspace")
    args = parser.parse_args(argv)
    if not (args.execute and args.plan_file and args.expected_sha256):
        parser.error("Use phoenix.domains for previews. Supply --execute, --plan-file and --expected-sha256")
    if args.max_retries and not args.retry_step:
        parser.error("--max-retries requires a reviewed --retry-step")
    config = Config.from_env()
    try:
        budget = RunBudget(args.max_calls, args.max_seconds)
        policy = RecoveryPolicy(tuple(args.retry_step), args.max_retries or 1) if args.retry_step else None
        flow = RecoveryFlow(config, budget=budget, max_replans=args.max_replans, use_memory=args.memory)
    except ValueError as exc:
        parser.error(str(exc))
    report = _preview(args, config, flow.service)
    if report["status"] == "blocked":
        print(json.dumps(report))
        return 1
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step),
                                 args.review_dependencies, policy)
    try:
        stream = open_report(args.report, config.workspace, reserved=(args.plan_file,)) if args.report else None
    except (OSError, ValueError, RuntimeError):
        parser.error("Choose a new .json report outside the workspace")
    try:
        result = flow.start(report["plan"], objective=args.request, approval=approval)
        while result["status"] == "review_required":
            print(json.dumps({k: result[k] for k in ("rankings", "review", "review_sha256")}, indent=2))
            try:
                token = input("Approve this exact revision with review_sha256 or press Enter to stop > ").strip()
            except (EOFError, KeyboardInterrupt):
                token = ""
            if token != result["review_sha256"]:
                result.update(status="stopped", reason="approval_declined")
                break
            result = flow.resume(reviewed_sha256=token)
        print(json.dumps({k: v for k, v in result.items() if k not in ("review", "review_sha256")},
                         allow_nan=False, indent=2))
        if stream:
            summary = {k: result[k] for k in ("schema_version", "status", "reason", "verified",
                       "execution_authorized", "rankings", "calls", "retries", "replans", "audit") if k in result}
            summary["evidence"] = flow.evidence()
            try:
                json.dump(summary, stream, indent=2, allow_nan=False)
                stream.flush()
            except (OSError, ValueError):
                parser.exit(3, "Report save failed. Check the run before any repeat.\n")
        return 0 if result["verified"] else 2
    finally:
        if stream:
            stream.close()


if __name__ == "__main__":
    raise SystemExit(main())
