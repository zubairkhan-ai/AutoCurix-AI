"""8C. Session-local preapproval for one exact recovery. No background agent."""
from copy import deepcopy
from dataclasses import dataclass
from threading import Lock
from time import monotonic

from .autonomy_policy import checked_plan, confirmed, match_review, offer
from .graph_maintenance import snapshot
from .reviewed_repair import _Stop, _blocked, _digest, _require
from .strategy_selection import StrategyFlow
from .verification import Artifact


@dataclass(frozen=True)
class _Grant:
    scope: dict
    token: str
    artifact: Artifact | None
    issued: float

    def check(self, session):
        s = self.scope
        _require(_digest(s) == self.token, "scope_changed")
        _require(snapshot(session.graph).digest == s["snapshot_sha256"], "history_changed")
        pin = self.artifact
        _require(pin is None or (pin.path.stat().st_nlink == 1 and pin.unchanged()), "input_changed")
        _require(0 <= monotonic() - self.issued < s["ttl_seconds"], "grant_expired")


class _Veto:
    """Add a last check at the supervisor boundary. The executor still owns dispatch."""
    def __init__(self, supervisor, session, grant):
        self._base, self._session, self._grant = supervisor, session, grant
        self._used = False

    def preflight(self, steps):
        return self._base.preflight(steps)

    def before_step(self, sid):
        if self._used or sid != self._grant.scope["change"]["step_id"]:
            return "scope_mismatch"
        self._used = True
        try:
            self._grant.check(self._session)
        except _Stop as exc:
            return str(exc)
        except Exception:
            return "scope_unavailable"
        return self._base.before_step(sid)

    def verify(self, sid, payload):
        return self._base.verify(sid, payload)


class _ScopedExecutor:
    """Temporary, veto-only adapter around this flow's original execution engine."""
    def __init__(self, executor, session, grant):
        self.validator = executor.validator
        self._engine, self._session, self._grant = executor, session, grant
        self.expected = grant.scope["original_plan_sha256"]

    def execute(self, plan, *, objective, approval, supervision):
        digest, self.expected = self.expected, None
        if (not digest or approval.plan_sha256 != digest or approval.recovery is not None
                or approval.approved_steps or _digest(plan) != digest):
            return _blocked("scope_mismatch")
        return self._engine.execute(plan, objective=objective, approval=approval,
                                    supervision=_Veto(supervision, self._session, self._grant))


def _summary(result, mode, reason, decision=None, granted=False):
    """Only safe labels and counters. Never copy a plan, literal, raw error or approval."""
    decision = decision or {}
    past = decision.get("history", {})
    return dict(schema_version=1, kind="controlled_autonomy", execution_authorized=False,
                mode=mode, reason=reason, preapproved=granted,
                automatic_calls=int(mode in ("automatic", "escalated") and result.get("calls", 0) == 2),
                workflow_status=result["status"], workflow_verified=result.get("verified") is True,
                calls=result.get("calls", 0), retries=result.get("retries", 0),
                revisions=result.get("replans", 0), domain=decision.get("domain"),
                capability=decision.get("capability"), failure=decision.get("code"),
                recommendation=decision.get("route"), evidence_reason=decision.get("reason"),
                prior_verified=past.get("current_verified"), contexts=past.get("verified_contexts"),
                matches=past.get("matching_verified"), proof=decision.get("local", {}).get("proof_required"),
                audit=result.get("audit", {}).get("status"), graph=result.get("graph", {}).get("status"))


def _wrap(result, mode, reason, decision=None, granted=False):
    return dict(result, autonomy=_summary(result, mode, reason, decision, granted))


def _deny(reason):
    return _wrap(_blocked(reason), "blocked", reason)


