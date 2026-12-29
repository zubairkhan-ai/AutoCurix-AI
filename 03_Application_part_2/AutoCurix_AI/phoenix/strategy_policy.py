"""Phase 8B. Compare already eligible choices without approving or executing any of them."""
from dataclasses import replace

from .causal_checks import PROBES
from .failure_ontology import identifier, require
from .graph_maintenance import snapshot
from .graph_reasoning import _identity
from .knowledge_quality import _catalog, _issues, consolidate
from .recovery_audit import check_revision
from .recovery_ranking import CHECKS, _distance, _support, dataset_pin
from .reviewed_repair import _digest, _remaining
from .strategy_rules import RULES
from .verification import key


# Explicit impact checks for each permitted class of edit. Unknown pairs abstain.
_REVIEW = {
    ("label_change", "exact_target_present"): "confirm_intended_target",
    ("source_edit", "static_parse_succeeds"): "inspect_expression_semantics",
    ("literal_change", "literal_line_found"): "compare_literal_citations",
    ("label_change", "policy_key_present"): "confirm_policy_and_queue",
}


class HistoryChanged(ValueError):
    """The evidence snapshot changed during a review. Discard both interpretations."""


def advice(route, reason, **details):
    return dict(route=route, reason=reason, recommendation=None, execution_authorized=False, **details)


def _context_key(facts, blocked):
    # Match 7C's definition. Neither a file identity nor a claim of independent samples.
    return identifier(sorted(facts), sorted(blocked))


def history(observer, case, prior):
    """Join a checked 7C group to an exact evidence context. Never pool other domains."""
    source = snapshot(observer.graph)
    if prior is not None:
        if prior["snapshot_sha256"] != source.digest:
            raise HistoryChanged()
        require(prior["execution_authorized"] is False and
                all(batch[0][0].workflow != case.workflow for _, batch in source.workflows))
    else:
        # A stopped read without retry permission can only inform a resource check.
        # The current workflow has already been recorded. Its incident must have no
        # attempt in this group and no later committed workflow may influence it.
        require(case.strategy is None and not case.attempted and case.segment == 0
                and case.code == "TEMPORARY_EXECUTION" and case.condition not in (None, "unspecified"))
        _, newest = source.workflows[0]
        require(len(newest) == 1 and newest[0][0] == case)
        case = replace(case, strategy="retry_temporary")
    registry = observer.service.executor.validator.registry
    catalog = _catalog(registry)
    require(not any(_issues(case, catalog)))
    audit = consolidate(source, registry, window=observer.window)
    require(audit["catalog_sha256"] == identifier(sorted(catalog.items())))
    uid = identifier(_identity(case))
    group = next((g for g in audit["groups"] if g["group_id"] == uid), None)
    result = dict(group_id=uid, snapshot_sha256=source.digest,
                  window=observer.window, quality="withheld", reasons=["no_matching_history"],
                  verified_contexts=0, matching_verified=0, current_verified=0,
                  current_resolved=0, retained_failures=0, retained_inconclusive=0,
                  retained_conflicts=0, support_score=None)
    if group:
        current, all_counts = group["current"], group["retained"]["counts"]
        context = _context_key(case.facts, case.blocked)
        matching = set()
        for _, batch in source.workflows[:observer.window]:
            for other, bucket, _ in batch:
                if (bucket == "verified" and _identity(other) == _identity(case)
                        and other.facts and not any(_issues(other, catalog))
                        and _context_key(other.facts, other.blocked) == context):
                    matching.add(other.workflow)
        result.update(quality=group["quality"], reasons=group["reasons"],
                      verified_contexts=group["verified_contexts"], matching_verified=len(matching),
                      current_verified=current["counts"]["verified"],
                      current_resolved=current["resolved_attempts"], support_score=current["support_score"],
                      retained_failures=all_counts["failed"], retained_inconclusive=all_counts["inconclusive"],
                      retained_conflicts=all_counts["conflict"])
    if prior is not None:
        require(prior["group_id"] == uid and prior["quality"] == result["quality"]
                and prior["reasons"] == result["reasons"] and prior["policy"] == audit["policy"]
                and prior["current_workflows"] == (group["current"]["workflows"] if group else 0)
                and prior.get("verified_contexts", 0) == result["verified_contexts"])
    return result


