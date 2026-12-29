"""8D. Optional read-only comparison at an existing supervised decision boundary."""
from copy import deepcopy

from .alternative_checks import evaluate
from .strategy_selection import StrategyFlow


def _withheld(reason):
    return dict(status="withheld", route=reason, execution_authorized=False,
                options=[], frontier=[], pairs=[], prior=None, original_offer=None)


def _outcome(panel, current):
    if panel["status"] != "compared":
        return "not_evaluated"
    if current["status"] == "review_required":
        return "pending" if panel["segment"] == current["replans"] else "awaiting_final_audit"
    if current["status"] == "declined" and panel["segment"] == current["replans"]:
        return "declined"
    if not current.get("verified"):
        return "not_verified"
    events = current.get("causal_evidence", {}).get("incidents", [])
    match = [i for i in events if i["segment"] == panel["segment"] and i["origin"] == "tool"
             and i["code"] == panel["code"] and i["capability"] == panel["capability"]]
    if (len(match) == 1 and match[0]["verdict"] == "local_effect"
            and match[0]["proof"] == panel["proof"] and current["audit"]["status"] == "passed"):
        return "verified_local_effect"
    return "effect_unavailable"


def report(current, panels):
    rows = [dict(deepcopy(p), outcome=_outcome(p, current)) for p in panels]
    return dict(schema_version=1, kind="recovery_alternatives", execution_authorized=False,
                workflow_status=current["status"], workflow_verified=current.get("verified") is True,
                calls=current.get("calls", 0), revisions=current.get("replans", 0), comparisons=rows)


class AlternativeFlow(StrategyFlow):
    """No new execution paths. Only the inherited, digest-bound review can resume a plan."""

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self._panels = []

    def _attach(self, result):
        current = super()._attach(result)
        if not current.get("runs"):
            return dict(current, alternatives=report(current, []))
        literals = []
        if current["status"] == "review_required" or current["reason"] == "ambiguous_ranking":
            try:
                panel, literals = evaluate(self, current)
            except Exception:
                # A failed observer cannot dispatch, remove a review or expose raw errors.
                panel = _withheld("comparison_unavailable")
            self._panels.append(panel)
        elif current["status"] == "stopped" and len(self._panels) <= current["replans"]:
            advice = current["strategy_selection"]["advice"]
            self._panels.append(_withheld(advice["route"] if advice["route"] in (
                "manual_source_review", "collect_evidence", "check_resource") else "stopped"))
        return dict(current, alternatives=report(current, self._panels),
                    # Sensitive, detached terminal values are never passed to the exporter.
                    local_options=deepcopy(literals))


if __name__ == "__main__":
    from .alternatives_cli import main
    raise SystemExit(main())
