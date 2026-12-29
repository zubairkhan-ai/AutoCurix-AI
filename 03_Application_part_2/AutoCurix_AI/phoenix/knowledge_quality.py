"""Group value-free observations. Preserve the distinction between recurrence and corroboration."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .failure_ontology import Incident, identifier, require
from .graph_reasoning import _DIMENSIONS, _identity, _MAX_WORKFLOWS
from .planning import _fingerprint
from .recovery_ranking import CHECKS
from .recovery_statistics import Comparison, MIN_ATTEMPTS, MIN_SUPPORT, Z, assess

DEFAULT_WINDOW = 128
_MIN_CONTEXTS = 2
_LINK_VETOES = frozenset(('mixed_outcomes', 'incompatible_diagnoses', 'incomplete_verification'))


def validate_window(window):
    if type(window) is not int or not 1 <= window <= _MAX_WORKFLOWS:
        raise ValueError(f"Window must cover 1 to {_MAX_WORKFLOWS} retained workflows")


def _family(c):
    # Matches the base dimensions used for conflicting diagnoses in 7B.
    return c.domain, c.capability, c.version, c.contract, c.origin, c.category, c.code, c.condition


def _catalog(registry):
    catalog = {}
    for contract in registry.discover():
        key = contract["domain"], contract["name"]
        require(key not in catalog and type(contract["version"]) is int)
        catalog[key] = contract["version"], _fingerprint(contract)
    return catalog


def _issues(case, catalog):
    key = case.domain, case.capability
    if key not in catalog:
        yield "unregistered_capability"
    elif catalog[key] != (case.version, case.contract):
        yield "changed_contract"
    if any(catalog.get((d, n)) != (v, h) for d, n, v, h in case.blocked):
        yield "outdated_dependency"
    if case.verification:
        check = CHECKS.get((*key, case.version))
        if not check or case.verification != check.proof:
            yield "unrecognized_proof"


@dataclass
class _Group:
    sample: Incident
    all_rows: Comparison = field(default_factory=Comparison)
    recent: Comparison = field(default_factory=Comparison)
    excluded: Counter = field(default_factory=Counter)
    patterns: dict = field(default_factory=dict)
    positive_contexts: set = field(default_factory=set)

    def add(self, events, catalog, expired):
        """One contribution per workflow, including when one incident appears in multiple paths."""
        by_window = []
        all_rows = []
        contexts = set()
        seen = set()
        for c, bucket, witness in events:
            issues = list(_issues(c, catalog))
            if expired:
                issues.append("outside_window")
            self.excluded.update(issues)
            item = dict(id=c.id, workflow=c.workflow, proof=c.verification, witness=witness)
            all_rows.append((bucket, item))
            facts = tuple(sorted(c.facts))
            if not issues:
                by_window.append((bucket, item))
                if bucket == "verified" and facts:
                    contexts.add(identifier(facts, sorted(c.blocked)))
            # Exclude run-local coordinates. Keep differences in types, blocked
            # contracts, terminal evidence and attempt classification.
            key = identifier(_identity(c), facts, sorted(c.blocked), c.attempted,
                             c.outcome, c.verification, bucket)
            row = self.patterns.setdefault(key, dict(
                fingerprint=key, outcome=c.outcome, classification=bucket, proof=c.verification,
                facts=dict(facts), downstream=[dict(domain=d, capability=n, version=v, contract=h)
                                               for d, n, v, h in sorted(c.blocked)],
                example_id=c.id, workflows=0, observations=0, current_observations=0))
            row["observations"] += 1
            row["current_observations"] += int(not issues)
            row["workflows"] += int(key not in seen)
            seen.add(key)
        self.all_rows.add_workflow(all_rows)
        if by_window:
            self.recent.add_workflow(by_window)
            # Extra contexts from one workflow alone must not manufacture diversity.
            if len(contexts) == 1:
                self.positive_contexts.update(contexts)

    def report(self, conflict):
        all_rows, recent = self.all_rows.report(), self.recent.report()
        # Retain a veto from older counterexamples. A smaller window can only
        # withhold evidence, never hide a known contradictory outcome.
        reasons = []
        for stats in (all_rows, recent):
            reasons.extend(assess(self.sample, stats, conflict, pending=False)["reasons"])
        if not recent["incidents"]:
            reasons.append("no_current_evidence")
        if recent["counts"]["verified"] and len(self.positive_contexts) < _MIN_CONTEXTS:
            reasons.append("limited_context_diversity")
        return dict(group_id=identifier(_identity(self.sample)),
                    context=dict(zip(_DIMENSIONS, _identity(self.sample), strict=True)),
                    retained=all_rows, current=recent, exclusions=dict(self.excluded),
                    verified_contexts=len(self.positive_contexts),
                    quality="withheld" if reasons else "corroborated",
                    reasons=list(dict.fromkeys(reasons)), patterns=list(self.patterns.values()))


def _analogies(groups):
    # Link a mechanism, never a recovery action or pooled score. A link needs
    # local verified outcomes on both sides. Even a weak local history stays visible.
    index = defaultdict(lambda: defaultdict(list))
    for group in groups:
        c = group["context"]
        if (c["origin"] == "tool" and c["category"] != "unknown" and c["diagnosis"] == "confirmed"
                and group["current"]["counts"]["verified"]
                and _LINK_VETOES.isdisjoint(group["reasons"])):
            key = c["mechanism"], c["category"], c["condition"]
            index[key][c["domain"]].append(dict(group_id=group["group_id"], capability=c["capability"],
                quality=group["quality"], example_id=group["current"]["examples"]["verified"][0]["id"]))
    return [dict(mechanism=key[0], category=key[1], condition=key[2], domains=dict(by_domain),
                 relation="observed_in_multiple_domains", transfer_allowed=False)
            for key, by_domain in index.items() if len(by_domain) >= 2]


def consolidate(source, registry, *, window=DEFAULT_WINDOW):
    validate_window(window)
    catalog = _catalog(registry)
    groups = {}
    causes = defaultdict(set)
    disputed = set()
    domain_counts = Counter()
    for rank, (_, batch) in enumerate(source.workflows):
        local = defaultdict(list)
        for row in batch:
            c = row[0]
            domain_counts[c.domain] += 1
            if c.diagnosis in ("conflicting_evidence", "confounded"):
                disputed.add(_family(c))
            if c.cause:
                causes[_family(c)].add((c.cause, c.mechanism))
            local[_identity(c)].append(row)
        for key, observations in local.items():
            if key not in groups:
                groups[key] = _Group(observations[0][0])
            groups[key].add(observations, catalog, rank >= window)
    disputed.update(k for k, v in causes.items() if len(v) > 1)
    reports = [g.report(_family(g.sample) in disputed) for g in groups.values()]
    patterns = [p for g in reports for p in g["patterns"]]
    counts = dict(source.counts, groups=len(reports), patterns=len(patterns),
                  repeated_observations=sum(p["observations"]-1 for p in patterns),
                  within_workflow_repeats=sum(p["observations"]-p["workflows"] for p in patterns),
                  outside_window_workflows=max(0, len(source.workflows) - window),
                  excluded_observations=source.counts["cases"] - sum(p["current_observations"] for p in patterns),
                  corroborated_groups=sum(g["quality"] == "corroborated" for g in reports))
    return dict(schema_version=1, kind="knowledge_consolidation",
                status="checked" if reports else "empty", execution_authorized=False,
                snapshot_sha256=source.digest, catalog_sha256=identifier(sorted(catalog.items())),
                policy=dict(window=window, order="commit_sequence", min_verified_contexts=_MIN_CONTEXTS,
                            min_resolved_workflows=MIN_ATTEMPTS, min_support=MIN_SUPPORT,
                            score="wilson_lower", z=Z, historical_veto=True, cross_domain_transfer=False),
                counts=counts, domain_incidents=dict(sorted(domain_counts.items())), groups=reports,
                related_patterns=_analogies(reports))
