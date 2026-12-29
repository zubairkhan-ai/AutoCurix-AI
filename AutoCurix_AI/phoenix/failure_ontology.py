"""Phase 7A. Typed, value-free projection of supervised Phase 6 recovery evidence."""
from dataclasses import asdict, dataclass
import hashlib
import json
import re

from .hypothesis_input import _facts
from .recovery_ranking import CHECKS
from .reviewed_repair import _digest
from .strategy_rules import RULES

VERSION = 1
# Relations are directed and scoped to an observation. Sharing a cause across
# domains never makes a strategy or its proof valid for a different incident.
RELATIONS = {
    "observed": ("workflow", "incident"),
    "affected": ("incident", "capability"),
    "in_domain": ("capability", "domain"),
    "reported": ("incident", "failure"),
    "classified_as": ("incident", "category"),
    "supported_by": ("incident", "evidence"),
    "measured": ("incident", "fact"),
    "confirmed_cause": ("incident", "cause"),
    "demonstrated_by": ("cause", "mechanism"),
    "blocked_step": ("incident", "capability"),
    "considered": ("incident", "strategy"),
    "attempted": ("incident", "strategy"),
    "resulted_in": ("incident", "outcome"),
    "verified_by": ("outcome", "verification"),
    "followed_by": ("incident", "incident"),
}
_LABEL = re.compile(r"[a-zA-Z][a-zA-Z0-9_]{0,95}")
_ID = re.compile(r"[a-f0-9]{64}")
SUCCESS = ("verified_revision", "verified_retry")


def require(value):
    if not value:
        raise ValueError("Inconsistent failure graph evidence")


def identifier(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":"), sort_keys=True,
                                     allow_nan=False).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Incident:
    workflow: str
    position: int
    segment: int
    step: str
    contract: str
    version: int
    domain: str
    capability: str
    origin: str
    code: str
    category: str
    diagnosis: str
    cause: str | None
    mechanism: str | None
    condition: str | None
    facts: tuple[tuple[str, int | bool | str], ...]
    references: tuple[str, ...]
    blocked: tuple[tuple[str, str, int, str], ...]
    strategy: str | None
    attempted: bool
    outcome: str
    verification: str | None

    def __post_init__(self):
        for value in (self.domain, self.capability, self.origin, self.code, self.category, self.diagnosis):
            require(type(value) is str and _LABEL.fullmatch(value))
        for value in (self.cause, self.mechanism, self.condition, self.strategy, self.verification):
            require(value is None or type(value) is str and _LABEL.fullmatch(value))
        require(_ID.fullmatch(self.workflow) and _ID.fullmatch(self.contract))
        require(type(self.position) is int and 0 <= self.position < 128)
        require(type(self.segment) is int and 0 <= self.segment < 4)
        require(type(self.version) is int and self.version > 0)
        require(re.fullmatch(r"task_[1-9][0-9]?:" + re.escape(self.capability), self.step))
        require(1 <= len(self.references) <= 4 and len(set(self.references)) == len(self.references))
        require(all(re.fullmatch(f"#/records/{self.segment}/events/[0-9]{{1,3}}", ref)
                    for ref in self.references))
        require(len(dict(self.facts)) == len(self.facts))
        _facts(self.code, dict(self.facts))
        require(self.condition == dict(self.facts).get("io_condition"))
        require(len(self.blocked) <= 48)
        for domain, name, version, contract in self.blocked:
            require(_LABEL.fullmatch(domain) and _LABEL.fullmatch(name)
                    and type(version) is int and version >= 1 and _ID.fullmatch(contract))
        require(self.diagnosis in {"confirmed", "conflicting_evidence", "confounded", "insufficient_evidence"})
        require((self.diagnosis == "confirmed") == (self.cause is not None) == (self.mechanism is not None))
        require(type(self.attempted) is bool and (not self.attempted or self.strategy))
        require(self.outcome in {*SUCCESS, "stopped", "declined", "pending", "unverified"})
        require((self.outcome in SUCCESS) == (self.verification is not None))
        if self.verification:
            require(self.attempted and self.origin == "tool")
            check = CHECKS.get((self.domain, self.capability, self.version))
            if check is not None:
                require(self.verification == check.proof)
            if self.outcome == "verified_retry":
                require(self.strategy == "retry_temporary" and self.code == "TEMPORARY_EXECUTION")
            else:
                rule = RULES.get((self.domain, self.capability, self.version, self.code))
                require(self.diagnosis == "confirmed" and rule is not None and not rule.manual
                        and (self.strategy, self.cause, self.mechanism) ==
                        (rule.action, rule.cause, rule.mechanism))

    @property
    def id(self):
        return identifier("incident", self.workflow, self.position)

    def public(self):
        return dict(id=self.id, **asdict(self))


