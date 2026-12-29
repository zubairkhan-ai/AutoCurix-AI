"""Optional reporting around the standard domains command, with one dispatch."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import sys

from .evidence import open_report
from .recovery_strategies import StrategySession


def _reserve(files, args, workspace, session):
    exports = [(path, getter) for path, getter in (
        (args.evidence_file, session.snapshot),
        (args.diagnosis_file, session.diagnose),
        (args.strategies_file, session.strategies),
    ) if path is not None]
    reserved = (args.tasks_file, args.plan_file, args.save_plan)
    used = {p.resolve() for p in reserved if p}
    for path, _ in exports:
        resolved = path.resolve()
        if (path.suffix.lower() != ".json" or resolved in used or resolved.is_relative_to(workspace.resolve())
                or resolved != Path(os.path.abspath(path)) or path.exists() or path.is_symlink()
                or not path.parent.is_dir()):
            raise ValueError("Invalid report path")
        used.add(resolved)
    return [(files.enter_context(open_report(p, workspace, reserved=reserved)), getter)
            for p, getter in exports]


def run_with_strategies(args, config, budget, retry, parser, run):
    session = StrategySession(config, budget=budget, use_memory=args.memory)

    def observe(phase, result, plan=None):
        session.record(phase, result, plan)
        if args.show_strategies and phase == "execution":
            try:
                report = session.strategies(include_values=True)
                # Escape control characters and non-ASCII text on the terminal.
                print(json.dumps(report, allow_nan=False, ensure_ascii=True, indent=2), file=sys.stderr)
            except (ValueError, OSError, RecursionError, OverflowError):
                print("Suggestions unavailable. Inspect the original outcome.", file=sys.stderr)

    with ExitStack() as files:
        try:
            streams = _reserve(files, args, config.workspace, session)
        except (OSError, ValueError, RuntimeError):
            parser.error("Use distinct new JSON report files outside the workspace")
        try:
            return run(args, config, session.service, retry, observe)
        finally:
            for stream, getter in streams:
                try:
                    stream.write(json.dumps(getter(), allow_nan=False, indent=2) + "\n")
                    stream.flush()
                except (ValueError, OSError, RecursionError, OverflowError):
                    print("Report export failed. Inspect the original outcome before any rerun.",
                          file=sys.stderr)
