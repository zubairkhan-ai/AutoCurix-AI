"""Validate a live dependency preview or a saved preview without invoking any tools."""
import argparse
import json
from pathlib import Path

from .config import Config
from .decomposition import DecompositionEngine
from .dependencies import DependencyEngine
from .domain_adapters import build_registry, register_software_probe, artifact_dependency_roles
from .llm import OllamaClient
from .plan_validation import MAX_BYTES, PlanValidator, blocked
from .staged_understanding import StagedTaskInterpreter
from .understanding import reject_constant, strict_object
from .validation_adapters import data_science_policy


def validate_request(request, *, config, plan_file=None, expected_sha256=None):
    registry = build_registry(config)
    register_software_probe(registry)
    roles = artifact_dependency_roles()
    validator = PlanValidator(registry, roles=roles, policies={"data_science": data_science_policy})
    if plan_file is not None:
        try:
            with Path(plan_file).open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                return blocked("plan_too_large")
            plan = json.loads(data.decode("utf-8-sig"), object_pairs_hook=strict_object,
                              parse_constant=reject_constant)
        except OSError:
            return blocked("unreadable_plan_file")
        except (ValueError, RecursionError):
            return blocked("invalid_plan_json")
    else:
        model = OllamaClient(config)
        decomposition = DecompositionEngine(registry, StagedTaskInterpreter(registry, model), model)
        plan = DependencyEngine(decomposition, registry=registry, roles=roles).preview(request)
    return validator.validate(plan, objective=request, expected_sha256=expected_sha256)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", help="The original request, supplied independently of the plan")
    parser.add_argument("--plan-file", type=Path, help="Read raw dependency_demo JSON instead of calling Ollama")
    parser.add_argument("--expected-sha256", help="Compare with a previously saved validation digest")
    args = parser.parse_args(argv)
    report = validate_request(args.request, config=Config.from_env(), plan_file=args.plan_file,
                              expected_sha256=args.expected_sha256)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 1 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
