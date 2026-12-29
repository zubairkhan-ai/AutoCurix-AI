"""Read-only, per-workflow failure classification. Never execute, approve or retry."""
from collections import Counter
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import re

from .diagnosis import _STOPS
from .evidence_rules import Rule, classify, rules_for
from .plan_validation import _snapshot
from .planning import _fingerprint
from .verification import key


_STOP_CLASSES = {code: finding.category for code, finding in _STOPS.items()}
_STOP_CLASSES.update({
    "upstream_blocked": "planning", "preview_unavailable": "planning",
    "unsupported_action": "planning", "invalid_decomposition": "planning",
    "invalid_plan": "validation", "contract_changed": "validation",
    "unknown_capability": "validation", "ungrounded_argument": "validation",
    "missing_argument": "validation", "invalid_argument": "validation",
    "invalid_ticket_fields": "validation", "invalid_search_phrase": "validation",
    "plan_file_exists": "conflict", "cannot_save_plan": "io",
    "dependency_not_satisfied": "dependency", "repair_approval_required": "approval",
    "no_pending_preview": "review", "unknown_correction_choice": "review",
    "invalid_correction": "review", "changed_dependencies": "integrity",
    "unsafe_log_directory": "access", "recovery_unavailable": "configuration",
})
_UPSTREAM = {"clarification_required": "input", "unsupported": "unsupported",
             "invalid_llm_response": "model_response", "llm_unavailable": "availability"}
_REJECTIONS = frozenset("""
    result_mismatch source_changed verifier_error invalid_result invalid_verifier_response
    time_budget_exhausted artifact_changed artifact_mismatch output_binding_mismatch
    evidence_mismatch listing_mismatch syntax_mismatch csv_content_mismatch
    model_integrity_mismatch model_mismatch seed_mismatch target_mismatch
    classification_metric_mismatch regression_metric_mismatch
""".split())


def _count(value):
    return type(value) is int and 0 <= value <= 2_000_000_000


def _identifier(value):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{32}", value)


def _stop(result, phase, catalog):
    code = result.get("reason")
    if type(code) is not str or code not in _STOP_CLASSES:
        code = "unknown_stop"
    origin = {"preview": "planning", "repair_preview": "repair"}.get(phase, "supervisor")
    event = {"origin": origin, "category": _STOP_CLASSES.get(code, "unknown"),
             "code": code, "ref": "#/reason"}
    if code == "upstream_blocked":
        detail = result.get("detail", {})
        status = detail.get("upstream_status")
        if type(status) is str and status in _UPSTREAM:
            event.update(category=_UPSTREAM[status], upstream_status=status)
        stage = detail.get("stage")
        if stage in ("selection", "selection_review") or stage in ["extraction:" + n for n in catalog]:
            event["stage"] = stage
    return event


def _events(step, row, index, rules):
    ref = f"#/steps/{index}"
    previous = row.get("prior_failures", [])
    outcome = row.get("outcome", {})
    if (type(previous) is not list or len(previous) > 3 or type(outcome) is not dict
            or not _count(row["attempts"]) or row["attempts"] != len(previous) + int("outcome" in row)):
        raise ValueError("Invalid attempt history")
    for j, failure in enumerate(previous):
        observation = classify(step, failure, rules)
        if observation["category"] != "transient":
            observation = {"category": "unknown", "code": "inconsistent_evidence"}
        yield dict(observation, origin="tool", attempt=j + 1, ref=f"{ref}/prior_failures/{j}")
    if outcome.get("status") == "tool_failed":
        yield dict(classify(step, outcome, rules), origin="tool", attempt=row["attempts"],
                   ref=f"{ref}/outcome")
    verdict = row.get("verification", {})
    if verdict.get("status") == "failed":
        code = verdict.get("code")
        if type(code) is not str or code not in _REJECTIONS:
            code = "verification_failed"
        category = {"time_budget_exhausted": "budget", "artifact_changed": "integrity",
                    "source_changed": "integrity"}.get(code, "verification")
        yield {"category": category, "origin": "verifier", "code": code,
               "attempt": row["attempts"], "ref": f"{ref}/verification"}


