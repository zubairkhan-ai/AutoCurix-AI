"""Preview by default. Execute only a saved plan matching a separately reviewed digest."""
import argparse
from dataclasses import replace
import json
from pathlib import Path

from .config import Config
from .domain_adapters import artifact_dependency_roles, build_registry, register_software_probe
from .execution import ExecutionApproval, ExecutionEngine
from .plan_validation import PlanValidator, blocked
from .validation_adapters import data_science_policy
from .validation_demo import validate_request


def _redirected(path):
    # Reject links even when the target is a different filename in the same directory.
    return path.is_symlink() or path.resolve() != path.absolute()


def build_executor(config, *, detect_transient_reads=False):
    """Wire the existing adapters to a trusted local workspace."""
    config = replace(config, workspace=config.workspace.absolute())
    root = config.workspace
    registry = build_registry(config, detect_transient_reads=detect_transient_reads)
    register_software_probe(registry)

    def check_files(name, args, source):
        error = data_science_policy(name, args, source)
        if error:
            return error
        try:
            if args.get("file_name") and _redirected(root / "datasets" / args["file_name"]):
                return "unsafe_dataset_path"
            if args.get("output_name"):
                folder = "datasets" if name in {"clean_dataset", "clean_advanced"} else "artifacts"
                if _redirected(root / folder / args["output_name"]):
                    return "unsafe_output_path"
            if args.get("model_id") and _redirected(root / "models" / (args["model_id"] + ".json")):
                return "unsafe_model_path"
        except (OSError, RuntimeError):
            return "unsafe_workspace"
        return None

    def prepare():
        for directory in ("datasets", "artifacts", "models", "memory", "logs"):
            if _redirected(root / directory):
                raise OSError("Workspace directory redirected")
        config.initialize()

    validator = PlanValidator(registry, roles=artifact_dependency_roles(),
                              policies={"data_science": check_files})
    return ExecutionEngine(validator, log_dir=root / "logs", prepare=prepare)


def _run(args, config, *, engine_factory=None):
    if args.execute and (not args.plan_file or not args.expected_sha256):
        return blocked("saved_plan_and_digest_required")
    if not args.execute and (args.approve_step or args.review_dependencies):
        return blocked("approval_outside_execution")
    if args.save_plan:
        if args.save_plan.suffix.lower() != ".json":
            return blocked("expected_json_destination")
        if args.save_plan.exists() or args.save_plan.is_symlink():
            return blocked("plan_file_exists")
    try:
        # Reuse 4C.4's bounded, duplicate-key-rejecting reader. A supplied file
        # never goes through Ollama. Keep its detached contents for dispatch.
        report = validate_request(args.request, config=config, plan_file=args.plan_file,
                                  expected_sha256=args.expected_sha256)
        if report["status"] == "blocked":
            return report
        if args.execute:
            engine = (engine_factory or build_executor)(config)
    except (OSError, RuntimeError):
        return blocked("preview_or_workspace_unavailable")

    if args.execute:
        approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step),
                                     args.review_dependencies, getattr(args, "recovery", None))
        options = {}
        if getattr(args, "resolves", None) is not None:
            options["resolves"] = args.resolves
        return engine.execute(report["plan"], objective=args.request, approval=approval, **options)
    if args.save_plan:
        try:
            with args.save_plan.open("x", encoding="utf-8") as stream:
                json.dump(report["plan"], stream, allow_nan=False, separators=(",", ":"), sort_keys=True)
        except FileExistsError:
            return blocked("plan_file_exists")
        except OSError:
            return blocked("cannot_save_plan")
    return report


def execution_parser(description):
    parser = argparse.ArgumentParser(description=description, allow_abbrev=False)
    parser.add_argument("request", help="Original objective supplied independently of the file")
    files = parser.add_mutually_exclusive_group()
    files.add_argument("--save-plan", type=Path, help="Save a fresh preview to a new JSON file")
    files.add_argument("--plan-file", type=Path, help="Read a saved raw plan offline")
    parser.add_argument("--execute", action="store_true", help="Explicitly dispatch the reviewed plan")
    parser.add_argument("--expected-sha256", help="Digest from the reviewed preview")
    parser.add_argument("--review-dependencies", action="store_true", help="Confirm the displayed order")
    parser.add_argument("--approve-step", action="append", default=[], help="Repeat for each non-read step ID")
    return parser


def run_cli(args, *, engine_factory=None):
    result = _run(args, Config.from_env(), engine_factory=engine_factory)
    print(json.dumps(result, indent=2, allow_nan=False))
    return {"blocked": 1, "failed": 2}.get(result["status"], 0)


def main(argv=None):
    return run_cli(execution_parser(__doc__).parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
