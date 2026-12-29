"""Registry-grounded, non-executing planning. No domain-specific rules."""
import json
import re
import hashlib
from .capabilities import Argument

class PlanningError(ValueError):
    pass

def _typed(value, spec):
    kind = spec["type"]
    nullable = isinstance(kind, list) and "null" in kind
    kind = next(k for k in kind if k != "null") if isinstance(kind, list) else kind
    if isinstance(value, str) and kind != "string":
        if kind == "integer" and re.fullmatch(r"-?[0-9]+", value):
            value = int(value)
        elif kind in ("number", "boolean", "array", "object"):
            value = json.loads(value)
    Argument(kind, nullable=nullable, choices=tuple(spec.get("enum", ())),
             minimum=spec.get("minimum"), maximum=spec.get("maximum")).validate(value)
    json.dumps(value, allow_nan=False)
    return value

def _fingerprint(contract):
    return hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

class PlanningEngine:
    """Compile understood capabilities into a conservative ordered plan.
    Dependencies are explicit trusted caller inputs, never inferred from text.
    No handlers are called and no approval is granted by planning.
    """
    def __init__(self, registry):
        self.registry = registry

    def plan(self, interpretation, *, dependencies=None):
        try:
            return self._plan(interpretation, dependencies)
        except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as exc:
            return {"schema_version": 1, "status": "invalid_plan",
                    "steps": [], "error": str(exc)[:300]}

    def _plan(self, data, dependencies):
        if not isinstance(data, dict):
            raise PlanningError("Invalid interpretation")
        status = data.get("status")
        if status != "understood":
            return {"schema_version": 1, "status": "blocked", "steps": [],
                    "reason": status if isinstance(status, str) else "invalid_interpretation"}
        objective = data["objective"]
        if not isinstance(objective, str) or not objective.strip() or len(objective)>8000:
            raise PlanningError("Invalid objective")
        if data.get("questions") != []:
            raise PlanningError("Unresolved questions")
        constraints = data["constraints"]
        if not isinstance(constraints, list) or len(constraints)>12 or any(
                not isinstance(c, str) or not c or c not in objective for c in constraints):
            raise PlanningError("Invalid constraints")
        catalog = {c["name"]: c for c in self.registry.discover()}
        items = data["capabilities"]
        if not isinstance(items, list) or not 1 <= len(items) <= 12:
            raise PlanningError("Invalid capability count")
        steps = {}
        for item in items:
            name = item["name"]
            if name in steps or name not in catalog:
                raise PlanningError("Unknown or duplicate capability")
            contract = catalog[name]
            if item["domain"] != contract["domain"] or item["permission"] != contract["permission"]:
                raise PlanningError("Capability metadata mismatch")
            if item["missing_arguments"] != []:
                raise PlanningError("Missing arguments")
            schema = contract["input_schema"]
            entities = item["entities"]
            if not isinstance(entities, dict) or set(entities)-set(schema["properties"]) or set(schema["required"])-set(entities):
                raise PlanningError("Argument contract mismatch")
            if any(not isinstance(v, str) or not v or v not in objective for v in entities.values()):
                raise PlanningError("Ungrounded argument")
            args = {k: _typed(v, schema["properties"][k]) for k,v in entities.items()}
            steps[name] = {"id": name, "capability": name, "domain": contract["domain"],
                           "arguments": args, "permission": contract["permission"],
                           "approval_required": contract["permission"] != "read",
                           "contract_version": contract["version"], "contract_hash": _fingerprint(contract),
                           "depends_on": []}
        if data.get("domains") != sorted({s["domain"] for s in steps.values()}):
            raise PlanningError("Domain metadata mismatch")
        if dependencies is None:
            dependencies = {}
        if not isinstance(dependencies, dict) or set(dependencies)-set(steps):
            raise PlanningError("Invalid dependency mapping")
        for name, parents in dependencies.items():
            if not isinstance(parents, list) or any(not isinstance(x,str) or x not in steps or x == name for x in parents) or len(set(parents)) != len(parents):
                raise PlanningError("Invalid dependency")
            steps[name]["depends_on"] = list(parents)
        ordered = []
        remaining = list(steps)
        while remaining:
            ready = next((n for n in remaining if set(steps[n]["depends_on"]) <= set(ordered)), None)
            if ready is None:
                raise PlanningError("Dependency cycle")
            ordered.append(ready)
            remaining.remove(ready)
        # Constraints are retained, not claimed to be semantically enforced.
        # Execution is deliberately out of scope.
        return {"schema_version": 1, "status": "planned", "objective": objective,
                "constraints": list(constraints), "constraint_review_required": bool(constraints),
                "execution_authorized": False, "steps": [steps[n] for n in ordered]}
