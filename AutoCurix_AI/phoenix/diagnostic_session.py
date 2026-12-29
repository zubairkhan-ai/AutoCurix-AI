"""Optional in-process checks on failures from a single trusted local workflow."""
from contextlib import ExitStack
from dataclasses import dataclass
import json
import sys

from .coordination import RunBudget
from .diagnostic_checks import Check, local_check, outcome_check
from .domains import build_coordinator
from .evidence import EvidenceRecorder, open_report, write_report
from .plan_validation import _snapshot
from .root_cause import RootCauseEngine
from .verification import key


@dataclass(frozen=True)
class _Observation:
    binding: str
    content: str
    check: Check | None


def _binding(contract, args, code, line):
    return _snapshot([list(contract), args, code, line])[1]


class DiagnosticSession:
    """Use service as normal and record its results in order. No execution API.

    The local read hook receives the same decoded text as the failed operation.
    It retains only a check verdict and private comparison digests. No process
    globals, cross-session cache, file reopening or extra model requests.
    """

    def __init__(self, config, *, use_memory=False, budget=RunBudget()):
        self._pending = {}
        self._original = {}
        self._checks = {}
        self.service = build_coordinator(config, use_memory=use_memory, budget=budget,
                                         read_failure_observer=self._capture)
        registry = self.service.executor.validator.registry
        self._history = EvidenceRecorder(registry)
        self._engine = RootCauseEngine(registry)

    def _capture(self, contract, text, content, args, failure_id, code, line):
        if code not in {"QUERY_NOT_FOUND", "MODULE_SYNTAX_ERROR", "UNKNOWN_TICKET_CATEGORY"}:
            return
        if len(self._pending) >= 48:
            return
        self._pending[failure_id] = _Observation(
            _binding(contract, args, code, line), content,
            local_check(contract, code, text, args, line))

    def _failure(self, record, event, ref, plan, result):
        index = next(i for i, step in enumerate(record["steps"]) if step["step_id"] == event["step_id"])
        step = plan["steps"][index]
        outcome = result["steps"][index]["outcome"]
        args, details = step["arguments"], outcome["evidence"]
        contract, code = key(step), event["code"]
        observation = self._pending.pop(outcome["failure_id"], None)
        check = outcome_check(contract, code, args, details)
        if observation is not None:
            if observation.binding != _binding(contract, args, code, details.get("line")):
                # An unpaired read cannot be used as a proof.
                return
            check = observation.check or check
            if code in ("QUERY_NOT_FOUND", "UNKNOWN_TICKET_CATEGORY"):
                # Compare only the same resource and unchanged non-corrected fields.
                fixed = {k: v for k, v in args.items() if k != event["field"]}
                self._original[record["run_id"]] = (
                    ref, contract, event["field"], _snapshot(fixed)[1],
                    _snapshot(args)[1], observation.content)
        if check:
            self._checks[ref] = [check]

    def _correction(self, record, plan, result):
        original = self._original.get(record["original_run_id"])
        if not original or not record["steps"][0]["artifact_verified"]:
            return
        ref, contract, field, binding, old_args, content = original
        step, row = plan["steps"][0], result["steps"][0]
        args = step["arguments"]
        fixed = {k: v for k, v in args.items() if k != field}
        if (key(step) != contract or field not in args or _snapshot(fixed)[1] != binding
                or old_args == _snapshot(args)[1]):
            return
        verified = row["verification"]["sha256"]
        payload = row["outcome"]["result"]
        if field == "category":
            candidate = "category_label_difference"
            linked = (row["verification"]["code"] == "ticket_policy_match"
                      and payload.get("dispatched") is False
                      and all(payload.get(k) == v for k, v in args.items()))
        else:
            candidate = "phrase_difference"
            linked = (row["verification"]["code"] == "local_line_citations"
                      and payload.get("document") == args["document"]
                      and type(payload.get("matching_lines")) is int and payload["matching_lines"] > 0)
        if payload.get("sha256") != verified or not linked:
            check = Check("concurrent_revision", "resource_content", "conflict",
                          "verification_binding_disagrees")
        elif verified == content:
            # This establishes the effect of the one changed field at the two
            # observed endpoints. It cannot establish the user's intention.
            self._checks.setdefault(ref, []).append(
                Check(candidate, "controlled_comparison", "confirmed",
                      "reviewed_field_matched_identical_resource_bytes"))
            check = Check("concurrent_revision", "resource_content", "contradicted",
                          "identical_bytes_at_both_observations")
        else:
            check = Check("concurrent_revision", "resource_content", "supported",
                          "resource_and_reviewed_field_both_changed")
        self._checks.setdefault(ref, []).append(check)

    def record(self, phase, result, plan=None):
        """Record a trusted coordinator result, with the plan used for dispatch."""
        self._history.record(phase, result, plan)
        if phase not in ("execution", "continuation"):
            return
        records = self._history.snapshot()["records"]
        record = records[-1]
        try:
            for n, event in enumerate(record["events"]):
                if (event["origin"] == "tool" and event["category"] != "unknown"
                        and event["ref"].endswith("/outcome")):
                    ref = f"#/records/{len(records) - 1}/events/{n}"
                    self._failure(record, event, ref, plan, result)
            if record.get("resolution") == "verified_correction":
                self._correction(record, plan, result)
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
            # Preserve the standard timeline. Never upgrade an incomplete probe
            # or allow its failure to interrupt a separately reviewed workflow.
            if record.get("run_id"):
                self._original.pop(record["run_id"], None)
        finally:
            self._pending.clear()

    def snapshot(self):
        """The unmodified, redacted Phase 6B timeline."""
        return self._history.snapshot()

    def diagnose(self, hypotheses=None):
        return self._engine._analyze(self.snapshot(), hypotheses, self._checks)


def run_with_diagnostics(args, config, budget, retry, parser, run):
    """Reuse the normal approval and execution path exactly once, even on export errors."""
    session = DiagnosticSession(config, use_memory=args.memory, budget=budget)
    reserved = (args.plan_file, args.tasks_file, args.save_plan)
    with ExitStack() as files:
        try:
            if args.evidence_file and (args.evidence_file.exists() or args.evidence_file.is_symlink()
                                       or args.evidence_file.suffix.lower() != ".json"
                                       or args.evidence_file.resolve().is_relative_to(config.workspace.resolve())
                                       or not args.evidence_file.parent.is_dir()):
                parser.error("Use a new evidence JSON file outside the workspace")
            target = files.enter_context(open_report(
                args.diagnosis_file, config.workspace, reserved=(*reserved, args.evidence_file)))
            if args.evidence_file:
                evidence = files.enter_context(open_report(
                    args.evidence_file, config.workspace, reserved=reserved))
        except (OSError, ValueError, RuntimeError):
            parser.error("Reports need separate new JSON files outside the workspace")
        try:
            return run(args, config, session.service, retry, session.record)
        finally:
            if args.evidence_file:
                try:
                    write_report(evidence, session)
                    evidence.flush()
                except (OSError, ValueError):
                    print("Evidence export failed. Check the original result.", file=sys.stderr)
            try:
                json.dump(session.diagnose(), target, indent=2, allow_nan=False)
                target.write("\n")
                target.flush()
            except (OSError, ValueError):
                print("Diagnosis export failed. Check the original result.", file=sys.stderr)
