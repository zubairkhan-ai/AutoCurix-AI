"""Execute an explicitly reviewed plan with a comparison of alternatives at each review."""
from contextlib import ExitStack
import json

from .causal_cli import outputs, reserve
from .config import Config
from .controlled_recovery import RecoveryPolicy
from .coordination import RunBudget
from .domains import _preview
from .execution import ExecutionApproval
from .execution_demo import execution_parser
from .recovery_alternatives import AlternativeFlow
from .alternatives_view import render


def write(streams, data):
    raw, page = streams
    if raw:
        json.dump(data, raw, allow_nan=False, indent=2)
        raw.write("\n")
        raw.flush()
    if page:
        page.write(render(data))
        page.flush()


def main(argv=None):
    parser = execution_parser(__doc__)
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
        parser.error("Review a saved plan first. Supply --execute, --plan-file and --expected-sha256")
    if args.max_retries and not args.retry_step:
        parser.error("Specify a reviewed --retry-step before setting its limit")
    try:
        cfg = Config.from_env()
        policy = RecoveryPolicy(tuple(args.retry_step), args.max_retries or 1) if args.retry_step else None
        flow = AlternativeFlow(cfg, budget=RunBudget(args.max_calls, args.max_seconds), use_memory=args.memory,
                            max_replans=args.max_replans, window=args.window)
    except ValueError as exc:
        parser.error(str(exc))
    preview = _preview(args, cfg, flow.service)
    if preview["status"] == "blocked":
        print(json.dumps(preview))
        return 1
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step), args.review_dependencies, policy)
    with ExitStack() as stack:
        try:
            streams = reserve(stack, args, cfg)
        except (OSError, ValueError, RuntimeError):
            parser.error("Choose fresh .json and .html paths outside the workspace")
        result = flow.start(preview["plan"], objective=args.request, approval=approval)
        while result["status"] == "review_required":
            # The operator receives the original full review, even if advice is withheld.
            print(json.dumps(dict(comparison=result["alternatives"]["comparisons"][-1],
                                  local_options=result["local_options"],
                                  review=result["review"], review_sha256=result["review_sha256"]), indent=2))
            try:
                digest = input("Only the original proposed change can resume. Enter review_sha256 or press Enter to decline > ").strip()
            except (EOFError, KeyboardInterrupt):
                digest = ""
            result = flow.resume(reviewed_sha256=digest) if digest == result["review_sha256"] else flow.decline()
        if result.get("local_options"):
            print(json.dumps(dict(local_options=result["local_options"], review_available=False), indent=2))
        data = result["alternatives"]
        print(json.dumps(dict(status=result["status"], reason=result["reason"], alternatives=data), indent=2))
        try:
            write(streams, data)
        except (OSError, RuntimeError, ValueError):
            parser.exit(3, "Export failed. Inspect the workflow result before considering another run.\n")
        if not data["workflow_verified"]:
            return 2
        if any(p["route"] == "comparison_unavailable" for p in data["comparisons"]):
            return 3
        return 0
