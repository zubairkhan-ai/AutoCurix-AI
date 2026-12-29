"""Validate the redacted 6B interchange format before deriving explanations."""
from collections import Counter
import re

from .evidence import _REJECTIONS, _STOP_CLASSES, _UPSTREAM, _identifier
from .plan_validation import _snapshot


class InvalidEvidence(ValueError):
    """Public errors never contain a caller-supplied value."""


def _require(ok):
    if not ok:
        raise InvalidEvidence("Inconsistent Phase 6B evidence")


def _integer(value, low=0, high=2_000_000_000):
    return type(value) is int and low <= value <= high


def _facts(code, facts):
    _require(type(facts) is dict)
    if code in ("MODULE_SYNTAX_ERROR", "PYTHON_SYNTAX_ERROR"):
        _require(set(facts) == {"line"} and _integer(facts["line"], 1, 2_000_000))
    elif code in ("TARGET_NOT_FOUND", "UNKNOWN_TICKET_CATEGORY"):
        count = "column_count" if code == "TARGET_NOT_FOUND" else "category_count"
        _require(set(facts) == {count, "requested_present"} and _integer(facts[count], 1, 100)
                 and facts["requested_present"] is False)
    elif code == "QUERY_NOT_FOUND":
        _require(set(facts) == {"matches"} and _integer(facts["matches"], 0, 0))
    elif code in ("DOCUMENT_NOT_FOUND", "MODULE_NOT_FOUND"):
        _require(set(facts) == {"requested_file_matched"} and facts["requested_file_matched"] is True)
    elif code == "TEMPORARY_EXECUTION":
        _require(set(facts) == {"io_condition"} and facts["io_condition"] in (
            "resource_busy", "read_timeout", "sharing_violation", "unspecified"))
    else:
        _require(not facts)


def _attempt(event, contract, rules):
    code, category = event["code"], event["category"]
    if event["origin"] == "verifier":
        expected = {"artifact_changed": "integrity", "source_changed": "integrity",
                    "time_budget_exhausted": "budget"}.get(code, "verification")
        _require(code in _REJECTIONS | {"verification_failed"} and category == expected)
        _require(not ({"stage", "field", "facts"} & event.keys()))
        return
    _require(event["origin"] == "tool")
    if category == "unknown":
        _require(code in ("inconsistent_evidence", "unrecognized_failure")
                 and not ({"stage", "field", "facts"} & event.keys()))
        return
    if code == "TEMPORARY_EXECUTION":
        _require(category == "transient" and event["stage"] == "execution" and "field" not in event)
    else:
        rule = rules[contract][code]
        stages = rule.stage if isinstance(rule.stage, tuple) else (rule.stage,)
        _require(category == rule.category and event["stage"] in stages and event.get("field") == rule.field)
    _facts(code, event["facts"])


def _stop(event, record, steps, catalog):
    phase = record["phase"]
    origin = {"preview": "planning", "repair_preview": "repair"}.get(phase, "supervisor")
    _require(event["origin"] == origin and event["ref"] == "#/reason")
    _require("step_id" not in event or event["step_id"] in steps)
    _require(not ({"facts", "field", "attempt"} & event.keys()))
    code = event["code"]
    _require(code in _STOP_CLASSES or code == "unknown_stop")
    category = _STOP_CLASSES.get(code, "unknown")
    if "upstream_status" in event:
        _require(code == "upstream_blocked")
        category = _UPSTREAM[event["upstream_status"]]
    if "stage" in event:
        stage = event["stage"]
        _require(code == "upstream_blocked" and (stage in ("selection", "selection_review")
                 or stage in ["extraction:" + name for name in catalog]))
    _require(category == event["category"])
    if code == "retry_budget_exhausted":
        budget = record["budget"]
        _require(budget["max_retries"] == budget["retries_used"] > 0 and len(record["events"]) > 1)
        last = record["events"][-2]
        _require(last["code"] == "TEMPORARY_EXECUTION" and last["step_id"] == event["step_id"]
                 and steps[event["step_id"]]["status"] == "failed")


def _steps(record, catalog):
    seen, affected = {}, set()
    halted = False
    for step in record["steps"]:
        sid, name = step["step_id"], step["capability"]
        c = catalog[name]
        _require(re.fullmatch(r"task_[1-9][0-9]?:" + re.escape(name), sid) and sid not in seen)
        _require(step["domain"] == c["domain"] and step["permission"] == c["permission"]
                 and _integer(step["contract_version"], 1) and step["contract_version"] == c["version"])
        parents = step["depends_on"]
        _require(type(parents) is list and len(parents) == len(set(parents)) and seen.keys() >= set(parents))
        state = step["status"]
        _require(state in ("skipped", "succeeded", "failed") and step["verified"] is (state == "succeeded")
                 and type(step["artifact_verified"]) is bool and (not step["artifact_verified"] or step["verified"]))
        if state == "skipped":
            _require(_integer(step["attempts"], 0, 0))
            if affected.intersection(parents):
                _require(step["impact"] == "downstream")
                affected.add(sid)
            elif step["impact"] == "stopped_before":
                _require(not halted)
                affected.add(sid)
            else:
                _require(step["impact"] == "not_reached")
        else:
            _require(not halted and "impact" not in step and _integer(step["attempts"], 1, 4))
            if state == "failed":
                affected.add(sid)
        halted = state != "succeeded"
        seen[sid] = step
    return seen


