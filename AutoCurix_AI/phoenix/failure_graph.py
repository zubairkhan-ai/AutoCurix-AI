"""Phase 7A. Advisory Agent Failure Knowledge Graph on top of reviewed recovery."""
import argparse
import json
from pathlib import Path
import sqlite3
from threading import Lock

from .config import Config
from .controlled_recovery import RecoveryPolicy
from .coordination import RunBudget
from .domains import _preview
from .evidence import open_report
from .execution import ExecutionApproval
from .execution_demo import execution_parser
from .failure_ontology import VERSION, RELATIONS, observe
from .graph_store import FailureGraph
from .recovery_flow import RecoveryFlow


def _report(**fields):
    return {"schema_version": VERSION, "kind": "agent_failure_graph",
            "execution_authorized": False, **fields}


class GraphRecoveryFlow:
    """Opt-in observer. Never consumes a serialized result, approval or graph decision."""

    def __init__(self, config, *, budget=RunBudget(), max_replans=1, use_memory=False):
        self._flow = RecoveryFlow(config, budget=budget, max_replans=max_replans, use_memory=use_memory)
        self.graph = FailureGraph(config)
        self._lock = Lock()
        self._waiting = self._closed = False

    @property
    def service(self):
        return self._flow.service

    def evidence(self):
        return self._flow.evidence()

    def _attach(self, result):
        if not result.get("runs"):
            # A refused or stale token does not close a legitimate pending review.
            return result
        self._waiting = result["status"] == "review_required"
        self._closed = not self._waiting
        try:
            cases = observe(self._flow, result)
            if self._waiting:
                prior = self.graph._prior(cases[-1]) if cases else []
                report = _report(status="awaiting_review", matches=prior, incident_ids=[])
            else:
                status = self.graph._record(cases)
                report = _report(status=status, incident_ids=[case.id for case in cases])
        except Exception:
            # Observation is downstream of execution. A disk, schema or projection
            # failure cannot invalidate a performed operation or trigger a retry.
            report = _report(status="unavailable", incident_ids=[], matches=[])
        return dict(result, graph=report)

    def start(self, plan, *, objective, approval=None):
        with self._lock:
            return self._attach(self._flow.start(plan, objective=objective, approval=approval))

    def resume(self, *, reviewed_sha256=None):
        with self._lock:
            if self._closed:
                return _refuse()
            return self._attach(self._flow.resume(reviewed_sha256=reviewed_sha256))

    def decline(self):
        """Close this operator review permanently. A decline never dispatches a read."""
        with self._lock:
            if not self._waiting:
                return _refuse()
            self._flow._pending = None
            return self._attach(self._flow._result("declined", "approval_declined"))


def _refuse():
    return dict(schema_version=1, status="blocked", verified=False, reason="no_pending_review",
                execution_authorized=False, steps=[])


def _run(argv):
    parser = execution_parser("Run a saved plan with the optional local knowledge graph")
    parser.add_argument("--reasoning", action="store_true", help="Compare earlier outcomes during review")
    parser.add_argument("--memory", action="store_true", help="Also use the separate Phase 5C history")
    parser.add_argument("--max-replans", type=int, choices=range(4), default=1)
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--retry-step", action="append", default=[])
    parser.add_argument("--max-retries", type=int, choices=(1, 2, 3))
    args = parser.parse_args(argv)
    if not (args.execute and args.plan_file and args.expected_sha256):
        parser.error("First preview with phoenix.domains. Supply --execute, --plan-file and --expected-sha256")
    if args.max_retries and not args.retry_step:
        parser.error("Review the exact --retry-step before setting a limit")
    config = Config.from_env()
    try:
        budget = RunBudget(args.max_calls, args.max_seconds)
        policy = RecoveryPolicy(tuple(args.retry_step), args.max_retries or 1) if args.retry_step else None
        flow_type = GraphRecoveryFlow
        if args.reasoning:
            from .graph_reasoning import ReasoningFlow
            flow_type = ReasoningFlow
        flow = flow_type(config, budget=budget, max_replans=args.max_replans, use_memory=args.memory)
    except ValueError as exc:
        parser.error(str(exc))
    preview = _preview(args, config, flow.service)
    if preview["status"] == "blocked":
        print(json.dumps(preview))
        return 1
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step),
                                 args.review_dependencies, policy)
    result = flow.start(preview["plan"], objective=args.request, approval=approval)
    while result["status"] == "review_required":
        print(json.dumps({k: result[k] for k in ("graph", "rankings", "review", "review_sha256")}, indent=2))
        try:
            token = input("Paste review_sha256 for this change or press Enter to decline > ").strip()
        except (EOFError, KeyboardInterrupt):
            token = ""
        result = flow.resume(reviewed_sha256=token) if token == result["review_sha256"] else flow.decline()
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0 if result["verified"] else 2


def main(argv=None):
    import sys
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] == "run":
        return _run(args[1:])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("run", help="Execute a reviewed plan with local graph recording")
    commands.add_parser("schema", help="Show the graph ontology")
    commands.add_parser("summary", help="Count saved failures and verified recoveries by domain")
    recent = commands.add_parser("recent", help="List recent redacted incidents")
    recent.add_argument("--domain")
    recent.add_argument("--code")
    recent.add_argument("--limit", type=int, default=10)
    trace = commands.add_parser("trace", help="Follow an incident and the steps in its workflow")
    trace.add_argument("id")
    trace.add_argument("--output", type=Path)
    similar = commands.add_parser("similar", help="Find evidence-based analogies in other workflows")
    similar.add_argument("id")
    similar.add_argument("--cross-domain", action="store_true")
    similar.add_argument("--limit", type=int, default=5)
    options = parser.parse_args(args)
    config = Config.from_env()
    store = FailureGraph(config)
    try:
        if options.action == "summary":
            result = _report(**store.summary())
        elif options.action == "schema":
            result = _report(relations=RELATIONS, node_types=sorted({v for r in RELATIONS.values() for v in r}))
        elif options.action == "recent":
            result = _report(incidents=store.recent(domain=options.domain, code=options.code,
                                                    limit=options.limit))
        elif options.action == "similar":
            result = _report(matches=store.similar(options.id, cross_domain=options.cross_domain,
                                                   limit=options.limit))
        else:
            result = _report(**store.trace(options.id))
            if options.output:
                with open_report(options.output, config.workspace) as stream:
                    json.dump(result, stream, indent=2, allow_nan=False)
                    stream.write("\n")
    except (ValueError, TypeError, KeyError, OverflowError, OSError, RuntimeError, sqlite3.Error):
        parser.error("Check the graph, incident ID, filter, limit or fresh JSON destination")
    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
