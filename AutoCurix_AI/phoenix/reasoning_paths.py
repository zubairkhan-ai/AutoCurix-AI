"""Read directed paths from a single checked 7A workflow or one pending incident."""
from collections import defaultdict

from .failure_ontology import Incident, diagram, require


class EvidencePaths:
    """Index both directions, retaining the owning incident on every hop."""

    def __init__(self, nodes, edges, incidents):
        self.nodes = nodes
        self.cases = incidents
        self.links = defaultdict(list)
        for owner, source, relation, target in edges:
            self.links[owner, source, relation, False].append(target)
            self.links[owner, target, relation, True].append(source)

    @classmethod
    def stored(cls, trace):
        # The store has already checked the complete workflow digest, edges and node labels.
        nodes = {n["id"]: (n["kind"], n["label"]) for n in trace["nodes"]}
        edges = ((e["incident"], e["source"], e["relation"], e["target"]) for e in trace["edges"])
        cases = [Incident(**{k: v for k, v in row.items() if k != "id"}) for row in trace["incidents"]]
        return cls(nodes, edges, cases)

    @classmethod
    def pending(cls, case):
        require(case.outcome == "pending")
        nodes, links = diagram(case)
        return cls(nodes, ((case.id, *edge) for edge in links), [case])

    def _hop(self, owner, node, relation, *, reverse=False):
        candidates = self.links.get((owner, node, relation, reverse), ())
        require(len(candidates) == 1)
        return candidates[0]

    def _node(self, uid):
        kind, label = self.nodes[uid]
        return dict(id=uid, kind=kind, label=label)

    def _walk(self, owner, start, *hops):
        """Return a reproducible path. A leading '-' means following an inbound edge."""
        path = [self._node(start)]
        for hop in hops:
            relation = hop.removeprefix("-")
            backward = hop.startswith("-")
            start = self._hop(owner, start, relation, reverse=backward)
            path.append(dict(self._node(start), via=relation, reverse=backward, incident=owner))
        return path

    def explain(self, case):
        uid = case.id
        failure = self._hop(uid, uid, "reported")
        diagnosis = (self._walk(uid, failure, "-reported", "confirmed_cause", "demonstrated_by")
                     if case.cause else [])
        outcome = ["resulted_in"]
        if case.verification:
            outcome.append("verified_by")
        if case.strategy:
            relation = "attempted" if case.attempted else "considered"
            action = self._hop(uid, uid, relation)
            result = self._walk(uid, action, "-" + relation, *outcome)
        else:
            result = self._walk(uid, uid, *outcome)
        impacts = []
        for target in sorted(self.links.get((uid, uid, "blocked_step", False), ())):
            impacts.append([self._node(uid), dict(self._node(target), via="blocked_step",
                            reverse=False, incident=uid), *self._walk(uid, target, "in_domain")[1:]])
        return dict(diagnosis=diagnosis, outcome=result, downstream=impacts)

    def bridge(self, query, earlier, other):
        """Join at a shared mechanism only. Explicitly change edge ownership at that node."""
        left = self._walk(query.id, query.id, "confirmed_cause", "demonstrated_by")
        right = earlier._walk(other.id, other.id, "confirmed_cause", "demonstrated_by")
        require(left[-1]["id"] == right[-1]["id"])
        back = earlier._walk(other.id, right[-1]["id"], "-demonstrated_by", "-confirmed_cause",
                             "affected", "in_domain")
        return left + back[1:]


def classify_attempt(case, workflow):
    """Attribute only observed terminal evidence to the step that was actually retried."""
    if not case.attempted:
        return ("declined" if case.outcome == "declined" else "not_attempted"), None
    if case.verification:
        return "verified", None
    for later in workflow.cases[case.position + 1:]:
        if later.step != case.step or later.contract != case.contract:
            continue
        if (case.strategy == "retry_temporary" and later.origin == "supervisor"
                and later.segment == case.segment and later.code == "retry_budget_exhausted"):
            return "failed", later
        if (case.strategy != "retry_temporary" and later.origin == "tool"
                and later.segment == case.segment + 1 and later.code == case.code):
            return "failed", later
    # A later failure in another step, lost approval, or missing final audit does
    # not establish that this repair failed. Never infer causality from time order.
    return "inconclusive", None
