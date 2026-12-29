"""8C. A closed list of reversible argument edits for supervised, read-only calls."""
from dataclasses import dataclass
import re
from secrets import token_hex

from .causal_checks import PROBES
from .execution import ExecutionApproval
from .graph_maintenance import snapshot
from .recovery_ranking import CHECKS, dataset_pin
from .reviewed_repair import _digest, _require, _revise, _validate
from .strategy_rules import RULES
from .verification import key
from .work_adapters import READS


@dataclass(frozen=True)
class Boundary:
    contract: str
    code: str
    field: str
    action: str
    proof: str


# A new contract or changed risk surface needs an explicit review before enrollment.
LIMITS = {
    ("data_science", "train_classifier", 1): Boundary(
        "0fa34df621af3516c92b6432fe99d5e437701a8f96c2616a928f2897ce6b9a7a",
        "TARGET_NOT_FOUND", "target", "use_observed_header", "classification_holdout"),
    ("software_engineering", "check_python_syntax", 1): Boundary(
        "3a552f90b506866aa38c10a16b09523ea983b948f286d263efdd84e2bb3abadc",
        "PYTHON_SYNTAX_ERROR", "source", "close_inline_delimiters", "syntax_tree"),
    ("research_assistant", "search_document", 1): Boundary(
        "153c5f49d750b0f32ac261028ecd347f683509566416cecf765d967f1cc0756f",
        "QUERY_NOT_FOUND", "query", "use_observed_phrase", "local_line_citations"),
    ("business_automation", "route_ticket", 1): Boundary(
        "cec2b180298f36d00ce1cd0d56a0d286630a4abc9c7f4c02a937f71bc67d704b",
        "UNKNOWN_TICKET_CATEGORY", "category", "use_observed_policy_key", "ticket_policy_match"),
}


def narrow(field, old, new):
    """A smaller set than the human-reviewed strategy catalog."""
    if not (type(old) is str and type(new) is str and old != new and old.isprintable()
            and new.isprintable() and old.isascii() and new.isascii()):
        return False
    if field == "target":
        return old.lower() == new.lower()
    if field == "source":
        return new.startswith(old) and bool(re.fullmatch(r"[])}]{1,8}", new[len(old):]))
    if field == "query":
        return old.lower().split() == new.lower().split()
    if field == "category":
        return (old.replace("-", "_") == new.replace("-", "_")
                and sum(a != b for a, b in zip(old, new, strict=True)) == 1)
    return False


def checked_plan(session, plan, objective, approval):
    flow = session._flow
    _require(type(approval) is ExecutionApproval and type(approval.plan_sha256) is str
             and type(approval.approved_steps) is tuple and not approval.approved_steps
             and type(approval.dependencies_reviewed) is bool and approval.recovery is None,
             "original_read_approval_required")
    report = session.service.executor.validator.validate(
        plan, objective=objective, expected_sha256=approval.plan_sha256)
    _require(report["status"] == "valid" and not report["reviews"], "plan_not_eligible")
    p = report["plan"]
    _require(len(p["steps"]) == len(p["tasks"]) == 1 and not p["constraints"]
             and not p["dependency_review_required"] and not p["constraint_review_required"],
             "single_read_only")
    step = p["steps"][0]
    limit = LIMITS.get(key(step))
    _require(limit and step["contract_hash"] == limit.contract and step["permission"] == "read"
             and step["approval_required"] is False and not step["depends_on"]
             and session.service.verifier.supports(step) and session.service.recovery.supports(step),
             "contract_not_enrolled")
    _require(flow._limit == 1 and flow._budget.max_calls >= 2 and flow._budget.max_seconds > 0
             and session.service.memory is None, "incompatible_limits")
    if limit.field == "target":
        _require(step["arguments"]["file_name"].lower().endswith(".csv"), "manual_format")
    return p


