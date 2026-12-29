"""Preview local multi-domain work. Only a separately reviewed saved plan can run."""
from dataclasses import replace
from functools import partial
import json
from pathlib import Path

from .config import Config
from .controlled_recovery import RecoveryPolicy
from .coordination import Coordinator, RunBudget
from .decomposition import DecompositionEngine, MAX_TASKS
from .dependencies import DependencyEngine, infer_dependencies
from .diagnosis import DiagnosisAgent
from .domain_adapters import REPEATABLE_READS
from .execution import ExecutionApproval
from .execution_demo import build_executor, execution_parser
from .explicit_reads import confirm_intent, labelled_read
from .llm import OllamaClient
from .plan_validation import MAX_BYTES, blocked
from .planning import PlanningEngine
from .recovery_memory import RecoveryMemory
from .repair_demo import correction_rules
from .reviewed_repair import RepairSession
from .staged_understanding import StagedTaskInterpreter
from .understanding import reject_constant, strict_object
from .verification import VerifierAgent
from .verification_adapters import diagnosis_rules, outcome_checks
from .work_adapters import READS


# Retry rights are reviewed independently of registration and pinned to a version.
_EXTRA_REPEATABLE = frozenset({
    ("software_engineering", "inspect_module", 1),
    ("research_assistant", "search_document", 1),
    ("business_automation", "route_ticket", 1),
})


def _policies(validator):
    by_name = {item.contract.name: item for item in READS}

    def extend(previous):
        def check(name, args, source):
            if name in by_name:
                return by_name[name].policy(args, source)
            if previous:
                return previous(name, args, source)
        return check

    for domain in {item.contract.domain for item in READS}:
        validator.policies[domain] = extend(validator.policies.get(domain))


def _repairs():
    rules = correction_rules()
    for item in READS:
        extra = item.repair_rules()
        if rules.keys() & extra.keys():
            raise ValueError("Conflicting repair registrations")
        rules.update(extra)
    return rules


def build_coordinator(config, *, use_memory=False, budget=RunBudget(), read_failure_observer=None):
    """An isolated catalog. Existing commands retain their original prompts and policies."""
    config = replace(config, workspace=config.workspace.absolute())
    executor = build_executor(config, detect_transient_reads=True)
    checks = outcome_checks(config)
    diagnoses = diagnosis_rules(checks)
    for item in READS:
        if item.contract.permission != "read":
            raise ValueError("Expected a local read")
        if read_failure_observer is not None:
            item = replace(item, failure_observer=read_failure_observer)
        item.register(executor.validator.registry, config.workspace)
        checks[item.key] = partial(item.verify, config.workspace)
        diagnoses[item.key] = item.diagnose
    _policies(executor.validator)
    memory = None
    if use_memory:
        fields = {key: rule.field for key, rule in _repairs().items()}
        memory = RecoveryMemory(config.workspace / "memory", repair_fields=fields)
    return Coordinator(executor, VerifierAgent(checks), DiagnosisAgent(diagnoses), budget=budget,
                       repeatable_reads=REPEATABLE_READS | _EXTRA_REPEATABLE, memory=memory)


def repair_session(service):
    return RepairSession(service, _repairs())


def preview_request(service, objective, model):
    """The local model receives capability descriptions and the request, never file contents."""
    validator = service.executor.validator
    registry = validator.registry
    binding = labelled_read(objective, registry.discover())
    if binding is not None:
        contract, arguments = binding
        decision = confirm_intent(model, objective, contract)
        if decision != "confirmed":
            return blocked("upstream_blocked", upstream_reason="baseline_blocked",
                           upstream_status=decision, stage="selection")
        return preview_tasks(service, objective, [
            {"source": objective, "capability": contract["name"], "arguments": arguments}])
    interpreter = StagedTaskInterpreter(registry, model)
    decomposition = DecompositionEngine(registry, interpreter, model)
    plan = DependencyEngine(decomposition, registry=registry, roles=validator.roles).preview(objective)
    return validator.validate(plan, objective=objective)


def preview_tasks(service, objective, actions):
    """Explicit local task spans use the same contracts, dependencies and validation as model output."""
    validator = service.executor.validator
    planner = PlanningEngine(validator.registry)
    catalog = {c["name"]: c for c in validator.registry.discover()}
    if type(actions) is not list or not 1 <= len(actions) <= MAX_TASKS:
        return blocked("invalid_tasks")
    tasks, steps = [], []
    for n, item in enumerate(actions, 1):
        tid = f"task_{n}"
        if (type(item) is not dict or set(item) != {"capability", "source", "arguments"}
                or type(item["capability"]) is not str or item["capability"] not in catalog):
            return blocked("invalid_task", task_id=tid)
        name, source = item["capability"], item["source"]
        contract = catalog[name]
        local = planner.plan({
            "status": "understood", "objective": source, "domains": [contract["domain"]],
            "constraints": [], "questions": [], "capabilities": [{
                "domain": contract["domain"], "name": name, "entities": item["arguments"],
                "permission": contract["permission"], "missing_arguments": []}]})
        if local["status"] != "planned":
            return blocked("invalid_task_arguments", task_id=tid)
        tasks.append({"id": tid, "source": source, "status": "planned"})
        steps.append({**local["steps"][0], "task_id": tid, "id": tid + ":" + name})
    plan = infer_dependencies({
        "schema_version": 1, "objective": objective, "constraints": [], "status": "planned",
        "constraint_review_required": False, "execution_authorized": False, "tasks": tasks,
        "steps": steps}, catalog=catalog, roles=validator.roles)
    return validator.validate(plan, objective=objective)


