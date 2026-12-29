"""Conservative, domain-independent dependency inference for non-executing previews."""
import copy
import re

def infer_dependencies(plan, *, catalog=None, roles=None):
    """Preserve existing edges; infer only explicit task-boundary ordering.
    Unresolved semantic/data dependencies remain flagged for review.
    """
    result = copy.deepcopy(plan)
    if result.get("status") != "planned":
        return result
    try:
        steps = result["steps"]
        tasks = result["tasks"]
        if result.get("execution_authorized") is not False:
            raise ValueError("Expected non-executing preview")
        ids = [s["id"] for s in steps]
        tids = [t["id"] for t in tasks]
        if not ids or len(set(ids)) != len(ids) or not tids or len(set(tids)) != len(tids):
            raise ValueError("Invalid step or task IDs")
        groups = {t: [] for t in tids}
        edges = {}
        for s in steps:
            groups[s["task_id"]].append(s["id"])
            parents = s["depends_on"]
            if not isinstance(parents, list) or len(set(parents)) != len(parents) or any(x not in ids or x == s["id"] for x in parents):
                raise ValueError("Invalid existing dependency")
            edges[s["id"]] = list(parents)
        if any(not g for g in groups.values()):
            raise ValueError("Empty task")
        evidence = []
        unresolved = []
        for i in range(1, len(tasks)):
            left, right = tasks[i-1], tasks[i]
            # Only boundary markers, never words inside arguments or code.
            match = re.match(r"^\s*(?:,\s*)?(?:and\s+)?(then|before|after)\s+", right["source"], re.I)
            if not match:
                unresolved.append([left["id"], right["id"]])
                continue
            marker = match[1].lower()
            # "A before B" and "A then B": A precedes B.
            # "A after B": B precedes A.
            first, second = (right,left) if marker == "after" else (left,right)
            for child in groups[second["id"]]:
                for parent in groups[first["id"]]:
                    if parent not in edges[child]:
                        edges[child].append(parent)
                    evidence.append({"parent":parent,"child":child,"marker":match[0],"source_task":right["id"]})
        if roles:
            from .artifact_dependencies import artifact_edges
            semantic, ambiguous = artifact_edges(steps, catalog or {}, roles)
            for item in semantic:
                if item["parent"] not in edges[item["child"]]:
                    edges[item["child"]].append(item["parent"])
            evidence.extend(semantic)
            result["ambiguous_artifact_dependencies"] = ambiguous
            task_by_step = {s["id"]: s["task_id"] for s in steps}
            resolved = {frozenset((task_by_step[e["parent"]], task_by_step[e["child"]])) for e in semantic}
            unresolved = [pair for pair in unresolved if frozenset(pair) not in resolved]
        ordered = []
        remaining = list(ids)
        while remaining:
            ready = next((x for x in remaining if set(edges[x]) <= set(ordered)), None)
            if ready is None:
                raise ValueError("Dependency cycle")
            ordered.append(ready)
            remaining.remove(ready)
        by_id = {s["id"]:s for s in steps}
        for sid in ids:
            by_id[sid]["depends_on"] = edges[sid]
        result["steps"] = [by_id[sid] for sid in ordered]
        result["dependency_evidence"] = evidence
        result["unresolved_dependency_boundaries"] = unresolved
        # Even explicit order does not establish all semantic/data dependencies.
        result["dependency_review_required"] = len(steps)>1
        return result
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        return {"schema_version":1,"status":"blocked","reason":"invalid_dependency_graph",
                "detail":str(exc),"execution_authorized":False,"tasks":[],"steps":[]}

class DependencyEngine:
    def __init__(self, decomposition, *, registry=None, roles=None):
        self.decomposition = decomposition
        self.registry = registry
        self.roles = roles

    def preview(self, objective):
        preview = getattr(self.decomposition, "preview_with_artifacts", None)
        plan = (preview(objective, self.roles) if self.roles and self.registry and callable(preview)
                else self.decomposition.preview(objective))
        return infer_dependencies(plan, catalog={c["name"]:c for c in self.registry.discover()} if self.registry else None, roles=self.roles)