def _events(record, steps, rules, catalog):
    # Reconstruct the exact permitted event positions from the attempt counts.
    events = record["events"]
    cursor = 0
    for i, step in enumerate(steps.values()):
        attempts = step["attempts"]
        for n in range(1, attempts + 1):
            if n == attempts and step["verified"]:
                break
            event = events[cursor]
            cursor += 1
            _require("upstream_status" not in event and event["step_id"] == step["step_id"]
                     and _integer(event["attempt"], n, n))
            _attempt(event, (step["domain"], step["capability"], step["contract_version"]), rules)
            if event.get("field") is not None:
                _require(event["field"] in catalog[step["capability"]]["input_schema"]["properties"])
            if n < attempts:
                _require(event["code"] in ("TEMPORARY_EXECUTION", "inconsistent_evidence"))
                suffix = f"prior_failures/{n - 1}"
            else:
                suffix = "outcome" if event["origin"] == "tool" else "verification"
            _require(event["ref"] == f"#/steps/{i}/{suffix}")
    if cursor < len(events):
        _require(len(events) == cursor + 1 and record["status"] in ("failed", "blocked"))
        _stop(events[-1], record, steps, catalog)
    elif record["status"] in ("failed", "blocked"):
        _require(any(s["status"] == "failed" for s in steps.values()))


def _record(record, catalog, rules):
    phase, state = record["phase"], record["status"]
    _require(phase in ("execution", "preview", "repair_preview", "continuation"))
    _require(record["verified"] is (state == "succeeded"))
    rows, events = record["steps"], record["events"]
    _require(type(rows) is list and len(rows) <= 48 and type(events) is list and len(events) <= 52)
    if state == "incomplete":
        _require(not rows and events == [{"origin": "observer", "category": "unknown",
                                         "code": "inconsistent_record", "ref": "#"}])
        return
    if phase in ("preview", "repair_preview"):
        _require(state in ("valid", "review_required", "blocked") and not rows)
    else:
        _require(state in ("succeeded", "failed", "blocked") and bool(rows) == (state != "blocked"))
    if rows:
        _require(_identifier(record["run_id"]))
    else:
        _require("run_id" not in record)
    steps = _steps(record, catalog)
    if rows or "budget" in record:
        budget = record["budget"]
        for field, cap in (("max_calls", 48), ("calls_used", 48), ("max_retries", 3), ("retries_used", 3)):
            _require(_integer(budget[field], 0, cap))
        _require(sum(s["attempts"] for s in rows) == budget["calls_used"] <= budget["max_calls"])
        _require(sum(max(0, s["attempts"] - 1) for s in rows) == budget["retries_used"] <= budget["max_retries"])
    if "history" in record:
        history = record["history"]
        _require(_integer(history["prior_failures"]) and _integer(history["verified_corrections"])
                 and history["verified_corrections"] <= history["prior_failures"])
    if state == "succeeded":
        resolution = "verified_correction" if phase == "continuation" else (
            "recovered_after_retry" if events else "verified")
        _require(record["resolution"] == resolution and all(s["verified"] for s in rows)
                 and all(e["category"] == "transient" for e in events))
    else:
        _require("resolution" not in record)
    _events(record, steps, rules, catalog)


def _links(records):
    runs, corrections = {}, {}
    for index, record in enumerate(records):
        if "run_id" in record:
            _require(record["run_id"] not in runs)
            runs[record["run_id"]] = index
        if record.get("resolution") != "verified_correction":
            continue
        prior = runs[record["original_run_id"]]
        previous = records[prior]
        cut = record["reused_count"]
        _require(prior < index and prior not in corrections and previous["phase"] == "execution"
                 and previous["status"] == "failed" and _integer(cut, 0, len(previous["steps"]) - 1))
        before = previous["steps"]
        _require(all(s["artifact_verified"] for s in before[:cut]) and before[cut]["status"] == "failed")
        terminal = previous["events"][-1]
        _require(terminal["origin"] == "tool" and terminal["code"] != "TEMPORARY_EXECUTION"
                 and terminal["step_id"] == before[cut]["step_id"])
        for old, new in zip(before[cut:], record["steps"], strict=True):
            _require(new["original_step_id"] == old["step_id"] and new["capability"] == old["capability"]
                     and new["permission"] == "read")
        corrections[prior] = index
    return corrections


def validate(document, catalog, rules):
    """Detach bounded JSON and check bindings. No file or tool access here."""
    try:
        data, _ = _snapshot(document)
        _require(data["kind"] == "failure_evidence" and data["execution_authorized"] is False
                 and _integer(data["schema_version"], 1, 1))
        records = data["records"]
        _require(type(records) is list and len(records) <= 128)
        counts = Counter()
        for record in records:
            _record(record, catalog, rules)
            counts.update(e["category"] for e in record["events"])
        _require(dict(counts) == data["event_counts"] and all(_integer(n, 1) for n in data["event_counts"].values()))
        return records, _links(records)
    except (TypeError, IndexError, AttributeError, KeyError, ValueError, OverflowError, RecursionError):
        raise InvalidEvidence("Invalid or inconsistent Phase 6B evidence") from None
