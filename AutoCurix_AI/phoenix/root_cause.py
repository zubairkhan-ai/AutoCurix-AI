"""Check Phase 6C explanations against their original Phase 6B observations."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from .config import Config
from .diagnostic_checks import Check
from .evidence import open_report
from .hypotheses import HypothesisEngine, InvalidEvidence, load_evidence
from .plan_validation import _snapshot


# A reported symptom alone is compatible with several explanations. Spell
# out the limitation for redacted reports instead of manufacturing confidence.
_LIMITS = {
    "TARGET_NOT_FOUND": "absence_does_not_distinguish_spelling_from_dataset_revision",
    "PYTHON_SYNTAX_ERROR": "line_number_does_not_identify_missing_tokens",
    "MODULE_SYNTAX_ERROR": "line_number_does_not_identify_parser_or_source_issue",
    "QUERY_NOT_FOUND": "zero_literal_hits_do_not_prove_missing_content",
    "UNKNOWN_TICKET_CATEGORY": "missing_key_does_not_distinguish_alias_from_policy_gap",
}


def _timeline_checks(case):
    """Derive only what the validated event graph and counters can establish."""
    code = case["code"]
    budget = case.get("budget", {})
    if code == "TEMPORARY_EXECUTION":
        condition = case["facts"]["io_condition"]
        if condition != "unspecified":
            slow = condition == "read_timeout"
            yield Check("read_latency" if slow else "resource_contention", "io_signal",
                        "supported", condition)
            if case["occurrences"] > 1:
                yield Check("persistent_latency" if slow else "persistent_contention",
                            "repeat_signal", "supported", "same_condition_across_attempts")
        if case["follow_up"] == "step_verified_after_retry":
            yield Check("short_lived_obstruction", "same_step_retry", "supported",
                        "later_attempt_verified")
    elif code == "retry_budget_exhausted" and case["origin"] == "supervisor":
        # The 6C validator also requires a preceding transient on this failed step.
        if budget.get("max_retries") and budget["retries_used"] == budget["max_retries"]:
            yield Check("retry_cap", "supervisor_retry_stop", "confirmed",
                        "approved_retries_consumed_after_transient")
    elif code == "call_budget_exceeded" and case["origin"] == "supervisor" and budget:
        if budget["calls_used"] == budget["max_calls"]:
            yield Check("call_capacity", "supervisor_call_stop", "confirmed", "no_call_capacity")
        else:
            yield Check("call_capacity", "supervisor_call_stop", "supported",
                        "reserved_or_pending_calls_not_counted_as_used")
    elif code == "time_budget_exhausted":
        # The supervisor can refuse a future wait before the deadline.
        yield Check("elapsed_limit", "supervisor_time_stop", "supported", "time_guard_stopped_work")
    elif code in ("invalid_approval", "approval_required", "execution_approval_required",
                  "invalid_step_approval", "repair_approval_required"):
        yield Check("review_gap", "approval_gate", "supported", "approval_absent_or_rejected")
    elif code in ("result_mismatch", "target_mismatch", "seed_mismatch", "listing_mismatch",
                  "classification_metric_mismatch", "regression_metric_mismatch"):
        yield Check("adapter_result_mismatch", "verifier_comparison", "supported",
                    "independent_check_rejected_result")
    elif code == "TARGET_NOT_FOUND" and case["facts"]["column_count"] == 1:
        yield Check("single_column_parse", "header_count", "supported", "only_one_column_observed")

    if case.get("prior_verified_corrections", 0):
        yield Check("recurring_input_mismatch", "history", "supported", "prior_reviewed_correction")
    if case["follow_up"] == "verified_correction":
        # The verified change tells us something about the input, not why it
        # failed. In particular a successful revision alone is not proof of a typo.
        changed = {"TARGET_NOT_FOUND": "target_label_difference",
                   "QUERY_NOT_FOUND": "phrase_difference",
                   "UNKNOWN_TICKET_CATEGORY": "category_label_difference",
                   "DOCUMENT_NOT_FOUND": "input_binding", "MODULE_NOT_FOUND": "input_binding",
                   "DATASET_NOT_FOUND": "input_binding"}.get(code)
        if changed:
            yield Check(changed, "reviewed_change", "supported",
                        "revised_input_verified_resource_change_possible")


def _assessment(candidate, timeline, observed, case):
    evidence = []
    for check in (*timeline, *observed):
        if check.key != candidate["key"]:
            continue
        item = asdict(check)
        del item["key"]
        item["source"] = "local_check" if check in observed else "timeline"
        item["refs"] = list(case["evidence_refs"])
        if check.test in {"reviewed_change", "same_step_retry", "resource_content", "controlled_comparison"}:
            item["refs"].append(case["follow_up_ref"])
        elif check.test == "history" or check.test.startswith("supervisor_"):
            item["refs"].extend(case["context_refs"])
            if "preceding_event_ref" in case:
                item["refs"].append(case["preceding_event_ref"])
        evidence.append(item)
    if not evidence:
        evidence.append({"test": "available_evidence", "result": "unresolved", "source": "timeline",
                         "basis": _LIMITS.get(case["code"], "no_discriminating_observation"),
                         "refs": list(case["evidence_refs"])})
    states = {e["result"] for e in evidence}
    if "conflict" in states or ("contradicted" in states and states & {"confirmed", "supported"}):
        verdict = "conflict"
    else:
        verdict = next((s for s in ("confirmed", "contradicted", "supported") if s in states), "unresolved")
    return {**candidate, "verdict": verdict, "checks": evidence}


def _diagnosis(case, observed):
    timeline = list(_timeline_checks(case))
    assessments = [_assessment(c, timeline, observed, case) for c in case["candidates"]]
    proofs = [a for a in assessments if a["verdict"] == "confirmed"]
    conflict = any(a["verdict"] == "conflict" for a in assessments)
    # Confirm a narrowly defined failure mechanism, never an inferred intention.
    # A changed resource confounds attribution of success to the correction.
    confounded = any(c.test == "resource_content" and c.result == "supported" for c in observed)
    if conflict or len(proofs) > 1:
        status = "conflicting_evidence"
    elif confounded:
        status = "confounded"
    elif len(proofs) == 1:
        status = "confirmed"
    else:
        status = "insufficient_evidence"
    if status != "confirmed":
        for assessment in proofs:
            assessment["verdict"] = "supported"
    report = {k: v for k, v in case.items() if k not in ("status", "candidates")}
    report.update(status=status, diagnosis_confirmed=status == "confirmed",
                  cause=None, assessments=assessments)
    if report["diagnosis_confirmed"]:
        winner, = proofs
        proof = next(c for c in winner["checks"] if c["result"] == "confirmed")
        report["cause"] = {"key": winner["key"], "mechanism": proof["basis"],
                           "scope": "supervisor_stop" if case["origin"] == "supervisor"
                           else "observed_input"}
    return report


class RootCauseEngine:
    """Offline analysis. Saved alternatives must equal the independently generated set."""

    def __init__(self, registry, *, extensions=None):
        self._generator = HypothesisEngine(registry, extensions=extensions)

    def diagnose(self, evidence, hypotheses=None):
        return self._analyze(evidence, hypotheses, {})

    def _analyze(self, evidence, hypotheses, observed):
        # This is a pairing/consistency check, not authentication of external logs.
        previous = self._generator.generate(evidence)
        if hypotheses is not None and _snapshot(hypotheses)[1] != _snapshot(previous)[1]:
            raise InvalidEvidence("Hypotheses do not match the evidence and installed contracts")
        cases = [_diagnosis(case, observed.get(case["evidence_refs"][0], ()))
                 for case in previous["incidents"]]
        counts = Counter(c["status"] for c in cases)
        return {"schema_version": 1, "kind": "root_cause_diagnosis", "execution_authorized": False,
                "summary": {"records": previous["summary"]["records"], "events": previous["summary"]["events"],
                            "incidents": len(cases), "confirmed": counts["confirmed"],
                            "insufficient_evidence": counts["insufficient_evidence"],
                            "conflicting_evidence": counts["conflicting_evidence"],
                            "confounded": counts["confounded"]},
                "incidents": cases}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--hypotheses", type=Path, help="Cross-check a saved Phase 6C report")
    parser.add_argument("--output", type=Path, help="Create a new JSON file outside the workspace")
    args = parser.parse_args(argv)
    from .domains import build_coordinator
    config = Config.from_env()
    registry = build_coordinator(config).executor.validator.registry
    try:
        prior = load_evidence(args.hypotheses) if args.hypotheses else None
        if args.hypotheses and type(prior) is not dict:
            raise InvalidEvidence("Invalid hypotheses")
        report = RootCauseEngine(registry).diagnose(load_evidence(args.evidence), prior)
    except (OSError, ValueError, OverflowError, RecursionError):
        parser.error("Expected consistent Phase 6B evidence and matching Phase 6C hypotheses")
    output = json.dumps(report, allow_nan=False, indent=2)
    if args.output:
        try:
            with open_report(args.output, config.workspace, reserved=(args.evidence, args.hypotheses)) as stream:
                stream.write(output + "\n")
        except (OSError, ValueError, RuntimeError):
            parser.error("Use a new, separate JSON destination outside the workspace")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
