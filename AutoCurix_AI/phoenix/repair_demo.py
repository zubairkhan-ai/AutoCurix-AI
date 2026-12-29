"""Run an already reviewed plan, then optionally review one diagnosed input correction."""
import json

from .config import Config
from .coordination import RunBudget
from .coordination_demo import REPAIR_FIELDS, build_coordinator
from .execution import ExecutionApproval
from .execution_demo import execution_parser
from .reviewed_repair import CorrectionRule, RepairSession
from .validation_demo import validate_request


def correction_rules():
    return {key: CorrectionRule(field, "available_columns" if field == "target" else None)
            for key, field in REPAIR_FIELDS.items()}


def build_session(config, *, budget=RunBudget(), use_memory=False):
    return RepairSession(build_coordinator(config, budget=budget, use_memory=use_memory),
                         correction_rules())


def _show(event, data):
    print(json.dumps({"event": event, "result": data}, indent=2, allow_nan=False))


def main(argv=None):
    parser = execution_parser(__doc__)
    parser.add_argument("--memory", action="store_true", help="Enable the Phase 5C memory store")
    parser.add_argument("--max-calls", type=int, default=12, help="Total calls including the correction")
    parser.add_argument("--max-seconds", type=float, default=300, help="Includes time spent reviewing")
    args = parser.parse_args(argv)
    if not args.execute or not args.plan_file or not args.expected_sha256:
        parser.error("Supply --execute, --plan-file and --expected-sha256 for the reviewed original")
    try:
        budget = RunBudget(args.max_calls, args.max_seconds)
    except ValueError as exc:
        parser.error(str(exc))
    config = Config.from_env()
    report = validate_request(args.request, config=config, plan_file=args.plan_file,
                              expected_sha256=args.expected_sha256)
    if report["status"] == "blocked":
        _show("validation", report)
        return 1
    session = build_session(config, budget=budget, use_memory=args.memory)
    initial = session.start(report["plan"], objective=args.request, approval=ExecutionApproval(
        args.expected_sha256, tuple(args.approve_step), args.review_dependencies))
    _show("initial_execution", initial)
    if initial["verified"]:
        return 0
    offer = initial.get("repair", {})
    if offer.get("status") != "correction_required":
        return 1 if initial["status"] == "blocked" else 2
    try:
        value = input(f"Correct {offer['field']} or press Enter to stop: ")
        if not value:
            return 2
        preview = session.propose(value)
        _show("repair_preview", preview)
        if preview["status"] != "review_required":
            return 2
        digest = input("Review the correction and remaining reads. Paste repair_sha256 to approve: ")
    except (EOFError, KeyboardInterrupt):
        print("Stopped before correction.")
        return 2
    result = session.resume(reviewed_sha256=digest.strip())
    _show("correction_result", result)
    return 0 if result["verified"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