def _binding(flow, case, review):
    """Verify the failed segment, original identifiers, review token and exact continuation."""
    internal, token = flow._pending
    require(_digest(internal) == token == _digest(review) and review["execution_authorized"] is False)
    index, run = review["index"], flow._runs[-1]
    step = flow._full["steps"][index]
    local_id = case.step if not case.segment else flow._changes[-1]["step_mapping"][case.step]
    require(index == len(flow._proofs) and step["id"] == case.step and step["contract_hash"] == case.contract
            and key(step) == (case.domain, case.capability, case.version)
            and case.segment == len(flow._changes) == len(flow._runs) - 1
            and case.outcome == "pending" and not case.attempted and case.diagnosis == "confirmed"
            and review["revision_number"] == case.segment + 1
            and review["failure_code"] == case.code and review["failed_run"] == run["run_id"]
            and run["execution_authorized"] is True and run["reason"] == "tool_failed"
            and local_id == run["failed_step_id"] and flow.service.recovery.supports(step))
    row, = (r for r in run["steps"] if r["step_id"] == local_id)
    require(row["status"] == "failed" and row["outcome"]["failure_code"] == case.code
            and row["outcome"]["retryable"] is False and row["capability"] == case.capability)
    revised = check_revision(flow.service, flow._full, index, review)
    remaining = _remaining(revised, index, flow.service.executor.validator)
    require(_digest(remaining) == review["remaining_plan_sha256"] == _digest(review["remaining_plan"])
            and remaining["steps"][0]["id"] == review["step_mapping"][case.step]
            and all(flow.service.recovery.supports(s) for s in remaining["steps"])
            and review["protected_sha256"] == [p.sha256 for p in flow._pins])
    return step, row, len(remaining["steps"])


def _load(flow, step, outcome, probe, check, review):
    digest = review["input_sha256"]
    if probe.resource == "inline":
        require(digest is None)
        observed = None
    elif probe.resource == "dataset":
        observed = dataset_pin(flow._config, step)
        require(observed in flow._pins and observed.sha256 == digest)
    else:
        observed = flow._observations.fingerprints[outcome["failure_id"]]
        require(observed == digest)
    evidence = check.load(flow._config, step["arguments"], observed)
    if probe.resource != "inline":
        require(digest and evidence.artifact in flow._pins and evidence.artifact.sha256 == digest)
    return evidence


def _candidates(flow, case, review):
    step, row, cost = _binding(flow, case, review)
    signature = (*key(step), case.code)
    probe, rule, check = PROBES[signature], RULES[signature], CHECKS[key(step)]
    args, change = step["arguments"], review["change"]
    rank = flow._rankings[-1]
    require(not rule.manual and (rule.action, rule.cause, rule.mechanism) ==
            (case.strategy, case.cause, case.mechanism)
            and rank["status"] == "recommended" and rank["execution_authorized"] is False
            and rank["domain"] == case.domain and rank["code"] == case.code
            and tuple(rank["evidence_refs"]) == case.references
            and rank["proof"] == review["expected_proof"] == check.proof
            and rank["field"] == change["field"] == rule.field
            and rank["option"] == review["option"] and type(review["option"]) is int)
    evidence = _load(flow, step, row["outcome"], probe, check, review)
    if rule.choices_key:
        require(evidence.choices == tuple(row["outcome"]["evidence"][rule.choices_key]))
    original = args[rule.field]
    values = rule.generate(original, evidence.choices, evidence.text)
    options = []
    for i, (value, item) in enumerate(zip(values, rank["options"], strict=True), 1):
        require(type(item["option"]) is int and item["option"] == i and item["action"] == rule.action
                and item["risk"] == check.risk and item["expected_check"] == rule.expected)
        if item["status"] == "rejected":
            continue
        # Countercheck each feasible literal on the same local evidence. This
        # predicts a predicate result, never execution success or operator intent.
        require(item["status"] == "eligible")
        probe.compare(original, value, evidence)
        hits = _support(evidence, check, args, rule.field, value)
        option = dict(option=i, required_calls=cost, edit_distance=_distance(original, value),
                      supporting_lines=hits if rule.needs_text else None)
        require(_digest(option) == _digest({k: item[k] for k in option}))
        options.append(option)
    best, = (o for o in options if o["option"] == review["option"])
    require(change["new"] == values[best["option"]-1])
    checks = [_REVIEW[check.risk, probe.condition]]
    if case.blocked:
        checks.append("review_dependent_steps")
    if cost == review["remaining_calls"]:
        checks.append("no_spare_calls")
    require(type(row["attempts"]) is int and row["attempts"] == 1 + len(row.get("prior_failures", [])))
    return dict(action=rule.action, field=rule.field, risk=check.risk, check=probe.condition,
                review_checks=checks,
                proof_required=check.proof, required_calls=cost, remaining_calls=review["remaining_calls"],
                blocked_steps=len(case.blocked), candidates=options, proposed_option=best["option"],
                rejected_count=len(values)-len(options), attempts=row["attempts"])


