"""Phase 4C.4. Deterministic validation of schema-v1 dependency previews.

Supply the original objective separately. Validation never calls a model or
capability. A successful report describes a snapshot and grants no authority.
"""
from collections import Counter
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import re

from .decomposition import MAX_TASKS
from .dependencies import infer_dependencies
from .planning import _fingerprint, _typed
from .staged_understanding import (action_support, explicit_arguments, explicit_operation,
                                   restriction_candidate)
from .understanding import reject_constant, strict_object

MAX_BYTES = 2_000_000
_MAX_PER_TASK = 12  # PlanningEngine v1 capability limit per interpretation
_PLAN = {"schema_version", "status", "objective", "execution_authorized", "constraints",
         "constraint_review_required", "dependency_review_required", "tasks", "steps",
         "dependency_evidence", "unresolved_dependency_boundaries"}
_STEP = {"id", "task_id", "capability", "domain", "arguments", "permission",
         "approval_required", "contract_version", "contract_hash", "depends_on"}


class _Invalid(ValueError):
    def __init__(self, code, **detail):
        super().__init__(code)
        self.code, self.detail = code, detail


def _require(test, code, **detail):
    if not test:
        raise _Invalid(code, **detail)


def blocked(code, **detail):
    return {"schema_version": 1, "status": "blocked", "execution_authorized": False,
            "reason": code, "detail": detail, "plan": None}


def _upstream_summary(snapshot, registry):
    """Keep actionable codes, never echo untrusted prompts, values or exception text."""
    reason = snapshot.get("reason")
    detail = snapshot.get("detail")
    summary = {"upstream_reason": reason if type(reason) is str and
               re.fullmatch("[a-z_]{1,80}", reason) else "unknown"}
    if not isinstance(detail, dict):
        detail = {"status": detail}
    status = detail.get("status", detail.get("interpretation_status"))
    if type(status) is str and re.fullmatch("[a-z_]{1,80}", status):
        summary["upstream_status"] = status
    tid = detail.get("task_id")
    if type(tid) is str and tid in {f"task_{n}" for n in range(1, MAX_TASKS + 1)}:
        summary["task_id"] = tid
    stage = detail.get("stage")
    catalog = {c["name"]: c["input_schema"]["properties"] for c in registry.discover()}
    if stage in ("selection", "selection_review") or stage in ["extraction:" + n for n in catalog]:
        summary["stage"] = stage
        error = detail.get("validation_reason")
        if type(error) is str and stage.startswith("extraction:"):
            fields = catalog[stage.split(":", 1)[1]]
            for prefix in ("Ungrounded entity: ", "Invalid argument evidence: "):
                if error.startswith(prefix) and error[len(prefix):] in fields:
                    summary["validation_reason"] = error
    differences = detail.get("argument_differences")
    if isinstance(differences, dict):
        fields = {name: sorted({k for k in keys if type(k) is str and k in catalog[name]})
                  for name, keys in differences.items() if name in catalog and isinstance(keys, list)}
        summary["argument_differences"] = {n: keys for n, keys in fields.items() if keys}
    if type(detail.get("typed_steps_agree")) is bool:
        summary["typed_steps_agree"] = detail["typed_steps_agree"]
    if isinstance(detail.get("questions"), list):
        summary["question_count"] = len(detail["questions"])
    return summary


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _snapshot(value):
    # Reject non-JSON Python inputs rather than coercing keys, tuples or booleans.
    stack = [(value, 0)]
    budget = MAX_BYTES
    while stack:
        obj, depth = stack.pop()
        budget -= 1
        _require(depth <= 32 and budget >= 0, "plan_too_large")
        if type(obj) in (dict, list):
            _require(len(obj) <= 10000, "plan_too_large")
            if type(obj) is dict:
                _require(all(type(k) is str for k in obj), "invalid_json")
                budget -= sum(map(len, obj))
                obj = obj.values()
            stack.extend((v, depth + 1) for v in obj)
        elif type(obj) is str:
            budget -= len(obj)
        else:
            _require(obj is None or type(obj) in (bool, int, float), "invalid_json")
        _require(budget >= 0, "plan_too_large")
    raw = _canonical(value).encode("ascii")
    _require(len(raw) <= MAX_BYTES, "plan_too_large")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def _grounded(value, source):
    """Match a complete literal, including typed JSON and scientific notation."""
    if isinstance(value, str):
        return re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", source) is not None
    if isinstance(value, (dict, list)):
        decoder = json.JSONDecoder(object_pairs_hook=strict_object, parse_constant=reject_constant)
        opening = "{" if isinstance(value, dict) else "["
        for i, char in enumerate(source):
            if char == opening:
                try:
                    parsed, _ = decoder.raw_decode(source, i)
                    if _canonical(value) == _canonical(parsed):
                        return True
                except ValueError:
                    continue
        return False
    if type(value) in (int, float):
        for token in re.findall(r"(?<![\w.+-])-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?!\w|\.\d)", source):
            number = float(token) if any(c in token for c in ".eE") else int(token)
            if number == value:
                return True
        return False
    return re.search(r"(?<!\w)" + _canonical(value) + r"(?!\w)", source) is not None


