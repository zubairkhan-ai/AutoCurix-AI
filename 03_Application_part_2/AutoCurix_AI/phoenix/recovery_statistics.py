"""Descriptive recovery counts and conservative, advisory-only history policy."""
from collections import Counter
from dataclasses import dataclass, field
from math import sqrt

from .failure_ontology import require

MIN_ATTEMPTS = 4
MIN_SUPPORT = 0.50
Z = 1.96
BUCKETS = ("verified", "failed", "inconclusive", "declined", "not_attempted", "conflict")


def support(verified, failed):
    """Wilson lower endpoint as a sample-size penalty. No assumed independence or forecast."""
    require(all(type(n) is int and n >= 0 for n in (verified, failed)))
    n = verified + failed
    if not n:
        return None
    p = verified / n
    lower = (p + Z * Z / (2*n) - Z * sqrt((p*(1-p) + Z*Z/(4*n)) / n)) / (1 + Z*Z/n)
    return round(max(0.0, lower), 6)


@dataclass
class Comparison:
    """At most one observation per workflow per strategy and comparison group."""
    counts: Counter = field(default_factory=Counter)
    examples: dict = field(default_factory=dict)
    incidents: int = 0

    def add_workflow(self, observations):
        self.incidents += len(observations)
        classes = {group for group, _ in observations}
        require(classes and classes.issubset(BUCKETS))
        # A skipped sibling cannot turn a verified attempt into a failure.
        attempts = classes - {"declined", "not_attempted"}
        if len(attempts) > 1:
            bucket = "conflict"
        elif attempts:
            bucket = next(iter(attempts))
        else:
            bucket = "declined" if "declined" in classes else "not_attempted"
        self.counts[bucket] += 1
        if bucket not in self.examples:
            if bucket == "conflict":
                self.examples[bucket] = [next(e for b, e in observations if b == k)
                                         for k in sorted(attempts)]
            else:
                self.examples[bucket] = [next(e for b, e in observations if b == bucket)]

    def report(self):
        yes, no = self.counts["verified"], self.counts["failed"]
        n = yes + no
        return dict(workflows=sum(self.counts.values()), incidents=self.incidents,
                    counts={name: self.counts[name] for name in BUCKETS},
                    resolved_attempts=n, verified_fraction=round(yes/n, 6) if n else None,
                    support_score=support(yes, no), examples=self.examples)


def assess(query, stats, conflicts, *, pending):
    """History can support an existing review. It cannot originate a revision."""
    counts = stats["counts"]
    reasons = []
    if query.origin != "tool":
        reasons.append("outside_tool_scope")
    if query.diagnosis in {"conflicting_evidence", "confounded"}:
        reasons.append("uncertain_diagnosis")
    elif query.code == "TEMPORARY_EXECUTION":
        if query.condition in (None, "unspecified"):
            reasons.append("unknown_condition")
    elif not query.cause:
        reasons.append("unconfirmed_cause")
    if not query.strategy:
        reasons.append("no_grounded_strategy")
    if conflicts:
        reasons.append("incompatible_diagnoses")
    if counts["conflict"] or (counts["verified"] and counts["failed"]):
        reasons.append("mixed_outcomes")
    elif counts["failed"]:
        reasons.append("negative_history")
    if counts["inconclusive"]:
        reasons.append("incomplete_verification")
    if stats["resolved_attempts"] < MIN_ATTEMPTS:
        reasons.append("insufficient_history")
    elif stats["support_score"] < MIN_SUPPORT:
        reasons.append("weak_support")
    return dict(status="withheld" if reasons else "supported", reasons=reasons,
                advisory_strategy=query.strategy if pending and not reasons else None,
                execution_authorized=False,
                policy=dict(min_resolved_workflows=MIN_ATTEMPTS, min_support=MIN_SUPPORT,
                            score="wilson_lower", z=Z))
