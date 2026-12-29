"""Phase 8A. Paired checks on a single reviewed field in an audited in-process workflow."""
import ast
from dataclasses import dataclass
from typing import Callable

from .failure_ontology import require
from .recovery_ranking import CHECKS, dataset_pin
from .reviewed_repair import _digest, _revise
from .strategy_rules import RULES
from .verification import key


@dataclass(frozen=True)
class Probe:
    condition: str
    resource: str
    accepts: Callable

    def compare(self, original, revised, context):
        """Evaluate a versioned, pure predicate twice on the same immutable evidence."""
        require(type(original) is str and type(revised) is str and original != revised)
        a = self.accepts(original, context)
        b = self.accepts(revised, context)
        require(a is False and b is True)
        return a, b


def _member(value, evidence):
    return value in evidence.choices


def _parse(value, evidence):
    # Only parse bounded inline source. A parser limit is not a syntax verdict.
    require(0 < len(value) <= 1000)
    try:
        ast.parse(value)
    except SyntaxError:
        return False
    return True


def _literal(value, evidence):
    require(value.strip() and len(value) <= 160 and len(evidence.text) <= 262144)
    term = value.casefold()
    return any(term in line.casefold() for line in evidence.text.splitlines())


# Closed, versioned dispatch. Registry data and graph labels cannot supply executable code.
PROBES = {
    **{("data_science", name, 1, "TARGET_NOT_FOUND"):
       Probe("exact_target_present", "dataset", _member)
       for name in ("train_classifier", "train_regressor", "automl_search", "preprocess_dataset")},
    ("software_engineering", "check_python_syntax", 1, "PYTHON_SYNTAX_ERROR"):
        Probe("static_parse_succeeds", "inline", _parse),
    ("research_assistant", "search_document", 1, "QUERY_NOT_FOUND"):
        Probe("literal_line_found", "document", _literal),
    ("business_automation", "route_ticket", 1, "UNKNOWN_TICKET_CATEGORY"):
        Probe("policy_key_present", "policy", _member),
}


def _endpoints(flow, case, rule, check):
    """Join original step, reviewed change and actual next dispatch across suffix renumbering."""
    i = case.segment
    rev = flow._changes[i]
    index = rev["index"]
    before = flow._original if i == 0 else flow._changes[i-1]["revised_plan"]
    prior_plan = flow._original if i == 0 else flow._changes[i-1]["remaining_plan"]
    old = before["steps"][index]
    after = rev["revised_plan"]
    new = after["steps"][index]
    change = rev["change"]
    field = rule.field
    require(old["id"] == case.step and old["permission"] == "read"
            and old["contract_hash"] == case.contract
            and key(old) == (case.domain, case.capability, case.version)
            and case.verification == rev["expected_proof"] == check.proof
            and case.diagnosis == "confirmed" and case.cause == rule.cause
            and case.mechanism == rule.mechanism and case.strategy == rule.action)
    require(rev["revision_number"] == i + 1 and _digest(rev) == flow._approved[i]
            and rev["failure_code"] == case.code
            and change == dict(step_id=case.step, field=field, old=old["arguments"][field],
                               new=new["arguments"][field])
            and _digest(_revise(before, index, field, change["new"])) == _digest(after)
            and _digest(after) == rev["revised_plan_sha256"])
    prior = flow._runs[i]
    following = flow._runs[i+1]
    local_id = case.step if i == 0 else flow._changes[i-1]["step_mapping"][case.step]
    failed, = (row for row in prior["steps"] if row["step_id"] == local_id)
    outcome = failed["outcome"]
    require(prior["execution_authorized"] is True and following["execution_authorized"] is True
            and prior["run_id"] == rev["failed_run"] and prior["failed_step_id"] == local_id
            and prior["plan_sha256"] == _digest(prior_plan)
            and prior["reason"] == "tool_failed" and failed["status"] == "failed"
            and outcome["failure_code"] == case.code and failed["capability"] == case.capability
            and following["plan_sha256"] == rev["remaining_plan_sha256"] == _digest(rev["remaining_plan"]))
    proof = flow._proofs[index]
    step = rev["remaining_plan"]["steps"][0]
    row = following["steps"][0]
    require(proof.run == following["run_id"] and proof.record == row and proof.step == step
            and row["step_id"] == step["id"] == rev["step_mapping"][case.step]
            and key(step) == key(old) and step["contract_hash"] == case.contract
            and _digest(step["arguments"]) == _digest(new["arguments"])
            and row["status"] == "succeeded" and row["outcome"]["status"] == "ok"
            and row["verification"]["status"] == "passed" and row["verification"]["code"] == check.proof)
    return old, new, rev, failed, row


def _context(flow, probe, check, old, rev, outcome, row):
    """Use the approved source and original content identity. Never read a path from a report."""
    cfg = flow._config
    digest = rev["input_sha256"]
    args = old["arguments"]
    if probe.resource == "inline":
        require(digest is None)
        return check.load(cfg, args, None)
    require(digest and digest in rev["protected_sha256"])
    if probe.resource == "dataset":
        observed = dataset_pin(cfg, old)
        require(observed and observed.sha256 == digest and observed in flow._pins)
    else:
        observed = flow._observations.fingerprints[outcome["failure_id"]]
        require(observed == digest == row["verification"]["sha256"]
                == row["outcome"]["result"]["sha256"])
    evidence = check.load(cfg, args, observed)
    require(evidence.artifact in flow._pins and evidence.artifact.sha256 == digest)
    return evidence


def paired_check(flow, case):
    """Return only a named predicate and boolean contrast. The surrounding verifier owns success."""
    signature = case.domain, case.capability, case.version, case.code
    rule, probe = RULES.get(signature), PROBES.get(signature)
    check = CHECKS.get(signature[:3])
    require(rule and not rule.manual and probe and check and case.outcome == "verified_revision")
    old, new, rev, failed, passed = _endpoints(flow, case, rule, check)
    for row in (failed, passed):
        require(type(row["attempts"]) is int and row["attempts"] == 1 + len(row.get("prior_failures", [])))
    if failed["attempts"] != 1 or passed["attempts"] != 1:
        return None  # Additional retries are a competing explanation of the outcome.
    failure = failed["outcome"]
    evidence = _context(flow, probe, check, old, rev, failure, passed)
    a, b = old["arguments"][rule.field], new["arguments"][rule.field]
    if rule.choices_key:
        require(evidence.choices == tuple(failure["evidence"][rule.choices_key]))
    require(b in rule.generate(a, evidence.choices, evidence.text))
    original, revised = probe.compare(a, b, evidence)
    if check.validate_local:
        expected = check.validate_local(evidence.text, new["arguments"])
        actual = passed["outcome"]["result"]
        require(_digest(dict(expected, sha256=rev["input_sha256"])) == _digest(actual))
    if evidence.artifact:
        require(evidence.artifact.unchanged())
    return dict(field=rule.field, condition=probe.condition, original=original, revised=revised,
                control="same_resource_bytes" if evidence.artifact else "same_static_parser",
                other_arguments_unchanged=True, proof=check.proof, revision=rev["revision_number"])