def _load(path):
    if not path.is_file():
        raise ValueError("Expected a file")
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Input too large")
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=strict_object,
                      parse_constant=reject_constant)


def _preview(args, config, service):
    try:
        if args.plan_file:
            return service.executor.validator.validate(_load(args.plan_file), objective=args.request,
                                                       expected_sha256=args.expected_sha256)
        if args.tasks_file:
            report = preview_tasks(service, args.request, _load(args.tasks_file))
        else:
            report = preview_request(service, args.request, OllamaClient(config))
    except (ValueError, OSError, RuntimeError):
        return blocked("preview_unavailable")
    if args.save_plan and report["status"] != "blocked":
        if args.save_plan.suffix.lower() != ".json":
            return blocked("expected_json_destination")
        try:
            with args.save_plan.open("x", encoding="utf-8") as stream:
                json.dump(report["plan"], stream, allow_nan=False, indent=2)
        except FileExistsError:
            return blocked("plan_file_exists")
        except OSError:
            return blocked("cannot_save_plan")
    return report


def _show(data):
    print(json.dumps(data, indent=2, allow_nan=False))


def main(argv=None):
    parser = execution_parser(__doc__)
    parser.add_argument("--strategies-file", type=Path,
                        help="Save a redacted report of review options for a supervised run")
    parser.add_argument("--show-strategies", action="store_true",
                        help="Show local proposed values on stderr before any optional review")
    parser.add_argument("--diagnosis-file", type=Path,
                        help="Check failure causes using local observations and save a new JSON report")
    parser.add_argument("--evidence-file", type=Path,
                        help="Save a redacted observation to a new JSON file outside the workspace")
    parser.add_argument("--tasks-file", type=Path, help="Preview an explicit task list offline")
    parser.add_argument("--memory", action="store_true", help="Use local Phase 5C recovery history")
    parser.add_argument("--repair", action="store_true", help="Offer one separately reviewed correction")
    parser.add_argument("--retry-step", action="append", default=[], help="Grant retry on this exact read")
    parser.add_argument("--max-retries", type=int, choices=(1, 2, 3))
    parser.add_argument("--max-calls", type=int, default=12)
    parser.add_argument("--max-seconds", type=float, default=300)
    args = parser.parse_args(argv)
    if args.plan_file and args.tasks_file:
        parser.error("Choose one input file")
    if args.expected_sha256 is not None and not args.plan_file:
        parser.error("--expected-sha256 requires --plan-file")
    if args.execute and not (args.plan_file and args.expected_sha256):
        parser.error("Execution requires a saved plan and reviewed digest")
    if not args.execute and (args.memory or args.repair or args.retry_step or args.approve_step
                             or args.review_dependencies):
        parser.error("Execution options require --execute")
    if args.max_retries and not args.retry_step:
        parser.error("--max-retries needs --retry-step")
    try:
        budget = RunBudget(args.max_calls, args.max_seconds)
        retry = RecoveryPolicy(tuple(args.retry_step), args.max_retries or 1) if args.retry_step else None
    except ValueError as exc:
        parser.error(str(exc))
    config = Config.from_env()
    if args.strategies_file is not None or args.show_strategies:
        if not args.execute:
            parser.error("Recovery suggestions require an approved execution")
        from .strategy_cli import run_with_strategies
        return run_with_strategies(args, config, budget, retry, parser, _run)
    if args.diagnosis_file is not None:
        from .diagnostic_session import run_with_diagnostics
        return run_with_diagnostics(args, config, budget, retry, parser, _run)
    service = build_coordinator(config, budget=budget, use_memory=args.memory)
    if args.evidence_file is None:
        return _run(args, config, service, retry)

    import sys
    from .evidence import EvidenceRecorder, open_report, write_report
    recorder = EvidenceRecorder(service.executor.validator.registry)
    try:
        stream = open_report(args.evidence_file, config.workspace,
                             reserved=(args.plan_file, args.tasks_file, args.save_plan))
    except (OSError, RuntimeError, ValueError):
        parser.error("Evidence requires a new, separate .json file outside the workspace")
    try:
        status = _run(args, config, service, retry, recorder.record)
    finally:
        try:
            with stream:
                write_report(stream, recorder)
        except (OSError, ValueError):
            print("Evidence save failed. Check the original result before any rerun.", file=sys.stderr)
    return status


def _run(args, config, service, retry, observe=None):
    report = _preview(args, config, service)
    if observe:
        observe("preview", report)
    if report["status"] == "blocked" or not args.execute:
        _show(report)
        return int(report["status"] == "blocked")
    approval = ExecutionApproval(args.expected_sha256, tuple(args.approve_step),
                                 args.review_dependencies, retry)
    session = repair_session(service)
    result = session.start(report["plan"], objective=args.request, approval=approval)
    _show(result)
    if observe:
        observe("execution", result, report["plan"])
    offer = result.get("repair", {})
    if not args.repair or offer.get("status") != "correction_required":
        return {"failed": 2, "blocked": 1}.get(result["status"], 0)
    try:
        correction = input(f"Correct {offer['field']} or press Enter to stop: ")
        if not correction:
            return 2
        revised = session.propose(correction)
        _show(revised)
        if observe:
            observe("repair_preview", revised)
        if revised["status"] != "review_required":
            return 2
        token = input("Review the new plan and paste its repair_sha256 to approve: ")
    except (KeyboardInterrupt, EOFError):
        return 2
    final = session.resume(reviewed_sha256=token.strip())
    _show(final)
    if observe:
        observe("continuation", final, revised["remaining_plan"])
    return 0 if final.get("verified") else 2


if __name__ == "__main__":
    raise SystemExit(main())
