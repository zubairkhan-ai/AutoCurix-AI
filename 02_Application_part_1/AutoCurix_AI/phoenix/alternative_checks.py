"""8D. Evaluate bounded alternatives on the same local evidence, without dispatch."""
import ast
from itertools import combinations

from .autonomy_policy import LIMITS
from .causal_checks import PROBES
from .failure_ontology import observe, require
from .ingestion import DatasetStore
from .recovery_audit import replay
from .recovery_ranking import CHECKS, _distance
from .reviewed_repair import _digest, _remaining, _revise, _validate
from .strategy_policy import _binding, _load
from .strategy_rules import MAX_OPTIONS, RULES
from .verification import key


def _target(cfg, args, evidence, value):
    frame, _ = DatasetStore(cfg).load(args["file_name"])
    require(tuple(frame.columns) == evidence.choices and evidence.artifact.unchanged())
    series = frame[value].dropna()
    classes = int(series.nunique())
    facts = dict(nonempty_rows=len(series), distinct_labels=classes,
                 missing_rows=len(frame) - len(series))
    return facts, frozenset(), "insufficient_classes" if classes < 2 else None


def _syntax(cfg, args, evidence, value):
    # Static checks only. No module import, interpretation or execution of user code.
    old = args["source"]
    require(value.startswith(old) and 1 <= len(value) - len(old) <= 8
            and set(value[len(old):]) <= set(")]}"))
    tree = ast.parse(value)
    return dict(closers_added=len(value)-len(old), statements=len(tree.body)), frozenset(), None


def _search(cfg, args, evidence, value):
    check = CHECKS[("research_assistant", "search_document", 1)]
    result = check.validate_local(evidence.text, dict(args, query=value))
    term = value.casefold()
    lines = frozenset(n for n, line in enumerate(evidence.text.splitlines(), 1) if term in line.casefold())
    require(len(lines) == result["matching_lines"] > 0)
    return dict(lines=len(lines), citations=len(result["citations"])), lines, None


def _route(cfg, args, evidence, value):
    check = CHECKS[("business_automation", "route_ticket", 1)]
    data = check.validate_local(evidence.text, dict(args, category=value))
    require(data["dispatched"] is False and data["ticket"] == args["ticket"]
            and data["category"] == value and data["queue"] and 1 <= data["response_hours"] <= 720)
    # No ticket identifier, policy contents or queue name in the report.
    return dict(queue_resolved=True, dispatched=False), frozenset(), None


TRIALS = {("data_science", "train_classifier", 1): _target,
          ("software_engineering", "check_python_syntax", 1): _syntax,
          ("research_assistant", "search_document", 1): _search,
          ("business_automation", "route_ticket", 1): _route}


def frontier(options, line_sets):
    """Strict Pareto dominance uses set inclusion, never the size of unrelated citations."""
    viable = [o for o in options if o["status"] == "feasible"]
    ids = {o["option"] for o in viable}
    require(len(ids) == len(viable) <= MAX_OPTIONS and ids == set(line_sets))
    dominated, pairs = set(), []
    for a, b in combinations(viable, 2):
        i, j = a["option"], b["option"]
        left, right = line_sets[i], line_sets[j]
        x, y = (a["calls"], a["edits"]), (b["calls"], b["edits"])
        winner = None
        if left == right and x == y:
            relation = "tied"
        elif left >= right and all(u <= v for u, v in zip(x, y)):
            relation, winner = "dominates", i
            dominated.add(j)
        elif right >= left and all(u >= v for u, v in zip(x, y)):
            relation, winner = "dominates", j
            dominated.add(i)
        else:
            relation = "different_citations" if left != right else "tradeoff"
        pairs.append(dict(left=i, right=j, relation=relation, winner=winner,
                          shared=len(left & right), left_only=len(left-right), right_only=len(right-left)))
    return sorted(ids - dominated), pairs


def _inputs(session, current):
    flow = session._flow
    rank = flow._rankings[-1]
    require(_digest(rank) == _digest(current["rankings"][-1]) and not rank["execution_authorized"])
    case, = (c for c in observe(flow, current) if c.origin == "tool" and c.segment == len(flow._runs)-1
             and c.code == rank["code"] and c.references == tuple(rank["evidence_refs"]))
    require(case.diagnosis == "confirmed")
    index = len(flow._proofs)
    step = flow._full["steps"][index]
    k = key(step)
    limit = LIMITS[k]
    require(step["id"] == case.step and step["contract_hash"] == limit.contract == case.contract
            and limit.code == case.code and step["permission"] == "read"
            and step["approval_required"] is False and CHECKS[k].proof == limit.proof)
    probe, check = PROBES[(*k, case.code)], CHECKS[k]
    prior = None
    if current["status"] == "review_required":
        review = current["review"]
        bound, row, cost = _binding(flow, case, review)
        require(step == bound and cost == len(flow._full["steps"]) - index)
        fresh = session._review(current)
        require(_digest(fresh) == _digest(current["strategy_selection"]["advice"])
                and fresh["route"] not in ("stop", "no_advice"))
        evidence = _load(flow, step, row["outcome"], probe, check, review)
        past = fresh["history"]
        prior = {k: past[k] for k in ("current_verified", "verified_contexts", "matching_verified",
                                      "retained_failures", "retained_conflicts", "retained_inconclusive")}
        prior["advice"] = fresh["route"]
    else:
        # A tied search has already stopped. Never manufacture a pending review,
        # count that committed run as history, or permit a choice through resume.
        require(current["reason"] == rank["reason"] == "ambiguous_ranking"
                and rank["status"] == "withheld" and probe.resource == "document")
        run = flow._runs[-1]
        require(run["execution_authorized"] is True and run["reason"] == "tool_failed")
        row, = (r for r in run["steps"] if r["step_id"] == run["failed_step_id"])
        require(row["status"] == "failed" and row["capability"] == step["capability"]
                and row["outcome"]["failure_code"] == case.code)
        observed = flow._observations.fingerprints[row["outcome"]["failure_id"]]
        evidence = check.load(flow._config, step["arguments"], observed)
        require(evidence.artifact.sha256 == observed)
    require(row["attempts"] == 1 and all(p.unchanged() for p in flow._pins))
    return case, index, step, rank, probe, evidence, prior


