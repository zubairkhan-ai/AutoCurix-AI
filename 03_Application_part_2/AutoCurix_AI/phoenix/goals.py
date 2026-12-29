"""Bounded, sequential goal coordination. All decisions belong to one in-memory session."""
from copy import deepcopy
from dataclasses import asdict, replace
from graphlib import TopologicalSorter
import re
from secrets import token_hex
from threading import Event, Lock
from time import monotonic

from .adaptive_recovery import AdaptiveFlow
from .autonomy_policy import LIMITS
from .coordination import RunBudget
from .domains import build_coordinator, preview_request
from .execution import ExecutionApproval
from .experience import ExperienceSession
from .recovery_ranking import CHECKS, dataset_pin
from .reviewed_repair import _digest
from .verification import key
from .work_adapters import READS


def _check(condition, reason):
    if not condition:
        raise ValueError(reason)


def _graph(goals):
    _check(type(goals) is list and 1 <= len(goals) <= 12, "invalid_goal_count")
    edges = {}
    for g in goals:
        _check(type(g) is dict and set(g) == {"id", "objective", "after"}, "invalid_goal")
        name, text, parents = g["id"], g["objective"], g["after"]
        _check(type(name) is str and re.fullmatch(r"[a-z][a-z0-9_]{0,31}", name)
               and name not in edges, "invalid_goal_id")
        _check(type(text) is str and text.strip() == text and 0 < len(text) <= 4096, "invalid_objective")
        _check(type(parents) is list and all(type(v) is str for v in parents)
               and len(set(parents)) == len(parents), "invalid_prerequisites")
        edges[name] = tuple(parents)
    _check(all(p in edges for ps in edges.values() for p in ps), "unknown_prerequisite")
    order = list(TopologicalSorter(edges).static_order())
    depth = {}
    for name in reversed(order):
        depth[name] = 1 + max((depth[c] for c in edges if name in edges[c]), default=0)
    # A deeper path is served first. Preserve submission order for equal depths.
    return edges, sorted(edges, key=lambda n: -depth[n])


def _plan(service, g, raw):
    report = service.executor.validator.validate(raw, objective=g["objective"])
    _check(report["status"] in ("valid", "review_required") and
           all(r["code"] == "dependency_review" for r in report["reviews"]), "unresolved_goal")
    plan = report["plan"]
    for step in plan["steps"]:
        _check(key(step) in CHECKS and step["permission"] == "read"
               and not step["approval_required"] and service.verifier.supports(step)
               and service.recovery.supports(step), "unsupported_goal_contract")
    return plan


def _pins(cfg, plan):
    pins = []
    readers = {r.key: r for r in READS}
    for step in plan["steps"]:
        k = key(step)
        if k in readers:
            _, pin = readers[k]._load(cfg.workspace, step["arguments"])
        elif k == ("software_engineering", "check_python_syntax", 1):
            continue
        else:
            pin = dataset_pin(cfg, step)
        _check(pin is not None and pin.path.stat().st_nlink == 1 and pin.unchanged(), "input_unavailable")
        pins.append(pin)
    return pins


def _unchanged(pins):
    try:
        return all(p.path.stat().st_nlink == 1 and p.unchanged() for p in pins)
    except (ValueError, OSError, RuntimeError):
        return False


class _Supervision:
    """Additional vetoes at actual step boundaries. No authority to invoke tools."""

    def __init__(self, base, board):
        self.base, self.board = base, board

    def preflight(self, steps):
        return self.base.preflight(steps)

    def before_step(self, sid):
        reason = self.board._veto() or self.base.before_step(sid)
        if reason:
            return reason
        reason = self.board._veto()
        if not reason:
            self.board._calls += 1
            self.board._event("dispatch", step=sid)
        return reason

    def verify(self, sid, payload):
        return self.base.verify(sid, payload)


class _Executor:
    def __init__(self, engine, board):
        self.engine, self.validator, self.board = engine, engine.validator, board

    def execute(self, plan, *, objective, approval, supervision):
        return self.engine.execute(plan, objective=objective, approval=approval,
                                   supervision=_Supervision(supervision, self.board))


