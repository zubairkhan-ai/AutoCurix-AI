"""Phase 9. Learn recurring failure contexts and review a new local plan before dispatch."""
import ast
from copy import deepcopy
from threading import Lock
from time import monotonic

from .adaptive_recovery import AdaptiveFlow
from .alternative_checks import TRIALS
from .autonomy_policy import LIMITS, checked_plan, offer
from .controlled_autonomy import _Grant, _ScopedExecutor
from .execution import ExecutionApproval
from .failure_ontology import require
from .graph_maintenance import snapshot
from .graph_reasoning import _identity, _DIMENSIONS
from .knowledge_quality import consolidate
from .recovery_ranking import CHECKS
from .reviewed_repair import _digest, _Stop
from .strategy_rules import RULES
from .verification import key


def _facts(field, args, evidence):
    """Reconstruct the redacted observation on the current input, never from an old value."""
    if field == "target":
        return dict(column_count=len(evidence.choices), requested_present=False)
    if field == "category":
        return dict(category_count=len(evidence.choices), requested_present=False)
    if field == "query":
        return dict(matches=0)
    require(field == "source")
    try:
        ast.parse(args[field])
    except SyntaxError as exc:
        require(type(exc.lineno) is int and exc.lineno > 0)
        return dict(line=exc.lineno)
    raise ValueError("Expected an incomplete expression")


def _lesson(source, registry, window, k, facts):
    """Count each distinct earlier workflow once. The full history retains negative vetoes."""
    limit = LIMITS[k]
    rule = RULES[(*k, limit.code)]
    audit = consolidate(source, registry, window=window)
    expected = dict(domain=k[0], capability=k[1], version=k[2], contract=limit.contract,
                    origin="tool", diagnosis="confirmed", code=limit.code, cause=rule.cause,
                    mechanism=rule.mechanism, strategy=rule.action, condition=None)
    groups = [g for g in audit["groups"] if expected.items() <= g["context"].items()]
    stats = dict(domain=k[0], capability=k[1], strategy=rule.action, verified=0, matched=0,
                 contexts=0, counterexamples=0, score=None, window=window)
    if not groups:
        return "no_precedent", stats
    group, = groups
    current = group["current"]
    counts = group["retained"]["counts"]
    negative = sum(counts[b] for b in ("failed", "conflict", "inconclusive"))
    matched = set()
    for _, batch in source.workflows[:window]:
        for c, bucket, _ in batch:
            if (bucket == "verified" and c.verification == limit.proof and not c.blocked
                    and _digest(dict(c.facts)) == _digest(facts)
                    and _identity(c) == tuple(group["context"][d] for d in _DIMENSIONS)):
                matched.add(c.workflow)
    stats.update(verified=current["counts"]["verified"], matched=len(matched),
                 contexts=group["verified_contexts"], counterexamples=negative, score=current["support_score"])
    if negative:
        return "counterexample", stats
    if group["quality"] != "corroborated" or group["exclusions"].keys() - {"outside_window"}:
        return "insufficient_support", stats
    if len(matched) < 2:
        return "unfamiliar_context", stats
    return "recurring_failure", stats


def _inspect(session, plan, objective, approval, ttl):
    checked = checked_plan(session, plan, objective, approval)
    scope, pin = offer(session, checked, approval, ttl)
    step, = checked["steps"]
    k, args = key(step), step["arguments"]
    cfg = session._flow._config
    observed = pin if LIMITS[k].field == "target" else scope["input_sha256"]
    evidence = CHECKS[k].load(cfg, args, observed)
    value = scope["change"]["new"]
    _, _, veto = TRIALS[k](cfg, args, evidence, value)
    facts = _facts(LIMITS[k].field, args, evidence)
    source = snapshot(session.graph)
    require(source.digest == scope["snapshot_sha256"] and (pin is None or pin.unchanged()))
    reason, stats = _lesson(source, session.service.executor.validator.registry, session.window, k, facts)
    return veto or reason, stats, scope, pin


def _report(status, reason, stats=None, **extra):
    return dict(schema_version=1, status=status, reason=reason, execution_authorized=False,
                experience=deepcopy(stats), **extra)


