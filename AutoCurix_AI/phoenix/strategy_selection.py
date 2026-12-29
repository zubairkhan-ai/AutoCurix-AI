"""Phase 8B. Advisory strategy selection for the existing supervised recovery protocol."""
from copy import deepcopy

from .causal_evidence import CausalFlow
from .failure_ontology import observe, require
from .reviewed_repair import _digest
from .strategy_policy import advice, pending, stopped_read


def _subject(case):
    return dict(incident_id=case.id, step=case.step, domain=case.domain,
                capability=case.capability, code=case.code, evidence_refs=list(case.references))


def _closed(observer, current):
    status, reason = current["status"], current["reason"]
    if status == "verified":
        return advice("complete", "workflow_verified")
    if status == "declined":
        return advice("stop", "review_declined")
    if reason in ("input_changed", "artifact_changed", "source_changed"):
        return advice("stop", "resource_changed")
    if reason == "ambiguous_ranking":
        return advice("clarify_choice", "tied_options")
    if reason == "manual_source_review":
        return advice("manual_source_review", "source_file_unchanged")
    if reason in ("diagnosis_not_confirmed", "no_paired_diagnosis", "no_valid_revision"):
        return advice("collect_evidence", "insufficient_current_evidence")
    if reason == "existing_retry_policy_only" and current["graph"]["status"] == "recorded":
        cases = observe(observer._flow, current)
        if len(cases) == 1 and cases[0].code == "TEMPORARY_EXECUTION":
            return stopped_read(observer, cases[0])
    if reason in ("retry_budget_exhausted", "replan_limit", "time_budget_exhausted", "call_budget_exceeded"):
        return advice("stop", reason)
    return advice("stop", "no_open_review")


def report(result, decision, reviews, outcomes):
    return dict(schema_version=1, kind="strategy_selection", execution_authorized=False,
                workflow_status=result["status"], workflow_verified=result.get("verified") is True,
                calls=result.get("calls", 0), retries=result.get("retries", 0),
                replans=result.get("replans", 0), advice=decision,
                reviews=deepcopy(reviews), outcomes=outcomes)


class StrategyFlow(CausalFlow):
    """Opt in per workflow. Only the inherited start and resume methods can dispatch."""

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self._decisions = []

    def _review(self, current):
        review = current["review"]
        require(_digest(review) == current["review_sha256"] == self._flow._pending[1])
        case, = (c for c in observe(self._flow, current)
                 if c.segment == review["revision_number"] - 1 and c.step == review["change"]["step_id"]
                 and c.code == review["failure_code"] and c.origin == "tool")
        event, = (c for c in current["causal_evidence"]["incidents"] if c["id"] == case.id)
        require(event["verdict"] == "withheld" and event["reason"] == "approval_pending"
                and event["prior"] == self._prior_quality[case.id] == current["graph"]["consolidation"])
        decision = pending(self, case, review, event["prior"])
        return dict(decision, **_subject(case), revision=review["revision_number"])

    def _attach(self, result):
        current = super()._attach(result)
        if not current.get("runs"):
            # In particular, a bad token cannot invalidate a legitimate open review.
            return current
        outcomes = []
        try:
            analysis = current["causal_evidence"]
            require(analysis["status"] in ("checked", "no_incidents"))
            outcomes = [{k: event[k] for k in ("id", "domain", "capability", "code", "verdict", "outcome")}
                        for event in analysis["incidents"]]
            if current["status"] == "review_required":
                decision = self._review(current)
            else:
                decision = _closed(self, current)
        except Exception:
            # No re-execution, leaked exception message or substitute decision on observer failure.
            decision = advice("no_advice", "assessment_unavailable")
        if current["status"] == "review_required":
            self._decisions.append(deepcopy(decision))
        return dict(current, strategy_selection=report(current, decision, self._decisions, outcomes))


if __name__ == "__main__":
    from .strategy_selection_cli import main
    raise SystemExit(main())