def diagram(case, previous=None):
    """Build one incident's typed edges with stable IDs for shared concepts."""
    nodes, edges = {}, set()

    def node(kind, label, *scope, fixed=None):
        uid = fixed or identifier(kind, label, *scope)
        nodes[uid] = (kind, label)
        return uid

    def edge(a, relation, b):
        require((nodes[a][0], nodes[b][0]) == RELATIONS[relation])
        edges.add((a, relation, b))

    def capability(domain, name, version, contract):
        uid = node("capability", name, domain, version, contract)
        edge(uid, "in_domain", node("domain", domain))
        return uid

    root = node("incident", "incident", fixed=case.id)
    edge(node("workflow", "workflow", fixed=case.workflow), "observed", root)
    if previous:
        edge(node("incident", "incident", fixed=previous), "followed_by", root)
    edge(root, "affected", capability(case.domain, case.capability, case.version, case.contract))
    edge(root, "reported", node("failure", case.code, case.origin))
    edge(root, "classified_as", node("category", case.category))
    for ref in case.references:
        edge(root, "supported_by", node("evidence", ref, case.workflow))
    for field, value in case.facts:
        edge(root, "measured", node("fact", f"{field}={value}", case.id))
    if case.cause:
        cause = node("cause", case.cause)
        edge(root, "confirmed_cause", cause)
        edge(cause, "demonstrated_by", node("mechanism", case.mechanism))
    for affected in case.blocked:
        edge(root, "blocked_step", capability(*affected))
    if case.strategy:
        edge(root, "attempted" if case.attempted else "considered",
             node("strategy", case.strategy, case.contract))
    outcome = node("outcome", case.outcome, case.id)
    edge(root, "resulted_in", outcome)
    if case.verification:
        edge(outcome, "verified_by", node("verification", case.verification, case.contract))
    return nodes, edges


