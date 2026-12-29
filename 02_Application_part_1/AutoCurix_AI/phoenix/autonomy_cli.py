"""Run one saved AutoCurix AI plan with optional preapproval of a single exact local correction."""
from contextlib import ExitStack
import json

from .autonomy_view import render
from .causal_cli import outputs, reserve
from .config import Config
from .controlled_autonomy import AutonomyFlow
from .coordination import RunBudget
from .domains import _preview
from .execution import ExecutionApproval
from .execution_demo import execution_parser


def write(streams, data):
    raw, page = streams
    if raw:
        json.dump(data, raw, allow_nan=False, indent=2)
        raw.write("\n")
        raw.flush()
    if page:
        page.write(render(data))
        page.flush()


def _confirm(message, digest):
    try:
        return input(message + " or press Enter to decline > ").strip() == digest
    except (EOFError, KeyboardInterrupt):
        return False


def main(argv=None):
    parser = execution_parser(__doc__)
    outputs(parser)
    parser.add_argument("--preapprove", action="store_true",
                        help="Read approved local inputs and ask to authorize one specific conditional edit")
    parser.add_argument("--ttl-seconds", type=int, default=120)
    parser.add_argument("--max-replans", type=int, choices=range(4), default=1)
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=300)
    parser.add_argument("--window", type=int, default=128)
    args = parser.parse_args(argv)
    if not (args.execute and args.plan_file and args.expected_sha256):
        parser.error("Supply --execute, --plan-file and the reviewed --expected-sha256")
    if not 1 <= args.ttl_seconds <= 300:
        parser.error("Choose 1 to 300 seconds")
    try:
        cfg = Config.from_env()
        flow = AutonomyFlow(cfg, budget=RunBudget(args.max_calls, args.max_seconds),
                            max_replans=args.max_replans, window=args.window)
    except ValueError as exc:
        parser.error(str(exc))
    preview = _preview(args, cfg, flow.service)
    if preview["status"] == "blocked":
        print(json.dumps(preview))
        return 1
    plan = preview["plan"]
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step), args.review_dependencies)
    grant = None
    if args.preapprove:
        proposal = flow.preview_grant(plan, objective=args.request, approval=approval, ttl_seconds=args.ttl_seconds)
        print(json.dumps(proposal, indent=2, allow_nan=False), flush=True)
        if proposal["status"] != "preapproval_required":
            print("Preapproval unavailable. No call made. Omit --preapprove for ordinary supervised review.")
            return 1
        grant = proposal["grant_sha256"]
        if not _confirm("Check the revised plan and inputs. For this one change only, enter grant_sha256", grant):
            flow.revoke()
            print("Preapproval cancelled. No call made.")
            return 2
    with ExitStack() as stack:
        try:
            streams = reserve(stack, args, cfg)
        except (OSError, ValueError, RuntimeError):
            parser.error("Choose new .json and .html paths outside the workspace")
        result = flow.start(plan, objective=args.request, approval=approval, grant_sha256=grant)
        while result["status"] == "review_required":
            # The terminal shows the literal and the actual continuation. Exports omit both.
            print(json.dumps(dict(autonomy=result["autonomy"], review=result["review"],
                                  review_sha256=result["review_sha256"]), indent=2), flush=True)
            token = result["review_sha256"]
            if _confirm("Separate review needed. Inspect the change and enter review_sha256", token):
                result = flow.resume(reviewed_sha256=token)
            else:
                result = flow.decline()
        data = result["autonomy"]
        print(json.dumps(dict(status=result["status"], reason=result["reason"], autonomy=data), indent=2))
        try:
            write(streams, data)
        except (OSError, RuntimeError, ValueError):
            parser.exit(3, "Export failed. Check the workflow result before considering another run.\n")
        if data["mode"] == "escalated":
            return 3
        if result["status"] == "blocked":
            return 1
        return 0 if data["workflow_verified"] else 2
