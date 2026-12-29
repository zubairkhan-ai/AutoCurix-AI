"""Phase 6E. Generate review options within a trusted, sequential 6D session."""
from dataclasses import dataclass

from .diagnostic_session import DiagnosticSession, _binding
from .strategy_rules import MAX_OPTIONS, RULES
from .verification import key


@dataclass(frozen=True)
class _Draft:
    action: str
    expected: str
    field: str
    manual: bool
    values: tuple[str, ...]
    prior_proofs: tuple[str, ...]
    remaining_reads: tuple[str, ...]
    calls_available: int


def _authorized_observation(case, rule):
    """Require the actual 6D check. A prior success is not a current diagnosis."""
    cause = case["cause"]
    return (case["status"] == "confirmed" and case["diagnosis_confirmed"] is True
            and cause == {"key": rule.cause, "mechanism": rule.mechanism, "scope": "observed_input"}
            and case.get("field") == rule.field and case["follow_up"] == "none"
            and any(a["key"] == rule.cause and a["verdict"] == "confirmed"
                    and any(c["source"] == "local_check" and c["result"] == "confirmed"
                            and c["basis"] == rule.mechanism and c["refs"] == case["evidence_refs"]
                            for c in a["checks"]) for a in case["assessments"]))


def _eligible_offer(result, step, rule, outcome):
    """The existing repair layer owns eligibility, permissions and the remaining budget."""
    offer = result.get("repair", {})
    if type(offer) is not dict or offer.get("execution_authorized") is not False:
        return False
    if rule.manual:
        # This kind has no automatic repair path. Only an editorial hint
        # about closing delimiters is allowed. Never replace a filename.
        return offer.get("status") == "blocked" and offer.get("reason") == "no_registered_correction"
    return (offer.get("status") == "correction_required" and offer.get("step_id") == step["id"]
            and offer.get("failure_code") == outcome["failure_code"]
            and offer.get("field") == rule.field
            and offer.get("current") == step["arguments"][rule.field]
            and offer.get("action") == result.get("route")
            and (not rule.choices_key or offer.get("choices") == outcome["evidence"][rule.choices_key]))


def _options(case, draft, include_values):
    options = []
    for index, value in enumerate(draft.values, 1):
        option = {"option": index, "action": draft.action, "field": draft.field,
                  "mode": "manual_source_review" if draft.manual else "reviewed_argument",
                  "expected_check": draft.expected, "review_required": True,
                  "execution_authorized": False}
        if draft.manual:
            option["line"] = case["facts"]["line"]
        if include_values:
            option["suggested_suffix" if draft.manual else "proposed_value"] = value
        options.append(option)
    return options


def _decision(case, draft, include_values):
    result = {k: case[k] for k in ("phase", "origin", "category", "domain", "capability",
                                   "contract_version", "step_id", "code", "evidence_refs",
                                   "downstream_skips", "follow_up", "follow_up_ref") if k in case}
    result.update(diagnosis_status=case["status"], options=[])
    if case["status"] in ("conflicting_evidence", "confounded"):
        result.update(status="withheld", reason=case["status"])
    elif case["follow_up"] != "none":
        result.update(status="resolved", reason=case["follow_up"])
    elif case["category"] == "budget":
        result.update(status="withheld", reason="review_budget_no_retry")
    elif case["category"] == "transient":
        result.update(status="withheld", reason="existing_retry_policy_only")
    elif not case["diagnosis_confirmed"]:
        result.update(status="withheld", reason="diagnosis_not_confirmed")
    elif not draft:
        result.update(status="withheld", reason="no_eligible_bounded_change")
    else:
        result.update(status="suggested", reason=case["cause"]["mechanism"],
                      options=_options(case, draft, include_values))
        if not draft.manual:
            result["review_context"] = {
                "prior_steps_to_reverify": list(draft.prior_proofs),
                "remaining_reads_if_approved": list(draft.remaining_reads),
                "calls_available_at_failure": draft.calls_available,
                "requires_new_plan_review": True,
            }
    return result


