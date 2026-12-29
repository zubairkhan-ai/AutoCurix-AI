"""Opt-in task decomposition. All previews are non-executing."""
import json
import re
from .llm import LLMError
from .ordered_reads import ordered_reads
from .planning import PlanningEngine
from .staged_understanding import schema_meta_question
from .understanding import strict_object, reject_constant

MAX_TASKS = 4
SCHEMA = {"type":"object","additionalProperties":False,"required":["tasks"],
          "properties":{"tasks":{"type":"array","minItems":1,"maxItems":MAX_TASKS,
          "items":{"type":"string"}}}}

def _signature(step):
    return step["capability"], json.dumps(step["arguments"], sort_keys=True)


def _differences(items, steps):
    """Expose field names, never raw source, arguments or filenames."""
    result = {}
    for item in items:
        name = item["name"]
        matches = [s["arguments"] for s in steps if s["capability"] == name]
        before = item["entities"]
        if len(matches) != 1:
            result[name] = sorted(before)
            continue
        after = matches[0]
        changed = sorted(k for k in before.keys() | after.keys()
                         if k not in before or k not in after or
                         json.dumps(before[k], sort_keys=True) != json.dumps(after[k], sort_keys=True))
        if changed:
            result[name] = changed
    return result


def _as_items(plan):
    return [{"name": s["capability"], "entities": s["arguments"]} for s in plan["steps"]]


def _preserved(item, steps):
    return any(s["capability"] == item["name"]
               and all(k in s["arguments"] and str(s["arguments"][k]) == v
                       for k, v in item["entities"].items())
               and all(k in s["arguments"] for k in item["missing_arguments"])
               for s in steps)


