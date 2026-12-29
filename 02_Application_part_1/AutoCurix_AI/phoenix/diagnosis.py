"""Route structured failure evidence to a conservative, advisory next action."""
from dataclasses import dataclass
from copy import deepcopy

from .verification import key


@dataclass(frozen=True)
class Finding:
    category: str
    cause: str
    action: str


_UNKNOWN = Finding("unknown", "unknown", "inspect_evidence")
_APPROVAL = Finding("approval", "review_incomplete", "request_review")
_LIMIT = Finding("budget", "execution_limit_reached", "review_budget")
_STOPS = {
    "execution_approval_required": _APPROVAL,
    "invalid_approval": _APPROVAL,
    "invalid_step_approval": _APPROVAL,
    "approval_required": _APPROVAL,
    "dependency_review_required": _APPROVAL,
    "unresolved_review": _APPROVAL,
    "invalid_recovery_scope": Finding("approval", "step_not_repeatable", "review_recovery_scope"),
    "recovery_revalidation_failed": Finding("validation", "retry_denied", "review_plan"),
    "retry_wait_failed": Finding("transient", "retry_interrupted", "inspect_evidence"),
    "retry_budget_exhausted": _LIMIT,
    "time_budget_exhausted": _LIMIT,
    "call_budget_exceeded": _LIMIT,
    "plan_changed": Finding("validation", "reviewed_plan_changed", "review_plan"),
    "unknown_verifier": Finding("verification", "missing_verifier", "register_verifier"),
    "incomplete_verification": Finding("verification", "incomplete_verification", "inspect_outputs"),
    "artifact_changed": Finding("integrity", "verified_output_changed", "inspect_outputs"),
    "journal_failure": Finding("audit", "execution_record_incomplete", "inspect_outputs"),
    "journal_unavailable": Finding("audit", "journal_unavailable", "inspect_workspace"),
    "workspace_unavailable": Finding("workspace", "workspace_unavailable", "inspect_workspace"),
}
_TRANSIENT = Finding("transient", "temporary_execution_failure", "review_retry")


class DiagnosisAgent:
    """Tool hints and free text never grant permission or trigger retries."""

    def __init__(self, rules=None):
        self.rules = dict(rules or {})

    def tool_finding(self, step, outcome):
        code = outcome["failure_code"]
        if code == "TEMPORARY_EXECUTION" and outcome.get("retryable") is True:
            return _TRANSIENT
        rule = self.rules.get(key(step))
        if rule:
            try:
                finding = rule(deepcopy(step["arguments"]), code, deepcopy(outcome.get("evidence", {})))
                if type(finding) is Finding:
                    return finding
            except Exception:
                # Bad evidence cannot override the original failure or resume execution.
                return _UNKNOWN
        return _UNKNOWN

    def diagnose(self, result, steps):
        reason = result["reason"]
        sid = result.get("failed_step_id") or result.get("stopped_before_step_id")
        refs = ["#/reason"]
        finding = _STOPS.get(reason, _UNKNOWN)
        if reason in ("tool_failed", "verification_failed"):
            index, record = next((i, r) for i, r in enumerate(result["steps"]) if r["step_id"] == sid)
            if reason == "tool_failed":
                refs.append(f"#/steps/{index}/outcome")
                finding = self.tool_finding(steps[sid], record["outcome"])
            else:
                refs.append(f"#/steps/{index}/verification")
                code = record["verification"]["code"]
                finding = _LIMIT if code == "time_budget_exhausted" else Finding(
                    "verification", code, "inspect_outputs")
        elif sid and reason in ("call_budget_exceeded", "time_budget_exhausted",
                                "retry_budget_exhausted", "recovery_revalidation_failed",
                                "artifact_changed", "retry_wait_failed"):
            refs.extend(f"#/steps/{i}/outcome" for i, row in enumerate(result["steps"])
                        if row["step_id"] == sid and "outcome" in row)
        elif reason == "journal_failure":
            # Audit failure takes precedence even when all handlers returned success.
            refs.append("#/steps")
        elif result["status"] == "blocked" and finding is _UNKNOWN:
            finding = Finding("validation", reason, "review_plan")
        return {"category": finding.category, "probable_cause": finding.cause,
                "next_action": finding.action, "step_id": sid, "evidence_refs": refs,
                "retry_authorized": False}