class AutonomyFlow:
    """One workflow. The application, never the model, supplies both approval decisions."""

    def __init__(self, config, **kwargs):
        self._session = StrategyFlow(config, **kwargs)
        self._lock = Lock()
        self._offer = None
        self._started = False
        self._manual = None

    @property
    def service(self):
        return self._session.service

    @property
    def graph(self):
        return self._session.graph

    def evidence(self):
        with self._lock:
            return self._session.evidence()

    def preview_grant(self, plan, *, objective, approval=None, ttl_seconds=120):
        """Read approved local inputs to show one conditional edit. Replaces any pending offer."""
        with self._lock:
            self._offer = None
            if self._started:
                return _blocked("session_already_started")
            if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 300:
                return _blocked("invalid_ttl")
            try:
                p = checked_plan(self._session, plan, objective, approval)
                scope, artifact = offer(self._session, p, approval, ttl_seconds)
                token = _digest(scope)
                self._offer = _Grant(scope, token, artifact, monotonic())
                return dict(status="preapproval_required", execution_authorized=False,
                            scope=deepcopy(scope), grant_sha256=token)
            except _Stop as exc:
                return _blocked(str(exc))
            except Exception:
                return _blocked("preflight_unavailable")

    def revoke(self):
        """Cancel a pending offer before start. This cannot undo a dispatched read."""
        with self._lock:
            had_offer = self._offer is not None
            self._offer = None
            return had_offer

    def start(self, plan, *, objective, approval=None, grant_sha256=None):
        with self._lock:
            if self._started:
                return _deny("session_already_started")
            self._started = True
            grant, self._offer = self._offer, None
            if grant_sha256 is None:
                result = self._session.start(plan, objective=objective, approval=approval)
                return self._supervised(result, "no_preapproval")
            if not grant or type(grant_sha256) is not str or grant_sha256 != grant.token:
                return _deny("invalid_grant")
            try:
                p = checked_plan(self._session, plan, objective, approval)
                _require(grant.scope["original_plan_sha256"] == approval.plan_sha256
                         and grant.scope["dependencies_reviewed"] == approval.dependencies_reviewed,
                         "scope_mismatch")
                grant.check(self._session)
            except _Stop as exc:
                return _deny(str(exc))
            except Exception:
                return _deny("scope_unavailable")

            engine = self.service.executor
            bound = _ScopedExecutor(engine, self._session, grant)
            self.service.executor = bound
            try:
                return self._attempt(p, approval, grant, bound)
            finally:
                self.service.executor = engine

    def _attempt(self, plan, approval, grant, bound):
        result = self._session.start(plan, objective=plan["objective"], approval=approval)
        if result["status"] != "review_required":
            mode = "unchanged" if result.get("verified") else "stopped"
            return _wrap(result, mode, "no_open_review", granted=True)
        decision = result["strategy_selection"]["advice"]
        try:
            digest = match_review(self._session, result, grant.scope)
            grant.check(self._session)
        except _Stop as exc:
            return self._supervised(result, str(exc), granted=True)
        except Exception:
            return self._supervised(result, "assessment_unavailable", granted=True)
        # The approved scope and the actual, private failure review now agree.
        # No loop. Even an uncertain result consumes this session's sole opportunity.
        bound.expected = grant.scope["revised_plan_sha256"]
        final = self._session.resume(reviewed_sha256=digest)
        try:
            success = confirmed(final, grant.scope)
        except Exception:
            success = False
        if success:
            return _wrap(final, "automatic", "verified_local_effect", decision, True)
        reason = "evidence_incomplete" if final.get("verified") else "correction_unverified"
        return _wrap(final, "escalated", reason, decision, True)

    def _supervised(self, result, reason, *, granted=False):
        if result["status"] == "review_required":
            decision = result["strategy_selection"]["advice"]
            self._manual = (reason, deepcopy(decision), granted)
            return _wrap(result, "manual", reason, decision, granted)
        mode = "unchanged" if result.get("verified") else "stopped"
        return _wrap(result, mode, "no_open_review")

    def _finish_manual(self, result):
        if result["status"] == "blocked" and not result.get("runs"):
            return _wrap(result, "blocked", "review_refused")
        reason, decision, granted = self._manual
        if result["status"] == "review_required":
            return _wrap(result, "manual", reason, result["strategy_selection"]["advice"], granted)
        self._manual = None
        return _wrap(result, "manual", reason, decision, granted)

    def resume(self, *, reviewed_sha256=None):
        with self._lock:
            if self._manual is None:
                return _deny("no_pending_review")
            return self._finish_manual(self._session.resume(reviewed_sha256=reviewed_sha256))

    def decline(self):
        with self._lock:
            if self._manual is None:
                return _deny("no_pending_review")
            return self._finish_manual(self._session.decline())


if __name__ == "__main__":
    from .autonomy_cli import main
    raise SystemExit(main())