def _cost(option):
    return option["required_calls"], option["edit_distance"], -(option["supporting_lines"] or 0)


def dominant(options, proposed):
    """One option must be at least as good on every axis, and better on at least one per rival."""
    best, = (_cost(o) for o in options if o["option"] == proposed)
    for other in options:
        if other["option"] == proposed:
            continue
        alternative = _cost(other)
        if alternative == best or any(x > y for x, y in zip(best, alternative, strict=True)):
            return False
    return True


_CONFLICTS = frozenset({"incompatible_diagnoses", "mixed_outcomes", "incomplete_verification",
                        "negative_history", "uncertain_diagnosis"})


def _veto(past):
    return bool(_CONFLICTS.intersection(past["reasons"]) or past["retained_conflicts"]
                or past["retained_failures"] or past["retained_inconclusive"])


def choose(local, past):
    """Conservative ordering. No numeric benefit can cancel a veto or break a tradeoff."""
    details = dict(local=local, history=past)
    if _veto(past):
        return advice("investigate_history", "contradictory_or_incomplete", **details)
    if local["attempts"] != 1:
        return advice("inspect_candidate", "competing_attempts", **details)
    if not dominant(local["candidates"], local["proposed_option"]):
        return advice("clarify_choice", "option_tradeoff", **details)
    if past["quality"] != "corroborated" or past["reasons"]:
        return advice("inspect_candidate", past["reasons"][0] if past["reasons"] else "insufficient_history",
                      **details)
    if not past["matching_verified"]:
        return advice("check_context", "unseen_evidence_context", **details)
    decision = advice("review_correction", "current_and_prior_checks_agree", **details)
    decision["recommendation"] = dict(action=local["action"], option=local["proposed_option"],
                                      separate_approval_required=True)
    return decision


def pending(observer, case, review, prior):
    flow = observer._flow
    if not all(pin.unchanged() for pin in flow._pins):
        return advice("stop", "resource_changed")
    local = _candidates(flow, case, review)
    if not prior or "history_unavailable" in prior.get("reasons", ()):
        return advice("no_advice", "history_unavailable", local=local)
    try:
        past = history(observer, case, prior)
    except HistoryChanged:
        return advice("no_advice", "history_changed", local=local)
    if not all(pin.unchanged() for pin in flow._pins):
        return advice("stop", "resource_changed")
    budget = flow._available()
    require(budget.max_calls == local["remaining_calls"] >= local["required_calls"])
    return choose(local, past)


def stopped_read(observer, case):
    """A past retry can point to a resource problem. It never adds retry permission."""
    flow = observer._flow
    step = next(s for s in flow._original["steps"] if s["id"] == case.step)
    row = next(r for r in flow._runs[0]["steps"] if r["step_id"] == case.step)
    require(row["attempts"] == 1 and flow.service.recovery.eligible(step, row["outcome"]))
    past = history(observer, case, None)
    if _veto(past):
        return advice("investigate_history", "contradictory_or_incomplete", history=past)
    return advice("check_resource", "no_retry_authority", history=past)