class ExperienceSession:
    """Single-use preventive review. Ordinary recovery remains available in AdaptiveFlow."""

    def __init__(self, config, *, window=128):
        self._reader = AdaptiveFlow(config, window=window)
        self._runner = AdaptiveFlow(config, window=window, max_replans=0)
        self._lock = Lock()
        self._pending = None
        self._closed = False

    @property
    def service(self):
        return self._reader.service

    def preview(self, plan, *, objective, approval=None, ttl_seconds=120):
        """Requires the original read approval. Returns no reusable execution grant."""
        with self._lock:
            self._pending = None
            if self._closed:
                return _report("blocked", "session_closed")
            if type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 300:
                return _report("blocked", "invalid_ttl")
            try:
                args = (deepcopy(plan), objective, approval, ttl_seconds)
                reason, stats, scope, pin = _inspect(self._reader._session, *args)
                if reason != "recurring_failure":
                    return _report("withheld", reason, stats)
                scope.update(policy="preventive_review_v1", max_calls=1, max_replans=0, experience=stats)
                grant = _Grant(scope, _digest(scope), pin, monotonic())
                grant.check(self._reader._session)
                self._pending = (args, grant)
                return _report("review_required", reason, stats, review=deepcopy(scope),
                               review_sha256=grant.token)
            except _Stop as exc:
                return _report("withheld", str(exc))
            except Exception:
                return _report("withheld", "evidence_unavailable")

    def decline(self):
        with self._lock:
            if not self._pending:
                return _report("blocked", "no_pending_review")
            self._pending = None
            self._closed = True
            return _report("declined", "operator_declined")

    def accept(self, *, reviewed_sha256, approval):
        """Execute only the independently approved new objective. Never retry the original."""
        with self._lock:
            if not self._pending:
                return _report("blocked", "no_pending_review")
            args, grant = self._pending
            self._pending = None
            self._closed = True
            s = grant.scope
            digest = s["revised_plan_sha256"]
            if (type(reviewed_sha256) is not str or reviewed_sha256 != grant.token
                    or type(approval) is not ExecutionApproval or type(approval.plan_sha256) is not str
                    or approval.plan_sha256 != digest or approval.dependencies_reviewed is not False
                    or type(approval.approved_steps) is not tuple or approval.approved_steps
                    or approval.recovery is not None):
                return _report("blocked", "new_approval_required")
            try:
                grant.check(self._reader._session)
                reason, stats, fresh, _ = _inspect(self._reader._session, *args)
                fresh.update(nonce=s["nonce"], policy=s["policy"], max_calls=1, max_replans=0,
                             experience=stats)
                require(reason == "recurring_failure" and _digest(fresh) == grant.token)
                grant.check(self._runner._session)
            except Exception:
                return _report("blocked", "stale_review")
            runner = self._runner
            engine = runner.service.executor
            guard = _ScopedExecutor(engine, runner._session, grant)
            guard.expected = digest
            runner.service.executor = guard
            plan = s["revised_plan"]
            try:
                result = runner.start(plan, objective=plan["objective"], approval=approval)
            finally:
                runner.service.executor = engine
            checks = result.get("audit", {}).get("checks", [])
            verified = (result.get("verified") is True and result.get("calls") == 1
                        and result.get("retries") == result.get("replans") == 0
                        and result["audit"]["status"] == "passed" and len(checks) == 1
                        and checks[0]["proof"] == s["expected_proof"] and checks[0]["status"] == "passed"
                        and checks[0]["step_id"] == s["change"]["step_id"]
                        and (grant.artifact is None or grant.artifact.unchanged()))
            return _report("verified" if verified else "stopped",
                           "new_plan_verified" if verified else "new_plan_unverified",
                           stats, calls=result.get("calls", 0), workflow=result)


def main(argv=None):
    import json
    from .autonomy_cli import _confirm
    from .config import Config
    from .domains import _preview
    from .execution_demo import execution_parser
    parser = execution_parser(__doc__)
    args = parser.parse_args(argv)
    if not (args.execute and args.plan_file and args.expected_sha256) or args.approve_step or args.review_dependencies:
        parser.error("Provide --execute, --plan-file and --expected-sha256 for a single reviewed read")
    cfg = Config.from_env()
    session = ExperienceSession(cfg)
    original = _preview(args, cfg, session.service)
    if original["status"] == "blocked":
        print(json.dumps(original))
        return 1
    result = session.preview(original["plan"], objective=args.request,
                             approval=ExecutionApproval(args.expected_sha256))
    print(json.dumps(result, indent=2), flush=True)
    if result["status"] != "review_required":
        return 2
    token = result["review_sha256"]
    digest = result["review"]["revised_plan_sha256"]
    if not (_confirm("Check the proposed change and enter review_sha256", token)
            and _confirm("To run only the new objective, enter revised_plan_sha256", digest)):
        session.decline()
        print("Declined. No tool call made.")
        return 2
    final = session.accept(reviewed_sha256=token, approval=ExecutionApproval(digest))
    print(json.dumps(final, indent=2))
    return 0 if final["status"] == "verified" else 2


if __name__ == "__main__":
    raise SystemExit(main())