def _resolution(case, segment, step, result, changes, proofs, local, event):
    """Bind an action to this failure, never to another successful step in the workflow."""
    state = {"review_required": "pending", "declined": "declined"}.get(result["status"], "stopped")
    if segment < len(changes) and state != "pending":
        state = "unverified"
    if case["origin"] != "tool":
        return None, False, state, None
    code = case["code"]
    passed = result["status"] == "verified" and result.get("verified") is True
    checked = proofs.get(step["id"]) if passed else None
    if checked:
        require(checked["domain"] == step["domain"] and checked["status"] == "passed")
    if code == "TEMPORARY_EXECUTION":
        attempted = min(case["attempts"]) < local["attempts"]
        if (checked and attempted and max(case["attempts"]) == local["attempts"] - 1
                and case["follow_up"] == "step_verified_after_retry"
                and local["verification"]["code"] == checked["proof"]):
            return "retry_temporary", True, "verified_retry", checked["proof"]
        if passed:
            state = "unverified"
        return "retry_temporary" if attempted else None, attempted, state, None

    key = (step["domain"], step["capability"], step["contract_version"], code)
    rule = RULES.get(key)
    if rule is None or rule.manual or case["status"] != "confirmed":
        return None, False, state, None
    require(case["cause"]["key"] == rule.cause and case["cause"]["mechanism"] == rule.mechanism)
    selection = next((r for r in result["rankings"] if r.get("evidence_refs") == case["evidence_refs"]
                      and r["status"] == "recommended"), None)
    if selection is None:
        return None, False, state, None
    best, = (o for o in selection["options"] if o["option"] == selection["option"])
    require(best["status"] == "eligible" and best["action"] == rule.action
            and selection["field"] == rule.field and selection["code"] == code)
    if segment >= len(changes):
        return rule.action, False, state, None
    revision = changes[segment]
    require(revision["change"]["step_id"] == step["id"] and revision["failure_code"] == code
            and revision["change"]["field"] == rule.field and revision["failed_run"] == event["run_id"]
            and revision["expected_proof"] == selection["proof"])
    # Consuming an approval without a dispatch is not a repair attempt.
    later = result["runs"][segment+1:]
    attempted = bool(later and later[0]["steps"] and later[0]["steps"][0]["attempts"] > 0)
    if checked:
        require(attempted and checked["corrected"] is True and checked["proof"] == selection["proof"])
        return rule.action, True, "verified_revision", checked["proof"]
    return rule.action, attempted, state, None


def observe(flow, result):
    """Private bridge to a live RecoveryFlow. No imported reports or raw arguments are accepted."""
    records = flow.evidence()["records"]
    runs = result.get("runs", [])
    if not runs or not runs[0].get("run_id") or not records:
        return ()
    require(len(records) == len(runs))
    changes = flow._changes
    require([_digest(c) for c in changes] == flow._approved)
    workflow = identifier("workflow", runs[0]["run_id"])
    original = {s["id"]: s for s in flow._original["steps"]}
    proofs = {}
    if result["status"] == "verified":
        audit = result["audit"]
        require(result["verified"] is True and audit["status"] == "passed"
                and audit["calls"] == result["calls"] and audit["replans"] == len(changes)
                and [s["step_id"] for s in audit["checks"]] == list(original))
        proofs = {s["step_id"]: s for s in audit["checks"]}
    # Only the session holds original local checks. Redacted disk reports cannot
    # prove the same cause or establish that a suggestion was applied.
    diagnosis = flow._observations.diagnose()
    observations = []
    for case in diagnosis["incidents"]:
        if not case.get("step_id"):
            continue
        refs = tuple(case["evidence_refs"])
        segment = int(refs[0].split("/")[2])
        record, run = records[segment], runs[segment]
        require(record["run_id"] == run["run_id"])
        mapping = ({sid: sid for sid in original} if segment == 0 else
                   changes[segment-1]["step_mapping"])
        reverse = {v: k for k, v in mapping.items()}
        step = original[reverse[case["step_id"]]]
        local, = (row for row in run["steps"] if row["step_id"] == case["step_id"])
        require(case["domain"] == step["domain"] and case["capability"] == step["capability"]
                and case["contract_version"] == step["contract_version"])
        blocked = []
        for sid in case.get("downstream_skips", ()):
            other = original[reverse[sid]]
            blocked.append((other["domain"], other["capability"], other["contract_version"],
                            other["contract_hash"]))
        strategy, attempted, outcome, proof = _resolution(
            case, segment, step, result, changes, proofs, local, record)
        cause = case["cause"] or {}
        observations.append(Incident(
            workflow, len(observations), segment, step["id"], step["contract_hash"],
            step["contract_version"], step["domain"], step["capability"], case["origin"],
            case["code"], case["category"], case["status"], cause.get("key"), cause.get("mechanism"),
            case.get("facts", {}).get("io_condition"), tuple(sorted(case.get("facts", {}).items())),
            refs, tuple(blocked),
            strategy, attempted, outcome, proof))
    return tuple(observations)