def _sources(tasks, objective):
    _require(isinstance(tasks, list) and 1 <= len(tasks) <= MAX_TASKS, "invalid_tasks")
    result, cursor = {}, 0
    for index, task in enumerate(tasks, 1):
        tid = f"task_{index}"
        _require(isinstance(task, dict) and set(task) == {"id", "status", "source"}
                 and task["id"] == tid and task["status"] == "planned", "invalid_task", task_id=tid)
        source = task["source"]
        _require(isinstance(source, str) and source.strip(), "invalid_source", task_id=tid)
        while cursor < len(objective) and objective[cursor].isspace() and not objective.startswith(source, cursor):
            cursor += 1
        _require(objective.startswith(source, cursor), "source_mismatch", task_id=tid)
        cursor += len(source)
        result[tid] = source
    _require(not objective[cursor:].strip(), "incomplete_objective")
    return result


def _arguments(step, contract, source):
    args = step["arguments"]
    schema = contract["input_schema"]
    props = schema["properties"]
    sid = step["id"]
    _require(isinstance(args, dict), "invalid_arguments", step_id=sid)
    _require(not args.keys() - props.keys(), "unknown_argument", step_id=sid)
    for key in schema["required"]:
        _require(key in args, "missing_argument", step_id=sid, argument=key)
    for key, value in args.items():
        try:
            # Reuse the planner's ranges and enums. A plan must already be typed.
            valid = _canonical(_typed(value, props[key])) == _canonical(value)
        except (ValueError, TypeError, OverflowError, RecursionError):
            valid = False
        _require(valid, "invalid_argument", step_id=sid, argument=key)
        _require(_grounded(value, source), "ungrounded_argument", step_id=sid, argument=key)
    for key, literal in explicit_arguments(source, props).items():
        _require(key in args and _canonical(_typed(literal, props[key])) == _canonical(args[key]),
                 "explicit_argument_mismatch", step_id=sid, argument=key)


def _graph(steps, tasks, catalog, roles, plan):
    parents = {s["id"]: s["depends_on"] for s in steps}
    for sid, deps in parents.items():
        _require(isinstance(deps, list) and all(isinstance(d, str) for d in deps)
                 and len(deps) == len(set(deps)), "invalid_dependencies", step_id=sid)
        _require(all(d in parents for d in deps), "unknown_dependency", step_id=sid)
        _require(sid not in deps, "self_dependency", step_id=sid)
    try:
        TopologicalSorter(parents).prepare()
    except CycleError:
        raise _Invalid("dependency_cycle") from None
    seen = set()
    for sid, deps in parents.items():
        _require(seen.issuperset(deps), "dependency_order", step_id=sid)
        seen.add(sid)

    # Never seed inference with claimed edges. Reconstruct in original task
    # order so an 'after' relation can legitimately reverse the step order.
    clean = [{**s, "depends_on": []} for task in tasks for s in steps if s["task_id"] == task["id"]]
    rebuilt = infer_dependencies({"status": "planned", "execution_authorized": False,
                                  "tasks": tasks, "steps": clean}, catalog=catalog, roles=roles)
    _require(rebuilt["status"] == "planned", "inconsistent_dependency_graph")
    for s in rebuilt["steps"]:
        _require(set(s["depends_on"]) == set(parents[s["id"]]), "dependency_mismatch", step_id=s["id"])
    for key in ("dependency_evidence", "unresolved_dependency_boundaries", "ambiguous_artifact_dependencies"):
        actual = plan.get(key, [])
        _require(isinstance(actual, list) and Counter(map(_canonical, actual)) ==
                 Counter(map(_canonical, rebuilt.get(key, []))), "evidence_mismatch", field=key)
    _require(not rebuilt.get("ambiguous_artifact_dependencies"), "ambiguous_artifact")
    outputs = set()
    for step in steps:
        inputs, produced = set(), set()
        for direction, key, namespace in roles.get(step["capability"], ()):
            value = step["arguments"].get(key)
            if value is None:
                continue
            resource = namespace, value
            if direction == "consume":
                inputs.add(resource)
            else:
                _require(resource not in outputs, "duplicate_output", step_id=step["id"])
                outputs.add(resource)
                produced.add(resource)
        _require(inputs.isdisjoint(produced), "input_output_collision", step_id=step["id"])


