"""Opt-in 8E recovery for a reviewed plan. Evidence can veto a revision, never authorize it."""
from copy import deepcopy
from threading import Lock

from .alternative_checks import evaluate
from .controlled_autonomy import AutonomyFlow
from .graph_maintenance import snapshot
from .recovery_alternatives import AlternativeFlow
from .reviewed_repair import _digest


def _route(panel):
    """Require the offered correction itself to survive comparison."""
    if panel["status"] != "compared":
        return "stop"
    if panel["route"] == "clarify":
        return "clarify"
    if panel["route"] == "investigate_history":
        return "escalate"
    if panel["route"] not in ("inspect", "supported_review"):
        return "stop"
    offer = panel["original_offer"]
    if panel["frontier"] != [offer]:
        return "clarify"
    choices = panel["options"]
    if sum(o["option"] == offer and o["status"] == "feasible" for o in choices) != 1:
        return "stop"
    past = panel["prior"]
    if (panel["route"] == "supported_review" and len(choices) == 1
            and past["advice"] == "review_correction" and past["current_verified"] >= 4
            and past["verified_contexts"] >= 2 and past["matching_verified"] >= 1
            and not any(past[k] for k in ("retained_failures", "retained_conflicts",
                                          "retained_inconclusive"))):
        return "eligible"
    return "review"


class _DecisionSession(AlternativeFlow):
    """All transitions are serialized by the owning AutonomyFlow."""

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self.automatic = False
        self._saved = None

    def _stop(self, reason):
        # Already within the session lock. Close like decline, preserving a distinct
        # system stop in the graph. Never call a second public method under this lock.
        self._saved = None
        self._flow._pending = None
        return super()._attach(self._flow._result("stopped", reason))

    def _attach(self, result):
        out = super()._attach(result)
        if out["status"] == "review_required":
            panel = self._panels[-1]
            try:
                route = _route(panel)
                if route in ("eligible", "review"):
                    self._saved = (deepcopy(out), _digest(panel), snapshot(self.graph).digest)
            except Exception:
                return self._stop("adaptive_evidence_unavailable")
            if route not in ("eligible", "review"):
                return self._stop("adaptive_" + panel["route"])
        elif out.get("runs"):
            self._saved = None
        return out

    def resume(self, *, reviewed_sha256=None):
        with self._lock:
            if self._saved and type(reviewed_sha256) is str and reviewed_sha256 == self._saved[0]["review_sha256"]:
                current, expected, history = self._saved
                try:
                    fresh, _ = evaluate(self, current)
                    allowed = ("eligible",) if self.automatic else ("eligible", "review")
                    valid = (_digest(fresh) == expected == _digest(self._panels[-1])
                             and _route(fresh) in allowed and snapshot(self.graph).digest == history)
                except Exception:
                    valid = False
                if not valid:
                    return self._stop("adaptive_evidence_changed")
            elif self._flow._pending and not self._saved:
                return self._stop("adaptive_evidence_unavailable")
            # The underlying flow checks the exact digest, pins, proof chain and budget.
            return self._attach(self._flow.resume(reviewed_sha256=reviewed_sha256))


def _annotate(result):
    base = result["autonomy"]
    decisions = []
    for panel in result.get("alternatives", {}).get("comparisons", []):
        prior = panel.get("prior") or {}
        decisions.append(dict(domain=panel.get("domain"), capability=panel.get("capability"),
                              route=_route(panel), reason=panel["route"], outcome=panel["outcome"],
                              options=len(panel["options"]), remaining=len(panel["frontier"]),
                              verified_history=prior.get("current_verified"),
                              contexts=prior.get("verified_contexts"), matches=prior.get("matching_verified"),
                              vetoes=[o["reason"] for o in panel["options"] if o["status"] == "rejected"]))
    if decisions and result["reason"] in ("adaptive_evidence_changed", "adaptive_evidence_unavailable"):
        decisions[-1].update(route="stop", reason=result["reason"])
    summary = {k: base[k] for k in ("mode", "calls", "automatic_calls", "workflow_status",
                                     "workflow_verified", "audit", "revisions", "preapproved")}
    summary.update(schema_version=1, kind="adaptive_recovery", execution_authorized=False,
                   reason=result["reason"] if result["reason"].startswith("adaptive_") else base["reason"],
                   decisions=decisions, verified_effects=sum(
                       d["outcome"] == "verified_local_effect" for d in decisions))
    return dict(result, adaptive=summary)


