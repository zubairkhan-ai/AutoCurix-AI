"""Inspect the retained graph, or request local comparisons during a reviewed plan."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sqlite3
import sys

from .causal_evidence import CausalFlow, CausalHistory, _report
from .causal_view import render
from .config import Config
from .controlled_recovery import RecoveryPolicy
from .coordination import RunBudget
from .domains import _preview
from .evidence import open_report
from .execution import ExecutionApproval
from .execution_demo import execution_parser


def outputs(parser):
    parser.add_argument("--report", type=Path, help="New redacted JSON file outside the workspace")
    parser.add_argument("--html", type=Path, help="New offline HTML file outside the workspace")


def reserve(stack, args, config):
    paths = (args.report, args.html)
    reserved = getattr(args, "plan_file", None)
    for path, suffix in zip(paths, (".json", ".html"), strict=True):
        if path is None:
            continue
        if (path.suffix.lower() != suffix or not path.parent.is_dir() or path.exists()
                or path.is_symlink() or path.resolve() != Path(os.path.abspath(path))
                or path.resolve().is_relative_to(config.workspace.resolve())
                or (reserved and path.resolve() == reserved.resolve())):
            raise ValueError("Invalid output")
    return (stack.enter_context(open_report(args.report, config.workspace)) if args.report else None,
            stack.enter_context(args.html.open("x", encoding="utf-8")) if args.html else None)


def write(outputs, report):
    raw = json.dumps(report, indent=2, allow_nan=False)
    data, html = outputs
    if data:
        data.write(raw + "\n")
        data.flush()
    if html:
        html.write(render(report))
        html.flush()
    return raw


def _run(argv):
    parser = execution_parser("Run a separately reviewed plan and inspect its evidence")
    outputs(parser)
    parser.add_argument("--max-replans", type=int, choices=range(4), default=1)
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--retry-step", action="append", default=[])
    parser.add_argument("--max-retries", type=int, choices=(1, 2, 3))
    parser.add_argument("--memory", action="store_true")
    parser.add_argument("--window", type=int, default=128)
    args = parser.parse_args(argv)
    if not (args.execute and args.plan_file and args.expected_sha256):
        parser.error("Supply --execute, --plan-file and the reviewed --expected-sha256")
    if args.max_retries and not args.retry_step:
        parser.error("Specify the reviewed --retry-step")
    try:
        config = Config.from_env()
        flow = CausalFlow(config, budget=RunBudget(args.max_calls, args.max_seconds),
                          max_replans=args.max_replans, use_memory=args.memory, window=args.window)
        policy = RecoveryPolicy(tuple(args.retry_step), args.max_retries or 1) if args.retry_step else None
    except ValueError as exc:
        parser.error(str(exc))
    preview = _preview(args, config, flow.service)
    if preview["status"] == "blocked":
        print(json.dumps(preview))
        return 1
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step), args.review_dependencies, policy)
    with ExitStack() as files:
        try:
            streams = reserve(files, args, config)
        except (ValueError, OSError, RuntimeError):
            parser.error("Choose new .json and .html paths outside the workspace before execution")
        result = flow.start(preview["plan"], objective=args.request, approval=approval)
        while result["status"] == "review_required":
            # Show exact changes on the operator terminal only. Never approve a proposal here.
            print(json.dumps({k: result[k] for k in ("review", "review_sha256", "causal_evidence")}, indent=2))
            try:
                token = input("Enter the exact review_sha256 or press Enter to decline > ").strip()
            except (EOFError, KeyboardInterrupt):
                token = ""
            result = flow.resume(reviewed_sha256=token) if token == result["review_sha256"] else flow.decline()
        print(json.dumps({k: result[k] for k in ("status", "reason", "verified", "causal_evidence")
                          if k in result}, indent=2))
        try:
            report = result.get("causal_evidence") or _report("session", "no_dispatch", workflow_verified=False,
                                                              calls=0, retries=0, replans=0)
            write(streams, report)
        except (OSError, ValueError, RuntimeError):
            parser.exit(3, "Report save failed. Inspect the completed run before considering another.\n")
        if not result["verified"]:
            return 2
        return 0 if result["causal_evidence"]["status"] != "unavailable" else 3


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "run":
        return _run(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("run", help="Use a saved plan with explicit execution approval")
    latest = modes.add_parser("latest", allow_abbrev=False)
    latest.add_argument("--domain")
    latest.add_argument("--code")
    explain = modes.add_parser("explain", allow_abbrev=False)
    explain.add_argument("id")
    for sub in (latest, explain):
        outputs(sub)
    args = parser.parse_args(argv)
    try:
        config = Config.from_env()
        reader = CausalHistory(config)
        report = (reader.explain(args.id) if args.mode == "explain" else
                  reader.latest(domain=args.domain, code=args.code))
        with ExitStack() as files:
            print(write(reserve(files, args, config), report))
    except (ValueError, KeyError, IndexError, TypeError, RuntimeError, OSError, sqlite3.Error,
            AttributeError, OverflowError):
        parser.error("Check graph integrity, filters and new .json or .html output paths")
    return 0