class GoalSession:
    """Preview a list of goals, approve once, then review only exact changes.

    The model can suggest plans. It receives neither the approval tokens nor tool output.
    Dependencies express ordering and proof requirements, never argument substitution.
    """

    def __init__(self, config, goals, *, model=None, plans=None, budget=RunBudget(), preventive=True):
        _check(type(budget) is RunBudget and budget.max_seconds > 0 and type(preventive) is bool,
               "invalid_policy")
        goals = deepcopy(goals)
        self._edges, self._order = _graph(goals)
        _check((plans is None) != (model is None), "choose_one_planner")
        if plans is not None:
            _check(type(plans) is dict and plans.keys() == self._edges.keys(), "invalid_plans")
        self._cfg = replace(config, workspace=config.workspace.absolute())
        service = build_coordinator(self._cfg)
        self._plans = {}
        for g in goals:
            raw = plans[g["id"]] if plans is not None else preview_request(
                service, g["objective"], model).get("plan")
            _check(type(raw) is dict, "planning_blocked")
            self._plans[g["id"]] = _plan(service, g, raw)
        self._needs = any(self._edges.values()) or any(
            p["dependency_review_required"] for p in self._plans.values())
        minimum = sum(len(p["steps"]) for p in self._plans.values())
        _check(minimum <= budget.max_calls, "insufficient_call_budget")
        self._budget, self._preventive = budget, preventive
        self._scope = dict(schema_version=1, nonce=token_hex(24), goals=goals, plans=self._plans,
                           order=self._order, budget=asdict(budget), minimum_calls=minimum,
                           dependencies_review_required=self._needs, preventive=preventive,
                           independent_goals_continue=True, max_replans_per_goal=3,
                           execution_authorized=False)
        self._token = _digest(self._scope)
        self._lock, self._cancel = Lock(), Event()
        self._state, self._active, self._pending = "preview", None, None
        self._calls = 0
        self._pins, self._results, self._events = {}, {}, []
        self._rows = {n: dict(id=n, status="waiting", calls=0, reason=None, proofs=[],
                              domains=[s["domain"] for s in p["steps"]])
                      for n, p in self._plans.items()}

        self._latest = self._report()

    def preview(self):
        return dict(scope=deepcopy(self._scope), approval_sha256=self._token, execution_authorized=False)

    def cancel(self):
        """Cooperative cancellation. A tool already in progress may finish."""
        self._cancel.set()

    def _event(self, event, **details):
        self._events.append(dict(sequence=len(self._events)+1, goal=self._active, event=event,
                                 calls=self._calls, **details))

        self._latest = self._report()

    def _report(self):
        rows = deepcopy(self._rows)
        if self._active:
            rows[self._active]["calls"] = self._calls-self._offset
        return deepcopy(dict(schema_version=1, status=self._state, verified=self._state == "verified",
                             execution_authorized=False, calls=self._calls, goals=list(rows.values()),
                             events=self._events, review=self._pending))

    def progress(self):
        """Last completed transition. No waiting on a running tool or approval."""
        return deepcopy(self._latest)

    def results(self):
        """Sensitive. Kept separate from the value-free progress log."""
        with self._lock:
            return deepcopy(self._results)

    def _envelope(self):
        if self._cancel.is_set():
            return "cancelled"
        if not 0 <= monotonic() - self._start < self._budget.max_seconds:
            return "deadline"
        if _digest(self._scope) != self._token:
            return "scope_changed"
        return None

    def _veto(self):
        return (self._envelope() or ("call_limit" if self._calls >= self._budget.max_calls else None)
                or ("evidence_changed" if not _unchanged(self._pins[self._active]) else None))

    def _invalidate(self):
        for n in self._order:
            row = self._rows[n]
            if row["status"] == "verified" and not _unchanged(self._pins[n]):
                row.update(status="stale", reason="evidence_changed", proofs=[])
                self._event("proof_invalidated", affected=n)

    def _stop(self, reason):
        self._invalidate()
        for row in self._rows.values():
            if row["status"] in ("waiting", "running", "review_required"):
                row.update(status="stopped", reason=reason)
        self._state, self._pending, self._worker = "stopped", None, None
        if self._results.get(self._active, {}).get("status") == "review_required":
            self._results.pop(self._active)
        self._event("halt", reason=reason)
        return self._report()

    def start(self, approval_sha256, *, dependencies_reviewed=False):
        with self._lock:
            if (self._state != "preview" or type(approval_sha256) is not str
                    or approval_sha256 != self._token or type(dependencies_reviewed) is not bool
                    or self._needs and not dependencies_reviewed):
                return self._refused()
            self._start = monotonic()
            self._state = "running"
            return self._drive()

    @staticmethod
    def _refused():
        return dict(status="blocked", reason="invalid_or_consumed_approval", execution_authorized=False,
                    verified=False)

    def _launch(self):
        n = self._active
        plan = self._plans[n]
        left = self._budget.max_calls - self._calls
        if len(plan["steps"]) > left:
            return self._finish("blocked", "insufficient_calls")
        try:
            self._pins[n] = list(set(_pins(self._cfg, plan) +
                                    [p for parent in self._edges[n] for p in self._pins[parent]]))
        except Exception:
            return self._finish("blocked", "input_unavailable")
        reason = self._veto()
        if reason:
            return self._finish("stopped", reason)
        approval = ExecutionApproval(_digest(plan), dependencies_reviewed=plan["dependency_review_required"])
        args = dict(plan=plan, objective=plan["objective"], approval=approval)
        if self._preventive and len(plan["steps"]) == 1 and key(plan["steps"][0]) in LIMITS:
            worker = ExperienceSession(self._cfg)
            proposal = worker.preview(**args)
            self._event("experience_checked", reason=proposal["reason"])
            if proposal["status"] == "review_required":
                self._worker = worker
                return self._ask("preventive", proposal)
            if proposal["reason"] in ("counterexample", "insufficient_classes", "evidence_unavailable"):
                return self._finish("stopped", proposal["reason"])
        seconds = self._budget.max_seconds - (monotonic() - self._start)
        if seconds <= 0:
            return self._stop("deadline")
        self._worker = AdaptiveFlow(self._cfg, budget=RunBudget(left, seconds), max_replans=3)
        service = self._worker.service
        service.executor = _Executor(service.executor, self)
        return self._consume(self._worker.start(**args))

    def _ask(self, kind, current):
        reason = self._veto()
        if reason:
            return self._finish("stopped", reason)
        if kind == "repair" and current["review"]["remaining_calls"] <= 0:
            return self._finish("stopped", "call_limit")
        affected = {self._active}
        for name in self._order:
            if affected.intersection(self._edges[name]):
                affected.add(name)
        body = dict(kind=kind, goal=self._active, board=self._token,
                    downstream=sorted(affected - {self._active}), change=current["review"],
                    inner=current["review_sha256"], calls_left=self._budget.max_calls-self._calls,
                    execution_authorized=False)
        self._pending = dict(body=deepcopy(body), review_sha256=_digest(body))
        self._rows[self._active]["status"] = self._state = "review_required"
        self._event("review_required", kind=kind)
        return self._report()

    def decide(self, review_sha256, *, accept, revised_plan_sha256=None):
        with self._lock:
            pending = self._pending
            if (not pending or type(accept) is not bool or type(review_sha256) is not str
                    or review_sha256 != pending["review_sha256"] or _digest(pending["body"]) != review_sha256):
                return self._refused()
            body = pending["body"]
            expected = body["change"]["revised_plan_sha256"]
            if accept and (type(revised_plan_sha256) is not str or revised_plan_sha256 != expected):
                return self._refused()
            self._pending, self._state = None, "running"
            self._rows[self._active]["status"] = "running"
            try:
                reason = self._veto()
                if reason:
                    self._finish("stopped", reason)
                elif not accept:
                    decline = self._worker.decline()
                    if "runs" in decline:
                        self._results[self._active] = decline
                    self._finish("declined", "operator_declined")
                else:
                    self._event("revision_approved", kind=body["kind"])
                    if body["kind"] == "repair":
                        result = self._worker.resume(reviewed_sha256=body["inner"])
                    else:
                        runner = self._worker._runner.service
                        runner.executor = _Executor(runner.executor, self)
                        response = self._worker.accept(reviewed_sha256=body["inner"],
                                                       approval=ExecutionApproval(expected))
                        result = response.get("workflow") if response["status"] == "verified" else None
                        if result is None:
                            if "workflow" in response:
                                self._results[self._active] = response["workflow"]
                            self._finish("stopped", response["reason"])
                    if result is not None:
                        answer = self._consume(result)
                        if answer is not None:
                            return answer
                return self._drive()
            except Exception:
                return self._stop("coordination_error")

    def _consume(self, result):
        n = self._active
        self._results[n] = result
        if result["status"] == "review_required":
            return self._ask("repair", result)
        if result.get("verified") is not True:
            return self._finish("stopped", result["reason"])
        checks = result["audit"]["checks"]
        steps = self._plans[n]["steps"]
        _check(result["audit"]["status"] == "passed" and len(checks) == len(steps)
               and result["calls"] == self._calls-self._offset
               and all(c["status"] == "passed" and c["proof"] == CHECKS[key(s)].proof
                       and c["step_id"] == s["id"] and c["domain"] == s["domain"]
                       for c, s in zip(checks, steps, strict=True)), "audit_mismatch")
        if not _unchanged(self._pins[n]):
            return self._finish("stale", "evidence_changed")
        self._rows[n]["proofs"] = [c["proof"] for c in checks]
        self._finish("verified", result["reason"])

    def _finish(self, status, reason):
        if self._results.get(self._active, {}).get("status") == "review_required":
            self._results.pop(self._active)
        self._rows[self._active].update(status=status, reason=reason, calls=self._calls-self._offset)
        self._event(status, reason=reason)
        self._worker = self._pending = self._active = None

    def _drive(self):
        try:
            while True:
                self._invalidate()
                reason = self._envelope()
                if reason:
                    return self._stop(reason)
                n = next((n for n in self._order if self._rows[n]["status"] == "waiting"), None)
                if n is None:
                    good = sum(r["status"] == "verified" for r in self._rows.values())
                    self._state = "verified" if good == len(self._rows) else "partial" if good else "stopped"
                    self._event("finished", verified_goals=good)
                    return self._report()
                self._active, self._offset = n, self._calls
                if any(self._rows[p]["status"] != "verified" for p in self._edges[n]):
                    self._finish("blocked", "prerequisite_unverified")
                    continue
                self._rows[n]["status"] = "running"
                self._event("selected")
                reply = self._launch()
                if reply is not None:
                    return reply
        except Exception:
            return self._stop("coordination_error")