class EvidenceRecorder:
    """Observe coordinator results in order. Hold only the exported projection.

    Pass the exact validated plan to record() when the coordinator dispatched
    steps. The digest binds the record to the plan. This is not authentication
    of arbitrary third-party logs. The catalog and optional rules are trusted.
    """

    def __init__(self, registry, *, extra_rules=None):
        self._catalog = {c["name"]: c for c in registry.discover()}
        self._rules = {}
        for c in self._catalog.values():
            contract = c["domain"], c["name"], c["version"]
            self._rules[contract] = rules_for(contract)
        for contract, additions in (extra_rules or {}).items():
            if (contract not in self._rules or self._rules[contract].keys() & additions.keys()
                    or "TEMPORARY_EXECUTION" in additions
                    or any(not isinstance(v, Rule) for v in additions.values())):
                raise ValueError("Unknown contract or conflicting evidence rule")
            self._rules[contract].update(additions)
        self._records = []

    def _step(self, s, row, seen):
        name, sid = s["capability"], s["id"]
        c = self._catalog[name]
        if (not re.fullmatch(r"task_[1-9][0-9]?", s["task_id"]) or sid != f"{s['task_id']}:{name}"
                or sid in seen or not seen.issuperset(s["depends_on"])
                or key(s) != (c["domain"], name, c["version"]) or type(s["contract_version"]) is not int
                or s["contract_hash"] != _fingerprint(c) or s["permission"] != c["permission"]
                or row["step_id"] != sid or row["status"] not in ("succeeded", "failed", "skipped")
                or any(s[k] != row[k] for k in ("domain", "capability", "task_id", "permission", "depends_on"))):
            raise ValueError("Step binding mismatch")
        outcome, proof = row.get("outcome", {}), row.get("verification", {})
        verified = (row["status"] == "succeeded" and outcome.get("status") == "ok"
                    and outcome.get("tool") == name and type(outcome.get("result")) is dict
                    and proof.get("status") == "passed" and type(proof.get("code")) is str)
        if (verified != (row["status"] == "succeeded")
                or (verified and "failure_code" in outcome)
                or (row["status"] == "skipped" and any(k in row for k in
                                                       ("outcome", "verification", "prior_failures")))):
            raise ValueError("Inconsistent verification")
        artifact = proof.get("sha256")
        return {"step_id": sid, "domain": c["domain"], "capability": name,
                "contract_version": c["version"], "permission": c["permission"],
                "depends_on": list(s["depends_on"]), "status": row["status"],
                "attempts": row["attempts"], "verified": verified,
                "artifact_verified": bool(verified and type(artifact) is str
                                          and re.fullmatch("[a-f0-9]{64}", artifact))}

    def _execution(self, report, result, plan):
        snapshot, digest = _snapshot(plan)
        rows = result["steps"]
        if result.get("plan_sha256") != digest or not _identifier(result.get("run_id")):
            raise ValueError("Plan or run mismatch")
        report["run_id"] = result["run_id"]
        seen, affected = set(), set()
        for i, (step, row) in enumerate(zip(snapshot["steps"], rows, strict=True)):
            summary = self._step(step, row, seen)
            sid = step["id"]
            seen.add(sid)
            if row["status"] == "failed" or sid == result.get("stopped_before_step_id"):
                affected.add(sid)
            if row["status"] == "skipped":
                if affected.intersection(step["depends_on"]):
                    summary["impact"] = "downstream"
                    affected.add(sid)
                else:
                    summary["impact"] = "stopped_before" if sid in affected else "not_reached"
            report["steps"].append(summary)
            for event in _events(step, row, i, self._rules):
                report["events"].append(dict(event, step_id=sid))
        history = result.get("memory", {}).get("input") or {}
        if all(_count(history.get(k)) for k in ("prior_failures", "verified_corrections")):
            report["history"] = {k: history[k] for k in ("prior_failures", "verified_corrections")}

    def _project(self, phase, result, plan):
        status = result["status"]
        if (type(result.get("schema_version")) is not int or result["schema_version"] != 1
                or status not in ("valid", "review_required", "succeeded", "failed", "blocked")):
            raise ValueError("Unknown schema or status")
        report = {"phase": phase, "status": status, "verified": False, "steps": [], "events": []}
        if result.get("steps"):
            self._execution(report, result, plan)
        if "budget" in result:
            budget = result["budget"]
            counts = {k: budget[k] for k in ("max_calls", "calls_used", "max_retries", "retries_used")
                      if _count(budget.get(k))}
            attempts = [s["attempts"] for s in report["steps"]]
            if (counts.get("calls_used") != sum(attempts)
                    or counts.get("retries_used") != sum(max(0, n - 1) for n in attempts)):
                raise ValueError("Attempt counts do not match the supervisor")
            for name in ("max_seconds", "elapsed_seconds"):
                value = budget.get(name)
                if type(value) in (int, float) and 0 <= value <= 1_000_000 and math.isfinite(value):
                    counts[name] = round(value, 6)
            report["budget"] = counts
        events = report["events"]
        if status in ("failed", "blocked"):
            reason = result.get("reason")
            # A retry limit, audit or workspace stop remains distinct from any tool failure.
            terminal = events[-1] if events else {}
            if not ((reason == "tool_failed" and terminal.get("ref", "").endswith("/outcome"))
                    or (reason == "verification_failed" and terminal.get("origin") == "verifier")):
                stop = _stop(result, phase, self._catalog)
                sid = result.get("failed_step_id") or result.get("stopped_before_step_id")
                if any(s["step_id"] == sid for s in report["steps"]):
                    stop["step_id"] = sid
                events.append(stop)
        elif status == "succeeded":
            if (result.get("verified") is not True or not report["steps"]
                    or not all(s["verified"] for s in report["steps"])
                    or any(e["category"] != "transient" for e in events)):
                raise ValueError("Incomplete evidence for success")
            report.update(verified=True, resolution="recovered_after_retry" if events else "verified")
        if phase in ("repair_preview", "continuation"):
            link = result if phase == "repair_preview" else result.get("repair", {})
            original = link.get("original_run_id")
            if _identifier(original):
                report.update(original_run_id=original, reused_count=len(link.get("reused", [])))
            if report["verified"]:
                prior = next((r for r in reversed(self._records) if _identifier(original)
                              and r.get("run_id") == original and r["status"] == "failed"), None)
                if not prior or link.get("status") != "verified_correction" or original == report["run_id"]:
                    raise ValueError("Unlinked correction")
                reused = report["reused_count"]
                prefix, suffix = prior["steps"][:reused], prior["steps"][reused:]
                if (not suffix or suffix[0]["status"] != "failed"
                        or [r["step_id"] for r in link["reused"]] != [s["step_id"] for s in prefix]
                        or not all(s["artifact_verified"] for s in prefix)
                        or link["original_step_ids"] != [s["step_id"] for s in suffix]
                        or [s["capability"] for s in suffix] != [s["capability"] for s in report["steps"]]):
                    raise ValueError("Correction step mismatch")
                for current, old in zip(report["steps"], suffix, strict=True):
                    current["original_step_id"] = old["step_id"]
                report["resolution"] = "verified_correction"
        return report

    def record(self, phase, result, plan=None):
        if phase not in ("preview", "execution", "repair_preview", "continuation"):
            raise ValueError("Unrecognized evidence phase")
        try:
            report = self._project(phase, result, plan)
        except (KeyError, ValueError, TypeError, AttributeError, RecursionError, OverflowError):
            # Missing/mismatched records must never upgrade a partial run to a success.
            report = {"phase": phase, "status": "incomplete", "verified": False, "steps": [],
                      "events": [{"origin": "observer", "category": "unknown",
                                  "code": "inconsistent_record", "ref": "#"}]}
        self._records.append(report)

    def snapshot(self):
        counts = Counter(e["category"] for r in self._records for e in r["events"])
        return {"schema_version": 1, "kind": "failure_evidence", "execution_authorized": False,
                "event_counts": dict(counts), "records": deepcopy(self._records)}


def open_report(path: Path, workspace: Path, *, reserved=()):
    """Reserve a new report outside the agent workspace before any execution."""
    if (path.suffix.lower() != ".json" or path.resolve() != Path(os.path.abspath(path))
            or path.resolve().is_relative_to(workspace.resolve())
            or any(p and p.resolve() == path.resolve() for p in reserved)):
        raise ValueError("Use a distinct new JSON file outside the workspace")
    return path.open("x", encoding="utf-8")


def write_report(stream, recorder):
    json.dump(recorder.snapshot(), stream, indent=2, allow_nan=False)
    stream.write("\n")
    stream.flush()