def offer(session, p, approval, ttl):
    """An explicit, approved local preflight. No dispatch, model call or graph write."""
    flow = session._flow
    step, = p["steps"]
    k = key(step)
    limit = LIMITS[k]
    signature = (*k, limit.code)
    probe, rule, check = PROBES[signature], RULES[signature], CHECKS[k]
    _require(not rule.manual and (rule.field, rule.action, check.proof) ==
             (limit.field, limit.action, limit.proof), "contract_not_enrolled")
    args = step["arguments"]
    cfg = flow._config
    observed = None
    if probe.resource == "dataset":
        observed = dataset_pin(cfg, step)
        _require(observed is not None, "input_unavailable")
    elif probe.resource != "inline":
        reader, = (r for r in READS if r.key == k)
        _, pin = reader._load(cfg.workspace, args)
        observed = pin.sha256
    evidence = check.load(cfg, args, observed)
    old = args[limit.field]
    options = rule.generate(old, evidence.choices, evidence.text)
    _require(len(options) == 1, "no_unique_edit")
    new, = options
    _require(narrow(limit.field, old, new), "manual_edit_only")
    probe.compare(old, new, evidence)
    detail = {}
    if check.validate_local:
        local = check.validate_local(evidence.text, dict(args, **{limit.field: new}))
        detail = {k: local[k] for k in ("queue", "response_hours", "matching_lines") if k in local}
    revised = _validate(session.service.executor.validator, _revise(p, 0, limit.field, new))
    _require(revised["status"] == "valid" and not revised["reviews"], "revised_review_required")
    history = snapshot(session.graph)
    pin = evidence.artifact
    _require((pin is None and probe.resource == "inline") or (pin and pin.unchanged()), "input_changed")
    scope = dict(schema_version=1, policy="single_local_edit_v1", nonce=token_hex(24),
                 execution_authorized=False, ttl_seconds=ttl, domain=k[0], capability=k[1],
                 contract_version=k[2], contract_hash=limit.contract, failure_code=limit.code,
                 change=dict(step_id=step["id"], field=limit.field, old=old, new=new),
                 action=limit.action, expected_proof=limit.proof, local_check=probe.condition,
                 original_plan_sha256=approval.plan_sha256, dependencies_reviewed=approval.dependencies_reviewed,
                 revised_plan=revised["plan"], revised_plan_sha256=revised["plan_sha256"],
                 input_sha256=pin.sha256 if pin else None, local_preview=detail,
                 snapshot_sha256=history.digest, window=session.window, total_seconds_limit=flow._budget.max_seconds,
                 max_calls=2, max_retries=0, max_replans=1)
    return scope, pin


def match_review(session, result, scope):
    """Return the private continuation digest only if the independently approved scope matches."""
    review = result["review"]
    first = result["strategy_selection"]["advice"]
    fresh = session._review(result)
    _require(_digest(fresh) == _digest(first), "assessment_changed")
    _require(fresh["route"] == "review_correction" and fresh["execution_authorized"] is False,
             "recommendation_withheld")
    local, past = fresh["local"], fresh["history"]
    _require(past["snapshot_sha256"] == scope["snapshot_sha256"] and past["window"] == scope["window"]
             and past["quality"] == "corroborated" and not past["reasons"]
             and past["current_verified"] == past["current_resolved"] >= 4
             and past["verified_contexts"] >= 2 and past["matching_verified"] >= 1
             and past["support_score"] >= 0.5
             and past["retained_failures"] == past["retained_conflicts"] == past["retained_inconclusive"] == 0,
             "history_not_eligible")
    _require(fresh["recommendation"] == dict(action=scope["action"], option=1,
                                             separate_approval_required=True)
             and fresh["domain"] == scope["domain"] and fresh["capability"] == scope["capability"]
             and fresh["code"] == scope["failure_code"] and local["check"] == scope["local_check"]
             and local["action"] == scope["action"] and local["proof_required"] == scope["expected_proof"]
             and len(local["candidates"]) == local["required_calls"] == local["attempts"] == 1
             and local["blocked_steps"] == local["rejected_count"] == 0, "candidate_not_eligible")
    # Compare the entire continuation including IDs, permitted budget and protected hashes.
    step = scope["change"]["step_id"]
    expected = {k: scope[k] for k in ("schema_version", "execution_authorized", "original_plan_sha256",
                "failure_code", "change", "revised_plan", "revised_plan_sha256", "expected_proof",
                "input_sha256", "max_replans", "max_retries", "total_seconds_limit")}
    expected.update(index=0, revision_number=1, option=1, reused=[], retry_steps=[],
                    failed_run=result["runs"][0]["run_id"], step_mapping={step: step},
                    remaining_plan=scope["revised_plan"], remaining_plan_sha256=scope["revised_plan_sha256"],
                    remaining_calls=session._flow._budget.max_calls - 1,
                    protected_sha256=[scope["input_sha256"]] if scope["input_sha256"] else [])
    _require(_digest(review) == _digest(expected) == result["review_sha256"]
             and result["calls"] == len(result["runs"]) == 1 and result["retries"] == result["replans"] == 0,
             "scope_mismatch")
    return result["review_sha256"]


def confirmed(result, scope):
    """Preserve the original workflow verdict even if a downstream observer is unavailable."""
    if not result.get("verified") or result["status"] != "verified":
        return False
    audit = result["audit"]
    incident, = result["causal_evidence"]["incidents"]
    proof, = audit["checks"]
    return (result["calls"] == 2 and result["retries"] == 0 and result["replans"] == 1
            and result["graph"]["status"] == "recorded" and audit["status"] == "passed"
            and proof["status"] == "passed" and proof["corrected"] is True
            and proof["proof"] == incident["proof"] == scope["expected_proof"]
            and incident["step"] == proof["step_id"] == scope["change"]["step_id"]
            and incident["action"] == scope["action"] and incident["code"] == scope["failure_code"]
            and incident["verdict"] == "local_effect" and incident["outcome"] == "verified_revision"
            and result["strategy_selection"]["advice"]["route"] == "complete")
