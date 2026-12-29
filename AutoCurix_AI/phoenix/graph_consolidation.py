"""Audit a local AutoCurix AI failure graph or rebuild a checked copy in a new directory."""
import argparse
import json
import os
from pathlib import Path
import sqlite3

from .config import Config
from .domains import build_coordinator
from .evidence import open_report
from .failure_graph import GraphRecoveryFlow
from .failure_ontology import identifier, observe, require
from .graph_maintenance import rebuild_copy, snapshot
from .graph_reasoning import _identity
from .graph_store import FailureGraph
from .knowledge_quality import DEFAULT_WINDOW, consolidate, validate_window


class GraphConsolidator:
    """Read-only analysis of retained history using a live capability registry."""

    def __init__(self, config, *, registry=None):
        self.config = config
        self.graph = FailureGraph(config)
        self.registry = registry

    def audit(self, *, window=DEFAULT_WINDOW):
        validate_window(window)
        registry = self.registry
        if registry is None:
            registry = build_coordinator(self.config).executor.validator.registry
        return consolidate(snapshot(self.graph), registry, window=window)

    def _pending(self, candidate, window):
        require(candidate.outcome == "pending" and not candidate.attempted and candidate.strategy)
        source = snapshot(self.graph)
        require(all(batch[0][0].workflow != candidate.workflow for _, batch in source.workflows))
        audit = consolidate(source, self.registry, window=window)
        group_id = identifier(_identity(candidate))
        group = next((g for g in audit["groups"] if g["group_id"] == group_id), None)
        result = dict(schema_version=1, kind="review_evidence_quality", execution_authorized=False,
                      group_id=group_id, snapshot_sha256=source.digest, policy=audit["policy"],
                      quality="withheld", reasons=["no_matching_history"], current_workflows=0)
        if group:
            result.update(quality=group["quality"], reasons=group["reasons"],
                          current_workflows=group["current"]["workflows"],
                          verified_contexts=group["verified_contexts"],
                          exclusions=group["exclusions"])
        return result


class ConsolidatedFlow(GraphRecoveryFlow):
    """Optional view of history during an existing supervised review. No extra tool calls."""

    def __init__(self, config, *, window=DEFAULT_WINDOW, **kwargs):
        validate_window(window)
        super().__init__(config, **kwargs)
        self.window = window
        self.consolidator = GraphConsolidator(config, registry=self.service.executor.validator.registry)

    def _attach(self, result):
        current = super()._attach(result)
        if current.get("status") != "review_required" or "graph" not in current:
            return current
        try:
            require(current["graph"]["status"] == "awaiting_review")
            review = current["review"]
            case, = (c for c in observe(self._flow, current) if c.origin == "tool"
                     and c.step == review["change"]["step_id"] and c.code == review["failure_code"]
                     and c.segment == review["revision_number"] - 1)
            report = self.consolidator._pending(case, self.window)
        except Exception:
            # Observation happens after dispatch. Do not replay or change a review on read failure.
            report = dict(schema_version=1, kind="review_evidence_quality", quality="withheld",
                          reasons=["history_unavailable"], execution_authorized=False)
        current["graph"]["consolidation"] = report
        return current


def save_reports(report, workspace, output=None, html=None):
    # Check both destinations before exporting either. The final opens remain exclusive.
    for path, suffix in ((output, ".json"), (html, ".html")):
        if path is None:
            continue
        if (path.suffix.lower() != suffix or not path.parent.is_dir() or path.exists()
                or path.is_symlink() or path.resolve() != Path(os.path.abspath(path))
                or path.resolve().is_relative_to(workspace.resolve())):
            raise ValueError("Choose fresh output paths outside the workspace")
    if html:
        from .consolidation_view import save_view
        save_view(html, workspace, report)
    if output:
        with open_report(output, workspace) as stream:
            json.dump(report, stream, indent=2, allow_nan=False)
            stream.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="mode", required=True)
    audit = commands.add_parser("audit", allow_abbrev=False)
    audit.add_argument("--window", type=int, default=DEFAULT_WINDOW)
    audit.add_argument("--output", type=Path)
    audit.add_argument("--html", type=Path)
    copy = commands.add_parser("rebuild", allow_abbrev=False, help="Create a separate graph-only workspace")
    copy.add_argument("--destination", required=True, type=Path)
    copy.add_argument("--expected-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        cfg = Config.from_env()
        if args.mode == "audit":
            report = GraphConsolidator(cfg).audit(window=args.window)
            save_reports(report, cfg.workspace, args.output, args.html)
        else:
            report = rebuild_copy(cfg, args.destination, expected_sha256=args.expected_sha256)
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, KeyError,
            OverflowError, RuntimeError, IndexError):
        parser.error("No verified result. Check graph integrity, window, snapshot ID and new output paths")
    print(json.dumps(report, allow_nan=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
