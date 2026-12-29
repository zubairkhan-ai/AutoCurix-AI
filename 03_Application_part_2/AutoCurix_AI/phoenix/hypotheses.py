"""Generate advisory root-cause hypotheses from a saved Phase 6B evidence report."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .config import Config
from .evidence import open_report
from .evidence_rules import Rule, rules_for
from .hypothesis_input import InvalidEvidence, validate
from .hypothesis_rules import Candidate, propose
from .plan_validation import MAX_BYTES
from .understanding import reject_constant, strict_object


def _groups(events):
    """Combine consecutive equal observations on one step, retaining every reference."""
    groups = []
    for index, event in enumerate(events):
        if groups and event["code"] == "TEMPORARY_EXECUTION":
            prior = events[groups[-1][-1]]
            if all(event.get(k) == prior.get(k) for k in ("step_id", "code", "facts")):
                groups[-1].append(index)
                continue
        groups.append([index])
    return groups


def _downstream(steps, sid):
    affected, skipped = {sid}, []
    for step in steps:
        if step.get("impact") == "downstream" and affected.intersection(step["depends_on"]):
            affected.add(step["step_id"])
            skipped.append(step["step_id"])
    return skipped


class HypothesisEngine:
    """A read-only projection. Only the host provides trusted adapter definitions."""

    def __init__(self, registry, *, extensions=None):
        self._catalog = {c["name"]: c for c in registry.discover()}
        self._rules = {}
        self._extra = {}
        for c in self._catalog.values():
            contract = c["domain"], c["name"], c["version"]
            self._rules[contract] = rules_for(contract)
        for contract, entries in (extensions or {}).items():
            if contract not in self._rules:
                raise ValueError("Unknown hypothesis contract")
            for code, (rule, candidates) in entries.items():
                if (code in self._rules[contract] or code == "TEMPORARY_EXECUTION"
                        or not isinstance(rule, Rule) or not 1 <= len(candidates) <= 3
                        or not all(isinstance(c, Candidate) for c in candidates)):
                    raise ValueError("Invalid or duplicate hypothesis rule")
                self._rules[contract][code] = rule
                self._extra[contract, code] = tuple(candidates)

    def _incident(self, records, index, group, corrections):
        record = records[index]
        event = record["events"][group[0]]
        base = f"#/records/{index}"
        refs = [f"{base}/events/{n}" for n in group]
        case = {"phase": record["phase"], "origin": event["origin"], "category": event["category"],
                "code": event["code"], "evidence_refs": refs, "context_refs": [],
                "occurrences": len(group), "follow_up": "none"}
        for k in ("field", "stage", "upstream_status", "facts"):
            if k in event:
                case[k] = event[k]
        corrected = recovered = False
        custom = None
        step_id = event.get("step_id")
        if step_id:
            pos, step = next((n, s) for n, s in enumerate(record["steps"]) if s["step_id"] == step_id)
            contract = step["domain"], step["capability"], step["contract_version"]
            case.update(step_id=step_id, domain=step["domain"], capability=step["capability"],
                        contract_version=step["contract_version"])
            case["context_refs"].append(f"{base}/steps/{pos}")
            if event["origin"] == "tool":
                custom = self._extra.get((contract, event["code"]))
            if "attempt" in event:
                case["attempts"] = [record["events"][i]["attempt"] for i in group]
            if event["code"] == "TEMPORARY_EXECUTION" and step["verified"]:
                recovered = True
                case["follow_up"] = "step_verified_after_retry"
                case["follow_up_ref"] = f"{base}/steps/{pos}"
            elif group[-1] == len(record["events"]) - 1 and index in corrections:
                corrected = True
                case["follow_up"] = "verified_correction"
                case["follow_up_ref"] = f"#/records/{corrections[index]}/steps/0"
                case["context_refs"].append(case["follow_up_ref"])
            if event["origin"] == "tool" and group[-1] == len(record["events"]) - 1 and "history" in record:
                case["context_refs"].append(base + "/history")
                case["prior_verified_corrections"] = record["history"]["verified_corrections"]
            terminal = (event.get("attempt") == step["attempts"] and step["status"] == "failed")
            if terminal or step.get("impact") == "stopped_before":
                case["downstream_skips"] = _downstream(record["steps"], step_id)
        if event["category"] == "budget" and "budget" in record:
            case["context_refs"].append(base + "/budget")
            case["budget"] = {k: record["budget"][k] for k in
                              ("max_calls", "calls_used", "max_retries", "retries_used")}
        if event["origin"] == "supervisor" and group[0] > 0:
            prior = record["events"][group[0] - 1]
            if prior.get("step_id") == step_id and prior["origin"] == "tool":
                case["preceding_event_ref"] = f"{base}/events/{group[0] - 1}"
        alternatives = custom or propose(event, repeated=len(group) > 1,
                                         recovered=recovered, corrected=corrected,
                                         prior_corrections=case.get("prior_verified_corrections", 0))
        case["candidates"] = [asdict(c) for c in alternatives]
        case["status"] = "proposed" if alternatives else "insufficient_evidence"
        return case

    def generate(self, document):
        records, corrections = validate(document, self._catalog, self._rules)
        incidents = [self._incident(records, i, group, corrections)
                     for i, record in enumerate(records) for group in _groups(record["events"])]
        return {"schema_version": 1, "kind": "root_cause_hypotheses",
                "execution_authorized": False, "diagnosis_confirmed": False,
                "summary": {"records": len(records), "events": sum(len(r["events"]) for r in records),
                            "incidents": len(incidents),
                            "with_candidates": sum(bool(item["candidates"]) for item in incidents)},
                "incidents": incidents}


def load_evidence(path):
    if not path.is_file() or path.is_symlink() or path.suffix.lower() != ".json":
        raise InvalidEvidence("Expected a local evidence JSON file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InvalidEvidence("Evidence exceeds the size limit")
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=strict_object, parse_constant=reject_constant)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("--output", type=Path, help="Create a new JSON file outside the workspace")
    args = parser.parse_args(argv)
    from .domains import build_coordinator
    config = Config.from_env()
    # Discover the same contracts as the installed workflow. No plan, model or handler is invoked.
    registry = build_coordinator(config).executor.validator.registry
    try:
        report = HypothesisEngine(registry).generate(load_evidence(args.evidence))
    except (OSError, ValueError, RecursionError, OverflowError):
        parser.error("Expected a consistent Phase 6B failure_evidence JSON report")
    output = json.dumps(report, allow_nan=False, indent=2)
    if args.output:
        try:
            with open_report(args.output, config.workspace, reserved=(args.evidence,)) as stream:
                stream.write(output + "\n")
        except (OSError, ValueError, RuntimeError):
            parser.error("Cannot write report. Use a new JSON file outside the workspace.")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