def _validate_branch(flow, index, field, value, calls):
    validator = flow.service.executor.validator
    revised = _validate(validator, _revise(flow._full, index, field, value))
    suffix = _validate(validator, _remaining(revised["plan"], index, validator))
    require(len(suffix["plan"]["steps"]) == calls and flow._available().max_calls >= calls)
    require(all(flow.service.recovery.supports(s) and s["permission"] == "read"
                and not s["approval_required"] for s in suffix["plan"]["steps"]))
    replay(flow.service, revised["plan"], flow._proofs, flow._corrected, prefix=True)
    return revised["plan_sha256"], suffix["plan_sha256"], revised["plan"]["objective"]


def evaluate(session, current):
    """Build all branches or withhold the comparison. Never promote a surviving subset."""
    flow = session._flow
    case, index, step, rank, probe, evidence, prior = _inputs(session, current)
    k, args = key(step), step["arguments"]
    rule = RULES[(*k, case.code)]
    limit = LIMITS[k]
    require((rule.action, rule.field) == (limit.action, limit.field) and not rule.manual)
    old = args[rule.field]
    values = rule.generate(old, evidence.choices, evidence.text)
    draft, = (d for d in flow._observations.strategies(include_values=True)["incidents"]
              if d["evidence_refs"] == rank["evidence_refs"])
    require(draft["status"] == "suggested" and 1 <= len(values) <= MAX_OPTIONS
            and len(set(values)) == len(values)
            and values == tuple(o["proposed_value"] for o in draft["options"]))
    calls = len(flow._full["steps"]) - index
    options, sets, literals = [], {}, []
    for i, (value, item) in enumerate(zip(values, rank["options"], strict=True), 1):
        require(item["option"] == i and item["action"] == rule.action and item["risk"] == CHECKS[k].risk)
        if item["status"] == "rejected":
            options.append(dict(option=i, status="rejected", reason="earlier_validation"))
            continue
        require(item["status"] == "eligible" and item["required_calls"] == calls
                and item["edit_distance"] == _distance(old, value))
        probe.compare(old, value, evidence)
        full, suffix, objective = _validate_branch(flow, index, rule.field, value, calls)
        if rank.get("option") == i:
            review = current["review"]
            require(review["change"]["new"] == value and review["revised_plan_sha256"] == full
                    and review["remaining_plan_sha256"] == suffix)
        facts, lines, veto = TRIALS[k](flow._config, args, evidence, value)
        require(item["supporting_lines"] == (len(lines) if rule.needs_text else None))
        options.append(dict(option=i, status="rejected" if veto else "feasible", reason=veto,
                            calls=calls, edits=item["edit_distance"], facts=facts))
        if not veto:
            sets[i] = lines
            literals.append(dict(option=i, value=value, proposed_objective=objective, execution_authorized=False))
    best, pairs = frontier(options, sets)
    require(all(p.unchanged() for p in flow._pins)
            and (not evidence.artifact or evidence.artifact.unchanged()))
    review_option = rank.get("option")
    if prior is not None:
        require(_digest(session._review(current)) == _digest(current["strategy_selection"]["advice"]))
    if not best:
        route = "no_viable_option"
    elif prior is None or len(best) != 1 or best[0] != review_option:
        route = "clarify"
    elif prior["advice"] == "investigate_history":
        route = "investigate_history"
    elif prior["advice"] != "review_correction":
        route = "inspect"
    else:
        route = "supported_review"
    public = dict(status="compared", domain=case.domain, capability=case.capability, code=case.code,
                  action=rule.action, field=rule.field, proof=limit.proof, risk=CHECKS[k].risk,
                  condition=probe.condition, unchanged_passes=False, route=route, segment=case.segment,
                  prefix_checks=index, blocked_steps=len(case.blocked), options=options, frontier=best,
                  pairs=pairs, prior=prior, original_offer=review_option, execution_authorized=False)
    return public, literals