class StrategySession(DiagnosticSession):
    """Opt-in diagnostics. Call record immediately after each trusted workflow event.

    Keep concrete values for the current execution only. Never load candidate
    data from a saved report. This class cannot authorize or resume a repair.
    """

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self._observed = {}
        self._drafts = {}

    def _capture(self, contract, text, content, args, failure_id, code, line):
        super()._capture(contract, text, content, args, failure_id, code, line)
        rule = RULES.get((*contract, code))
        observation = self._pending.get(failure_id)
        if (rule and rule.needs_text and observation and observation.check
                and observation.check.result == "confirmed" and observation.check.key == rule.cause):
            values = rule.generate(args[rule.field], (), text)
            self._observed[failure_id] = observation.binding, values

    def _draft(self, case, result, plan):
        if (case["phase"] != "execution" or case["origin"] != "tool" or not case.get("step_id")
                or result.get("status") != "failed" or result.get("reason") != "tool_failed"
                or result.get("execution_authorized") is not True
                or result.get("failed_step_id") != case["step_id"]):
            return None
        steps = plan["steps"]
        index = next(i for i, s in enumerate(steps) if s["id"] == case["step_id"])
        step, row = steps[index], result["steps"][index]
        rule = RULES.get((*key(step), case["code"]))
        if not rule or step["permission"] != "read" or not _authorized_observation(case, rule):
            return None
        outcome = row["outcome"]
        if not _eligible_offer(result, step, rule, outcome):
            return None
        args = step["arguments"]
        current = args[rule.field]
        choices = outcome["evidence"][rule.choices_key] if rule.choices_key else ()
        if rule.needs_text:
            bound, values = self._observed.get(outcome["failure_id"], (None, ()))
            if bound != _binding(key(step), args, case["code"], outcome["evidence"].get("line")):
                return None
        else:
            values = rule.generate(current, choices, None)
        if not 1 <= len(values) <= MAX_OPTIONS or len(set(values)) != len(values):
            return None
        for value in values:
            if (type(value) is not str or not 1 <= len(value) <= 1000
                    or not value.isprintable() or value != value.strip() or value == current
                    or (rule.choices_key and value not in choices)):
                return None
        budget = result["budget"]
        available = budget["max_calls"] - budget["calls_used"]
        remaining = steps[index:]
        if not rule.manual and (len(remaining) > available
                or not all(self.service.recovery.supports(s) for s in remaining)
                or not all(r["status"] == "succeeded" and r.get("verification", {}).get("sha256")
                           for r in result["steps"][:index])):
            return None
        return _Draft(rule.action, rule.expected, rule.field, rule.manual, values,
                      tuple(s["id"] for s in steps[:index]), tuple(s["id"] for s in remaining), available)

    def record(self, phase, result, plan=None):
        """Capture inert suggestions after 6B validation and the 6D diagnosis."""
        self._drafts.clear()
        super().record(phase, result, plan)
        try:
            if phase != "execution" or type(result) is not dict or not result.get("steps"):
                return
            report = self.diagnose()
            prefix = f"#/records/{report['summary']['records'] - 1}/events/"
            for case in report["incidents"]:
                ref = case["evidence_refs"][0]
                if ref.startswith(prefix):
                    draft = self._draft(case, result, plan)
                    if draft is not None:
                        self._drafts[ref] = draft
        except (ValueError, TypeError, KeyError, IndexError, StopIteration, RecursionError, OverflowError):
            # A missing or inconsistent observation cannot produce a replacement.
            self._drafts.clear()
        finally:
            self._observed.clear()

    def strategies(self, *, include_values=False):
        """Only the explicit boolean True discloses current values for local review."""
        diagnosis = self.diagnose()
        cases = [_decision(c, self._drafts.get(c["evidence_refs"][0]), include_values is True)
                 for c in diagnosis["incidents"]]
        return {"schema_version": 1, "kind": "recovery_strategies", "execution_authorized": False,
                "values_included": include_values is True,
                "summary": {"incidents": len(cases), "options": sum(len(c["options"]) for c in cases),
                            **{s: sum(c["status"] == s for c in cases)
                               for s in ("suggested", "withheld", "resolved")}},
                "incidents": cases}