def main(argv=None):
    """Use one quoted request or a small, explicit JSON goal graph."""
    import argparse
    import json
    from pathlib import Path
    from .autonomy_cli import _confirm
    from .config import Config
    from .domains import _load
    from .llm import OllamaClient

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--request")
    source.add_argument("--goals", type=Path)
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--reactive-only", action="store_true")
    args = parser.parse_args(argv)
    config = Config.from_env()
    try:
        goals = (_load(args.goals) if args.goals is not None else
                 [dict(id="request", objective=args.request, after=[])])
        board = GoalSession(config, goals, model=OllamaClient(config),
                            budget=RunBudget(args.max_calls, args.seconds), preventive=not args.reactive_only)
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        parser.error(f"Planning stopped before execution ({type(exc).__name__}). Check goals and Ollama.")
    proposal = board.preview()
    print(json.dumps(proposal, indent=2), flush=True)
    if not args.execute:
        return 0
    token = proposal["approval_sha256"]
    if not _confirm("Review all goals, independent continuation and dependencies. Enter approval_sha256", token):
        print("No workflow started.")
        return 2
    report = board.start(token, dependencies_reviewed=proposal["scope"]["dependencies_review_required"])
    while report["status"] == "review_required":
        print(json.dumps(report, indent=2), flush=True)
        review = report["review"]
        token = review["review_sha256"]
        digest = review["body"]["change"]["revised_plan_sha256"]
        try:
            response = input("Enter review_sha256, 'decline' to continue independent work, or Enter to cancel > ").strip()
            if response == "decline":
                report = board.decide(token, accept=False)
                continue
            ok = response == token and _confirm("Approve the revised objective with revised_plan_sha256", digest)
        except (EOFError, KeyboardInterrupt):
            ok = False
        if not ok:
            board.cancel()
        report = board.decide(token, accept=ok, revised_plan_sha256=digest if ok else None)
    print(json.dumps(dict(progress=report, results=board.results()), indent=2, allow_nan=False))
    return 0 if report["verified"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
