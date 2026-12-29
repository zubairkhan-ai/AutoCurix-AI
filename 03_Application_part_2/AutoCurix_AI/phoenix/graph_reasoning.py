"""Phase 7B. Explain a failure against earlier evidence in the local 7A graph."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import sqlite3

from .config import Config
from .evidence import open_report
from .failure_graph import GraphRecoveryFlow
from .failure_ontology import _ID, _LABEL, observe, require
from .graph_store import FailureGraph
from .reasoning_paths import EvidencePaths, classify_attempt
from .recovery_statistics import Comparison, assess

# Fail closed on excessive input. Never silently calculate success rates on a top-k sample.
_MAX_WORKFLOWS = 1024
_MAX_INCIDENTS = 8192
_MAX_GROUPS = 128
_DIMENSIONS = ("domain", "capability", "version", "contract", "origin", "category",
               "code", "diagnosis", "cause", "mechanism", "condition", "strategy")


def _identity(case):
    return tuple(getattr(case, name) for name in _DIMENSIONS)


def _relation(query, other):
    """Separate same-contract outcomes from patterns and contradictory diagnoses."""
    if other.workflow == query.workflow or other.origin != query.origin or other.category != query.category:
        return None
    if query.origin != "tool" or query.category == "unknown" or query.condition != other.condition:
        return None
    same_tool = (query.domain, query.capability) == (other.domain, other.capability)
    if same_tool:
        if (query.contract, query.version, query.code) != (other.contract, other.version, other.code):
            return None
        if (other.diagnosis in {"conflicting_evidence", "confounded"}
                or (query.cause and other.cause
                    and (query.cause, query.mechanism) != (other.cause, other.mechanism))):
            return "diagnostic_conflict"
        if (query.diagnosis, query.cause, query.mechanism) != (
                other.diagnosis, other.cause, other.mechanism):
            return None
        if query.condition == "unspecified":
            return None
        return "same_strategy" if query.strategy == other.strategy else "other_strategy"
    if query.mechanism and query.mechanism == other.mechanism:
        return "cross_domain" if query.domain != other.domain else "related_capability"
    return None


def _history(db, before):
    if db is None:
        return
    # Each 7A workflow owns its evidence and hash. Checking the entire retained
    # prefix prevents a damaged index field hiding an unsuccessful observation.
    clause = "" if before is None else "WHERE seq < ?"
    rows = db.execute(f"""SELECT workflow, seq,
        (SELECT id FROM cases WHERE cases.workflow=workflows.workflow AND position=0) AS first_id
        FROM workflows {clause} ORDER BY seq DESC LIMIT ?""",
        (() if before is None else (before,)) + (_MAX_WORKFLOWS + 1,))
    total = 0
    for n, row in enumerate(rows, 1):
        require(n <= _MAX_WORKFLOWS and row["seq"] > 0)
        trace = FailureGraph._trace(db, row["first_id"])
        require(trace["workflow"] == row["workflow"])
        total += len(trace["incidents"])
        require(total <= _MAX_INCIDENTS)
        yield EvidencePaths.stored(trace)


def _witness(focus, query, prior, case, relation):
    entry = dict(id=case.id, outcome=case.outcome, proof=case.verification,
                 evidence_refs=case.references, workflow=case.workflow)
    if relation in {"cross_domain", "related_capability"}:
        entry["shared_mechanism_path"] = focus.bridge(query, prior, case)
    entry["paths"] = prior.explain(case)
    return entry


def _compare(db, focus, query, *, before):
    target = ("same_strategy", _identity(query))
    groups = {target: Comparison()}
    workflows = incidents = conflicts = 0
    for prior in _history(db, before):
        workflows += 1
        incidents += len(prior.cases)
        seen = defaultdict(list)
        for case in prior.cases:
            relation = _relation(query, case)
            if not relation:
                continue
            group = relation, _identity(case)
            bucket, corroboration = classify_attempt(case, prior)
            example = _witness(focus, query, prior, case, relation)
            if corroboration:
                example["failure_evidence"] = dict(id=corroboration.id, code=corroboration.code,
                                                   evidence_refs=corroboration.references)
            seen[group].append((bucket, example))
        conflicts += int(any(k[0] == "diagnostic_conflict" for k in seen))
        for group, observations in seen.items():
            groups.setdefault(group, Comparison()).add_workflow(observations)
            require(len(groups) <= _MAX_GROUPS)
    current = groups.pop(target).report()
    others = [dict(relation=relation, context=dict(zip(_DIMENSIONS, key, strict=True)),
                   **summary.report()) for (relation, key), summary in groups.items()]
    pending = before is None
    return dict(schema_version=1, kind="graph_reasoning", execution_authorized=False,
                context="pending_review" if pending else "retrospective",
                subject=dict(id=query.id, **dict(zip(_DIMENSIONS, _identity(query), strict=True)),
                             outcome=query.outcome, evidence_refs=query.references),
                window=dict(workflows=workflows, incidents=incidents,
                            conflicting_workflows=conflicts, order="commit_sequence"),
                paths=focus.explain(query), comparable=current, related=others,
                assessment=assess(query, current, conflicts, pending=pending))


class GraphReasoner:
    """Read-only queries on one consistent SQLite snapshot. Accepts no imported history."""

    def __init__(self, config):
        self.graph = FailureGraph(config)

    @staticmethod
    def _stored(db, uid):
        require(db is not None and type(uid) is str and _ID.fullmatch(uid))
        focus = EvidencePaths.stored(FailureGraph._trace(db, uid))
        query, = (c for c in focus.cases if c.id == uid)
        seq, = db.execute("SELECT seq FROM workflows WHERE workflow=?", (query.workflow,)).fetchone()
        require(seq > 0)
        return _compare(db, focus, query, before=seq)

    def explain(self, uid):
        with self.graph._connect() as db:
            return self._stored(db, uid)

    def latest(self, *, domain=None, code=None):
        """A single transaction covers selection and reasoning, including the history cutoff."""
        params, conditions = [], []
        for key, value in (("domain", domain), ("code", code)):
            if value is not None:
                require(type(value) is str and _LABEL.fullmatch(value))
                params.append(value)
                conditions.append("c." + key + "=?")
        clause = " WHERE " + " AND ".join(conditions) if conditions else ""
        with self.graph._connect() as db:
            row = db.execute("SELECT id FROM cases c JOIN workflows w USING(workflow)" + clause +
                             " ORDER BY w.seq DESC,c.position DESC LIMIT 1", params).fetchone() if db else None
            if not row:
                return dict(schema_version=1, kind="graph_reasoning", status="no_matching_incident",
                            execution_authorized=False)
            return self._stored(db, row[0])

    def _pending(self, case):
        with self.graph._connect() as db:
            return _compare(db, EvidencePaths.pending(case), case, before=None)


class ReasoningFlow(GraphRecoveryFlow):
    """Observe an existing review without editing the proposal, hash, approval or executor."""

    def __init__(self, config, **kwargs):
        super().__init__(config, **kwargs)
        self.reasoner = GraphReasoner(config)

    def _attach(self, result):
        current = super()._attach(result)
        if current.get("status") != "review_required" or "graph" not in current:
            return current
        try:
            require(current["graph"]["status"] == "awaiting_review")
            review = current["review"]
            candidate, = (case for case in observe(self._flow, current)
                          if case.step == review["change"]["step_id"]
                          and case.segment == review["revision_number"] - 1
                          and case.code == review["failure_code"] and case.origin == "tool")
            require(candidate.strategy and not candidate.attempted)
            report = self.reasoner._pending(candidate)
        except Exception:
            # Never retry a dispatched operation, mislabel it, or leak database errors.
            report = dict(schema_version=1, kind="graph_reasoning", status="unavailable",
                          execution_authorized=False, assessment=dict(
                              status="withheld", reasons=["history_unavailable"],
                              advisory_strategy=None, execution_authorized=False))
        current["graph"]["reasoning"] = report
        return current


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="mode", required=True)
    explain = commands.add_parser("explain", help="Explain an incident by ID")
    explain.add_argument("id")
    latest = commands.add_parser("latest", help="Explain the latest incident in this workspace")
    latest.add_argument("--domain")
    latest.add_argument("--code")
    for command in (latest, explain):
        command.add_argument("--output", type=Path, help="Save a new JSON report outside the workspace")
        command.add_argument("--html", type=Path, help="Save a new offline HTML view")
    args = parser.parse_args(argv)
    cfg = Config.from_env()
    reader = GraphReasoner(cfg)
    try:
        report = (reader.explain(args.id) if args.mode == "explain"
                  else reader.latest(domain=args.domain, code=args.code))
        raw = json.dumps(report, allow_nan=False, indent=2)
    except (ValueError, TypeError, AttributeError, KeyError, OverflowError, OSError, RuntimeError, sqlite3.Error):
        parser.error("No reliable analysis. Check the incident ID, graph integrity and read limits")
    if report.get("status") == "no_matching_incident":
        print(raw)
        return 0
    try:
        if args.output:
            with open_report(args.output, cfg.workspace) as stream:
                stream.write(raw + "\n")
        if args.html:
            from .reasoning_view import save_view
            save_view(args.html, cfg.workspace, [("Incident review", report)])
    except (OSError, ValueError, RuntimeError):
        parser.error("Choose new .json and .html files outside the workspace")
    print(raw)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