class PlanValidator:
    """Validate a dependency preview using trusted registry and adapter metadata."""

    def __init__(self, registry, *, roles=None, policies=None):
        self.registry = registry
        self.roles = roles or {}
        self.policies = policies or {}

    def validate(self, plan, *, objective, expected_sha256=None):
        """Return valid, review_required, or blocked. No result authorizes execution."""
        try:
            _require(type(objective) is str and objective.strip() and len(objective) <= 8000,
                     "invalid_objective")
            snapshot, digest = _snapshot(plan)
            _require(isinstance(snapshot, dict), "invalid_plan")
            _require(snapshot.get("execution_authorized") is False, "authorization_violation")
            if snapshot.get("status") == "blocked":
                return blocked("upstream_blocked", **_upstream_summary(snapshot, self.registry))
            _require(snapshot.get("status") == "planned", "invalid_status")
            _require(type(snapshot.get("schema_version")) is int and snapshot["schema_version"] == 1,
                     "invalid_schema_version")
            _require(snapshot.get("objective") == objective, "objective_mismatch")
            if expected_sha256 is not None:
                _require(expected_sha256 == digest, "plan_changed")
            reviews = self._check(snapshot)
            return {"schema_version": 1, "status": "review_required" if reviews else "valid",
                    "execution_authorized": False, "plan_sha256": digest, "reviews": reviews,
                    "plan": snapshot}
        except _Invalid as exc:
            return blocked(exc.code, **exc.detail)
        except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
            return blocked("invalid_plan")

    def _check(self, plan):
        allowed = _PLAN | {"ambiguous_artifact_dependencies", "clarification_evidence"}
        _require(_PLAN <= plan.keys() <= allowed, "invalid_plan_fields")
        _require(("ambiguous_artifact_dependencies" in plan) == bool(self.roles), "artifact_metadata_mismatch")
        tasks, steps = plan["tasks"], plan["steps"]
        sources = _sources(tasks, plan["objective"])
        _require(isinstance(steps, list) and 1 <= len(steps) <= len(tasks) * _MAX_PER_TASK,
                 "invalid_steps")
        constraints = plan["constraints"]
        _require(isinstance(constraints, list) and len(constraints) <= 12 * (1 + len(tasks))
                 and all(isinstance(c, str) and c.strip() and c in plan["objective"] for c in constraints),
                 "invalid_constraints")
        _require(plan["constraint_review_required"] is bool(constraints)
                 and plan["dependency_review_required"] is (len(steps) > 1), "invalid_review_flags")
        catalog = {c["name"]: c for c in self.registry.discover()}
        reviews, ids, counts = [], set(), Counter()
        for step in steps:
            _require(isinstance(step, dict) and step.keys() == _STEP, "invalid_step_fields")
            name, tid, sid = step["capability"], step["task_id"], step["id"]
            _require(isinstance(name, str) and name in catalog, "unknown_capability")
            _require(isinstance(tid, str) and tid in sources, "unknown_task")
            _require(sid == f"{tid}:{name}" and sid not in ids, "invalid_step_id")
            ids.add(sid)
            counts[tid] += 1
            review = self._step(step, catalog[name], sources[tid])
            if review:
                reviews.append(review)
        _require(all(1 <= counts[tid] <= _MAX_PER_TASK for tid in sources), "invalid_task_coverage")
        for tid, source in sources.items():
            selected = {s["capability"] for s in steps if s["task_id"] == tid}
            # Sharing a verb with a requested operation is insufficient.
            others = {name.split("_")[0] for name in catalog.keys() - selected
                      if explicit_operation(source, catalog[name])}
            if others:
                _require(others.isdisjoint(n.split("_")[0] for n in selected),
                         "action_mismatch", task_id=tid)
                reviews.append({"code": "possible_missing_action", "task_id": tid})
        _graph(steps, tasks, catalog, self.roles, plan)
        if "clarification_evidence" in plan:
            self._check_corrections(plan)
        if constraints or restriction_candidate(plan["objective"]):
            reviews.append({"code": "constraint_review"})
        if len(steps) > 1:
            reviews.append({"code": "dependency_review"})
        if plan["unresolved_dependency_boundaries"]:
            reviews.append({"code": "unresolved_order"})
        return reviews

    def _step(self, step, contract, source):
        name, sid = step["capability"], step["id"]
        _require(type(step["contract_version"]) is int and step["contract_version"] == contract["version"]
                 and step["contract_hash"] == _fingerprint(contract), "contract_changed", step_id=sid)
        _require(step["domain"] == contract["domain"] and step["permission"] == contract["permission"],
                 "metadata_mismatch", step_id=sid)
        approval = contract["permission"] != "read"
        _require(step["approval_required"] is approval, "approval_mismatch", step_id=sid)
        _require(action_support(source, contract), "unsupported_action", step_id=sid)
        verb = re.escape(name.split("_")[0])
        _require(not re.search(r"\b(?:never|do not|don['’]t)\s+" + verb + r"\b", source, re.I),
                 "negated_action", step_id=sid)
        _arguments(step, contract, source)
        selector = self.registry.optional_selector(name)
        if selector and selector[0] in step["arguments"]:
            _require(step["arguments"][selector[0]] in selector[1], "unsupported_option", step_id=sid)
        policy = self.policies.get(contract["domain"])
        if policy:
            # A pure adapter may reject a step but cannot edit the returned plan.
            try:
                error = policy(name, json.loads(_canonical(step["arguments"])), source)
            except Exception as exc:
                raise _Invalid("policy_error", step_id=sid) from exc
            if error is not None:
                _require(isinstance(error, str) and re.fullmatch("[a-z_]{1,80}", error),
                         "policy_error", step_id=sid)
                raise _Invalid(error, step_id=sid)
        if approval:
            return {"code": "approval_required", "step_id": sid,
                    "permission": contract["permission"]}
        return None

    def _check_corrections(self, plan):
        steps, tasks = plan["steps"], plan["tasks"]
        note = plan["clarification_evidence"]
        _require(isinstance(note, dict) and set(note) == {"kind", "corrected_fields"}
                 and note["kind"] in ("verified_artifact_roles", "unrequested_optional_selector")
                 and isinstance(note["corrected_fields"], dict)
                 and any(e.get("kind") == "artifact_identity" for e in plan["dependency_evidence"]),
                 "invalid_clarification_evidence")
        corrected = note["corrected_fields"]
        _require(len(steps) == 2 and len(tasks) == 2, "invalid_clarification_evidence")
        if note["kind"] == "unrequested_optional_selector":
            _require(len(corrected) == 1, "invalid_clarification_evidence")
        for name, fields in corrected.items():
            matches = [s for s in steps if s["capability"] == name]
            _require(len(matches) == 1 and isinstance(fields, list) and fields
                     and all(isinstance(f, str) for f in fields) and len(set(fields)) == len(fields),
                     "invalid_clarification_evidence")
            args = matches[0]["arguments"]
            if note["kind"] == "unrequested_optional_selector":
                selector = self.registry.optional_selector(name)
                _require(selector and fields == [selector[0]] and selector[0] not in args,
                         "invalid_clarification_evidence")
            else:
                keys = {field for _, field, _ in self.roles.get(name, ())}
                _require(set(fields) <= keys & args.keys(), "invalid_clarification_evidence")