class DecompositionEngine:
    def __init__(self, registry, interpreter, model):
        self.planner = PlanningEngine(registry)
        self.interpreter = interpreter
        self.model = model

    def _interpret(self, text, *, retry_unsupported=False):
        """One bounded retry for transient model/validation failures only."""
        result = self.interpreter.understand(text)
        if (result.get("status") in {"invalid_llm_response", "llm_unavailable"}
                or (retry_unsupported and result.get("status")=="unsupported")):
            recovery = getattr(self.interpreter, "recover", None)
            result = recovery(text) if callable(recovery) else self.interpreter.understand(text)
        return result

    def _artifact_proof(self, baseline, tasks, steps, pending, roles, selector):
        """Replan against independently verified, verbatim artifact bindings."""
        if not roles:
            return None
        from .artifact_clarification import reconcile_files, unrequested_selector
        items = baseline["capabilities"]
        catalog = {c["name"]: c for c in self.planner.registry.discover()}
        corrected = reconcile_files(tasks, steps, items, pending, catalog, roles)
        if not corrected:
            return None
        changes = {
            old["name"]: sorted(k for k, v in new["entities"].items()
                                if old["entities"].get(k) != v)
            for old, new in zip(items, corrected) if old["entities"] != new["entities"]
        }
        kind = "verified_artifact_roles"
        # Never combine a resource repair with a selector repair. Work on
        # copies and commit only if all remaining typed arguments agree.
        if selector and not changes and not any(c["missing_arguments"] for c in items):
            reader = steps[1]
            name = reader["capability"]
            consumer = next(c for c in corrected if c["name"] == name)
            if unrequested_selector(tasks[1], reader, consumer["entities"], catalog[name], selector):
                field, _ = selector
                consumer["entities"].pop(field, None)
                args = dict(reader["arguments"])
                args.pop(field, None)
                steps = [steps[0], {**reader, "arguments": args}]
                changes[name] = [field]
                kind = "unrequested_optional_selector"
        checked = self.planner.plan({
            **baseline, "capabilities": corrected, "status": "understood", "questions": []
        })
        if (checked["status"] != "planned" or
                sorted(map(_signature, checked["steps"])) != sorted(map(_signature, steps))):
            return None
        return {"kind": kind, "corrected_fields": changes}, steps

    def preview(self, objective):
        return self.preview_with_artifacts(objective, None)

    def preview_with_artifacts(self, objective, roles):
        def blocked(reason, tasks=None, detail=None):
            return {"schema_version":1,"status":"blocked","reason":reason,
                    "execution_authorized":False,"tasks":tasks or [],"steps":[],
                    **({"detail":detail} if detail else {})}
        if not isinstance(objective,str) or not objective.strip() or len(objective)>8000:
            return blocked("invalid_objective")
        clarification_evidence = {}
        baseline = self._interpret(objective)
        original = self.planner.plan(baseline)
        recovering = original["status"] != "planned"
        if recovering and baseline.get("status") != "clarification_required":
            return blocked("baseline_"+original["status"], detail=({"status":baseline.get("status"), "stage":baseline.get("stage"),
                "validation_reason":baseline.get("validation_reason")} if baseline.get("stage") else baseline.get("status")))
        if recovering and (not baseline.get("capabilities") or not baseline.get("questions")):
            return blocked("baseline_blocked")
        try:
            clauses = ordered_reads(objective, self.planner.registry.discover(),
                                    [item["name"] for item in baseline.get("capabilities", [])])
            if clauses:
                # Exact source spans still go through the normal coverage,
                # local planning and whole-plan comparison below.
                data = {"tasks": [clause.source for clause in clauses]}
            else:
                raw = self.model.generate(
                    "Split the user objective into contiguous verbatim task spans in original order. "
                    "Keep every character except whitespace between spans. Include conjunctions and punctuation "
                    "in a neighboring span. Never split code, quoted text, arguments or restrictions from their task. "
                    "Do not invent tasks, dependencies or arguments. If unsure, return the entire objective as one span. "
                    "Return JSON tasks only. USER OBJECTIVE (JSON string): "+json.dumps(objective), SCHEMA)
                data = json.loads(raw, object_pairs_hook=strict_object, parse_constant=reject_constant)
            if not isinstance(data,dict) or set(data)!={"tasks"}:
                raise ValueError("invalid shape")
            spans = data["tasks"]
            if not isinstance(spans,list) or not 1<=len(spans)<=MAX_TASKS:
                raise ValueError("invalid task count")
            cursor=0
            repaired=[]
            for span in spans:
                if not isinstance(span,str) or not span.strip():
                    raise ValueError("invalid span")
                while cursor<len(objective) and objective[cursor].isspace() and not objective.startswith(span,cursor):
                    cursor+=1
                start=cursor
                def matches_at(pos):
                    actual=objective[pos:pos+len(span)]
                    if actual==span:
                        return True
                    # Sentence-initial capitalization only, for a subsequent
                    # task with an ordinary word (not a filename or code token).
                    return (bool(repaired) and len(actual)==len(span)
                            and re.match(r"[a-z]{2,}\s", actual)
                            and span[0]==actual[0].upper()
                            and span[1:]==actual[1:])
                if not matches_at(cursor):
                    matches = [m for pattern in (r"(?:,\s*)?and\s+then\s+", r"(?:,\s*)?(?:and|then|before|after)\s+")
                               if (m := re.match(pattern, objective[cursor:], re.I)) and matches_at(cursor+m.end())]
                    match = matches[0] if matches else None
                    if not repaired or not match:
                        raise ValueError("non-verbatim or reordered span")
                    cursor+=match.end()
                cursor+=len(span)
                repaired.append(objective[start:cursor])
            tail=objective[cursor:]
            if tail.strip():
                # Restore only a single omitted terminal sentence period.
                if tail.rstrip()==".":
                    repaired[-1]+="."
                else:
                    raise ValueError("omitted text")
            spans=repaired
        except (LLMError,ValueError,TypeError,RecursionError) as exc:
            return blocked("invalid_decomposition", detail=str(exc))
        if recovering and len(spans)<2:
            return blocked("baseline_blocked")
        reference = original
        if (clauses and recovering and all(schema_meta_question(q) for q in baseline["questions"])):
            # Two passes can repeat a question about the extraction schema.
            # Demand complete, independently typed arguments in both passes.
            reference = self.planner.plan({**baseline, "status": "understood", "questions": []})
        tasks=[]; steps=[]; constraints=list(baseline.get("constraints",[]))
        for i,span in enumerate(spans,1):
            interpretation = (baseline if len(spans)==1 else self._interpret(
                clauses[i - 1].command if clauses else span, retry_unsupported=reference["status"]=="planned"))
            plan = original if len(spans)==1 else self.planner.plan(interpretation)
            # Reinterpret only canonical missing-input clarification, using
            # the same verbatim task without its structural leading connector.
            # Never discard free-text ambiguity or weaken baseline evidence.
            if ((i > 1 or clauses) and reference["status"] == "planned"
                    and interpretation.get("status") == "clarification_required"):
                items = interpretation.get("capabilities", [])
                canonical = {f"Provide {a} for {c['name']}." for c in items
                             for a in c["missing_arguments"]}
                questions = interpretation.get("questions", [])
                normalized = re.sub(r"^(?:,\s*)?(?:and\s+then|and|then)\s+", "", span, count=1, flags=re.I)
                recovery = getattr(self.interpreter, "recover", None)
                # A schema-only question is not a user ambiguity. Reuse the
                # already grounded interpretation only if the independent
                # baseline plan agrees exactly and the planner validates it.
                if (questions and not canonical and items
                        and all(schema_meta_question(q) for q in questions)):
                    candidate = {**interpretation, "status": "understood", "questions": []}
                    candidate_plan = self.planner.plan(candidate)
                    if (candidate_plan["status"] == "planned"
                            and all(any(s["capability"] == b["capability"]
                                        and s["arguments"] == b["arguments"]
                                    for b in reference["steps"])
                                    for s in candidate_plan["steps"])):
                        interpretation, plan = candidate, candidate_plan
                if (plan["status"] != "planned" and questions and (set(questions) <= canonical or (not canonical and all(schema_meta_question(q) for q in questions)))
                        and normalized != span and callable(recovery)):
                    candidate = recovery(normalized)
                    candidate_plan = self.planner.plan(candidate)
                    if candidate_plan["status"] == "planned":
                        old_names = {c["name"] for c in items}
                        new_steps = candidate_plan["steps"]
                        baseline_steps = reference["steps"]
                        if ({s["capability"] for s in new_steps} == old_names
                                and all(any(s["capability"] == b["capability"]
                                            and s["arguments"] == b["arguments"]
                                            for b in baseline_steps) for s in new_steps)
                                and all(any(s["capability"] == c["name"]
                                            and all(str(s["arguments"].get(k)) == v
                                                    for k,v in c["entities"].items())
                                            for s in new_steps) for c in items)
                                and set(interpretation.get("constraints", [])) <= set(candidate_plan["constraints"])):
                            interpretation, plan = candidate, candidate_plan
            task={"id":f"task_{i}","source":span,"status":plan["status"]}
            tasks.append(task)
            if plan["status"]!="planned":
                return blocked("unresolved_task",tasks, detail={
                    "task_id":task["id"], "interpretation_status":interpretation.get("status"),
                    "stage":interpretation.get("stage"),
                    "validation_reason":interpretation.get("validation_reason"),
                    "plan_status":plan["status"], "questions":interpretation.get("questions", []),
                    "missing_arguments":[{"capability":c["name"],"arguments":c["missing_arguments"]}
                                         for c in interpretation.get("capabilities", [])]})
            if clauses and [s["capability"] for s in plan["steps"]] != [clauses[i-1].capability]:
                return blocked("capability_coverage_changed", tasks)
            for constraint in plan["constraints"]:
                if constraint not in constraints: constraints.append(constraint)
            for step in plan["steps"]:
                steps.append({**step,"id":f"task_{i}:{step['id']}","task_id":task["id"]})
        # Preserve all baseline capability/argument evidence. No new capability
        # may appear solely because the objective was split.
        pending = []
        conflict = None
        if recovering:
            # Resolve missing inputs from splits, preserving the original evidence.
            items=baseline["capabilities"]
            canonical={f"Provide {a} for {c['name']}." for c in items for a in c["missing_arguments"]}
            # A question that merely restates a fully specified, argument-free
            # read-only listing task is an output request, not missing input.
            catalog = {c["name"]: c for c in self.planner.registry.discover()}
            def output_question(question):
                q = re.fullmatch(r"what (.+) (?:are|is) available\?", question.strip(), re.I)
                if not q:
                    return False
                for task in tasks:
                    match = re.fullmatch(r"(?:and\s+|then\s+)?list available (.+?)[.]?",
                                         task["source"].strip(), re.I)
                    if not match or match[1].casefold() != q[1].casefold():
                        continue
                    related = [s for s in steps if s["task_id"] == task["id"]]
                    if len(related) == 1:
                        step = related[0]
                        contract = catalog[step["capability"]]
                        if (step["permission"] == "read" and not step["arguments"]
                                and not contract["input_schema"]["properties"]):
                            return True
                return False
            pending = [q for q in baseline["questions"]
                       if q not in canonical and not output_question(q)]
            if pending:
                candidate = self.planner.plan({
                    **baseline, "status": "understood", "questions": []
                })
                agrees = (not canonical and candidate["status"] == "planned"
                          and sorted(map(_signature, candidate["steps"])) ==
                              sorted(map(_signature, steps)))
                if not (agrees and all(schema_meta_question(q) for q in pending)):
                    conflict = "baseline_ambiguity"
                    detail = {
                        "questions": pending,
                        "missing_arguments": [
                            {"capability": c["name"], "arguments": c["missing_arguments"]}
                            for c in items if c["missing_arguments"]
                        ],
                        "typed_steps_agree": agrees,
                        "argument_differences": _differences(
                            _as_items(candidate) if candidate["status"] == "planned" else items, steps),
                        "baseline_plan_status": candidate["status"],
                    }
            if {s["capability"] for s in steps} != {c["name"] for c in items}:
                return blocked("capability_coverage_changed", tasks)
            if not conflict and not all(_preserved(item, steps) for item in items):
                conflict = "baseline_evidence_changed"
        elif not set(map(_signature, original["steps"])) <= set(map(_signature, steps)):
            conflict = "baseline_evidence_changed"

        lookup = getattr(self.planner.registry, "optional_selector", None)
        selector = lookup(steps[1]["capability"]) if roles and len(steps) == 2 and callable(lookup) else None
        # Both passes can copy the same extraneous text into an option.
        check_agreement = (selector and not recovering and selector[0] in steps[1]["arguments"])
        if conflict or check_agreement:
            proof = self._artifact_proof(baseline, tasks, steps, pending, roles, selector)
            if proof and (conflict or proof[0]["corrected_fields"]):
                evidence, steps = proof
                clarification_evidence = {"clarification_evidence": evidence}
            elif conflict:
                if conflict == "baseline_evidence_changed":
                    detail = {
                        "comparison": "partial" if recovering else "typed",
                        "argument_differences": _differences(
                            baseline["capabilities"] if recovering else _as_items(original), steps),
                        "missing_arguments": {c["name"]: c["missing_arguments"]
                                              for c in baseline["capabilities"] if c["missing_arguments"]},
                        "baseline_plan_status": original["status"],
                    }
                return blocked(conflict, tasks, detail=detail)
        if not recovering and {s["capability"] for s in steps}!={s["capability"] for s in original["steps"]}:
            return blocked("capability_coverage_changed",tasks)
        return {"schema_version":1,"status":"planned","objective":objective,
                "execution_authorized":False,"constraints":constraints,
                "constraint_review_required":bool(constraints),
                "dependency_review_required":len(steps)>1,
                "tasks":tasks,"steps":steps, **clarification_evidence}
