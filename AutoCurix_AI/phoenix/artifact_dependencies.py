"""Contract-grounded artifact dependency inference; no execution or binding."""
from .planning import _fingerprint

def artifact_edges(steps, catalog, roles):
    """Match exact, explicitly supplied resource identifiers in a trusted namespace.
    Multiple producers are ambiguous, never selected by position.
    """
    producers = {}
    consumers = []
    for step in steps:
        name = step.get("capability")
        if name not in roles:
            continue
        contract = catalog.get(name)
        if not contract or step.get("contract_hash") != _fingerprint(contract) or step.get("domain") != contract["domain"] or step.get("contract_version") != contract["version"]:
            raise ValueError("Artifact contract mismatch")
        for direction, field, namespace in roles[name]:
            if direction not in ("produce", "consume") or field not in contract["input_schema"]["properties"]:
                raise ValueError("Invalid artifact role")
            value = step["arguments"].get(field)
            if value is None:
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Invalid artifact identifier")
            key = (namespace, value)
            if direction == "produce":
                producers.setdefault(key, []).append((step, field))
            else:
                consumers.append((key, step, field))
    evidence, ambiguous = [], []
    for key, child, field in consumers:
        candidates = [(p,f) for p,f in producers.get(key, []) if p["id"] != child["id"]]
        if len(candidates) > 1:
            ambiguous.append({"child":child["id"],"argument":field,"candidates":[p["id"] for p,f in candidates]})
        elif candidates:
            parent, output = candidates[0]
            evidence.append({"parent":parent["id"],"child":child["id"],"kind":"artifact_identity",
                             "namespace":key[0],"producer_argument":output,"consumer_argument":field,
                             "identifier":key[1]})
    return evidence, ambiguous
