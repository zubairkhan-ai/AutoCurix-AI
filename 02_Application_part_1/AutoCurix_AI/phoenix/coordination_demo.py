"""Preview with the existing planner, or supervise execution of a reviewed plan."""
from dataclasses import replace
import re

from .controlled_recovery import RecoveryPolicy
from .coordination import Coordinator, RunBudget
from .domain_adapters import REPEATABLE_READS
from .diagnosis import DiagnosisAgent
from .execution_demo import build_executor, execution_parser, run_cli
from .verification import VerifierAgent
from .verification_adapters import outcome_checks, diagnosis_rules


# Trusted diagnosis-to-field mappings. Other adapters opt in independently.
REPAIR_FIELDS = {
    ("data_science", "TARGET_NOT_FOUND", "request_target_correction"): "target",
    ("data_science", "DATASET_NOT_FOUND", "request_dataset"): "file_name",
    ("data_science", "UNKNOWN_MODEL", "request_model_correction"): "model",
    ("software_engineering", "PYTHON_SYNTAX_ERROR", "request_source_correction"): "source",
}


def build_coordinator(config, *, budget=RunBudget(), use_memory=False):
    config = replace(config, workspace=config.workspace.absolute())
    memory = None
    if use_memory:
        from .recovery_memory import RecoveryMemory
        memory = RecoveryMemory(config.workspace / "memory", repair_fields=REPAIR_FIELDS)
    checks = outcome_checks(config)
    return Coordinator(build_executor(config, detect_transient_reads=True), VerifierAgent(checks),
                       DiagnosisAgent(diagnosis_rules(checks)), budget=budget,
                       repeatable_reads=REPEATABLE_READS, memory=memory)


def main(argv=None):
    parser = execution_parser(__doc__)
    parser.add_argument("--max-calls", type=int, default=12, help="Top-level tool calls per run")
    parser.add_argument("--max-seconds", type=float, default=300, help="Execution time checked between calls")
    parser.add_argument("--retry-step", action="append", default=[], metavar="STEP_ID",
                        help="Allow a temporary failure retry on this exact read step. Repeat for more steps.")
    parser.add_argument("--max-retries", type=int, choices=(1, 2, 3),
                        help="Total extra attempts shared by all --retry-step IDs (default 1)")
    parser.add_argument("--memory", action="store_true",
                        help="Use local history for approved retry timing and correction advice")
    parser.add_argument("--resolves", metavar="RUN_ID",
                        help="Link this reviewed correction to one earlier failed run")
    args = parser.parse_args(argv)
    if args.memory and not args.execute:
        parser.error("--memory requires --execute")
    if args.resolves is not None:
        if not args.memory or not re.fullmatch("[0-9a-f]{32}", args.resolves):
            parser.error("--resolves requires --memory and a 32-character lowercase hex run ID")
    if args.max_retries is not None and not args.retry_step:
        parser.error("--max-retries requires --retry-step")
    if args.retry_step and not args.execute:
        parser.error("--retry-step is valid only with --execute")
    try:
        budget = RunBudget(args.max_calls, args.max_seconds)
        if args.retry_step:
            args.recovery = RecoveryPolicy(tuple(args.retry_step), args.max_retries or 1)
    except ValueError as exc:
        parser.error(str(exc))
    return run_cli(args, engine_factory=lambda config: build_coordinator(
        config, budget=budget, use_memory=args.memory))


if __name__ == "__main__":
    raise SystemExit(main())