class AdaptiveFlow(AutonomyFlow):
    """The 8C grant protocol with a stricter, comparison-aware session."""

    def __init__(self, config, **kwargs):
        self._session = _DecisionSession(config, **kwargs)
        self._lock = Lock()
        self._offer = self._manual = None
        self._started = False

    def _attempt(self, plan, approval, grant, bound):
        self._session.automatic = True
        try:
            return super()._attempt(plan, approval, grant, bound)
        finally:
            self._session.automatic = False

    def start(self, plan, *, objective, approval=None, grant_sha256=None):
        return _annotate(super().start(plan, objective=objective, approval=approval, grant_sha256=grant_sha256))

    def resume(self, *, reviewed_sha256=None):
        return _annotate(super().resume(reviewed_sha256=reviewed_sha256))

    def decline(self):
        return _annotate(super().decline())


def main(argv=None):
    import json
    from .autonomy_cli import _confirm
    from .config import Config
    from .coordination import RunBudget
    from .domains import _preview
    from .execution import ExecutionApproval
    from .execution_demo import execution_parser

    parser = execution_parser(__doc__)

    parser.add_argument("--preapprove", action="store_true",
                        help="Read approved local inputs and ask to authorize one specific conditional edit")
    parser.add_argument("--ttl-seconds", type=int, default=120)
    parser.add_argument("--max-replans", type=int, choices=range(4), default=1)
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--window", type=int, default=128)
    args = parser.parse_args(argv)
    if not (args.execute and args.plan_file and args.expected_sha256):
        parser.error("Supply --execute, --plan-file and the reviewed --expected-sha256")
    if not 1 <= args.ttl_seconds <= 300:
        parser.error("Choose 1 to 300 seconds")
    try:
        cfg = Config.from_env()
        flow = AdaptiveFlow(cfg, budget=RunBudget(args.max_calls, args.max_seconds),
                            max_replans=args.max_replans, window=args.window)
    except ValueError as exc:
        parser.error(str(exc))
    preview = _preview(args, cfg, flow.service)
    if preview["status"] == "blocked":
        print(json.dumps(preview))
        return 1
    plan = preview["plan"]
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step), args.review_dependencies)
    grant = None
    if args.preapprove:
        proposal = flow.preview_grant(plan, objective=args.request, approval=approval, ttl_seconds=args.ttl_seconds)
        print(json.dumps(proposal, indent=2, allow_nan=False), flush=True)
        if proposal["status"] != "preapproval_required":
            print("Preapproval unavailable. No call made. Omit --preapprove for ordinary supervised review.")
            return 1
        grant = proposal["grant_sha256"]
        if not _confirm("Check the revised plan and inputs. For this one change only, enter grant_sha256", grant):
            flow.revoke()
            print("Preapproval cancelled. No call made.")
            return 2
    result = flow.start(plan, objective=args.request, approval=approval, grant_sha256=grant)
    while result["status"] == "review_required":
        # Only the interactive prompt includes the exact proposed change.
        print(json.dumps(dict(adaptive=result["adaptive"], review=result["review"],
                              review_sha256=result["review_sha256"]), indent=2), flush=True)
        token = result["review_sha256"]
        if _confirm("Separate review needed. Inspect the change and enter review_sha256", token):
            result = flow.resume(reviewed_sha256=token)
        else:
            result = flow.decline()
    data = result["adaptive"]
    print(json.dumps(dict(status=result["status"], reason=result["reason"], adaptive=data), indent=2))
    if data["mode"] == "escalated":
        return 3
    if result["status"] == "blocked":
        return 1
    return 0 if data["workflow_verified"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
