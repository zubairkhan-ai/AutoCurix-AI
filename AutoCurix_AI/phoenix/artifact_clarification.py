"""Conservative evidence for one-hop file transfers and optional choices."""
import re

from .artifact_dependencies import artifact_edges

# Simple literal filenames only. Paths, quotes and alternatives require review.
_FILE = r"[\w-]+(?:\.[\w-]+)+"
_QUESTION = re.compile(
    r"(?:what is the name of (?:the )?|which |what )(?:input )?file "
    r"(?:to be |should be |is to be )([a-z]+)\?", re.I)
_OUTPUT = re.compile(r"(?:and\s+)?(?:save|store|write|export)\s+(?:it\s+)?(?:as|to)", re.I)


def reconcile_files(tasks, steps, items, questions, catalog, roles):
    """Return corrected entities only for a fully evidenced one-hop handoff.

    Require independent split plans, adapter roles and verbatim task tokens
    to agree. No inferred identifiers, new steps or non-resource edits.
    """
    if not roles or len(tasks) != 2 or len(steps) != 2 or len(items) != 2:
        return None
    writer, reader = steps
    names = [s["capability"] for s in steps]
    if (len(set(names)) != 2 or {c["name"] for c in items} != set(names)
            or [s["task_id"] for s in steps] != [t["id"] for t in tasks]
            or writer["permission"] != "write" or reader["permission"] != "read"):
        return None
    verb = names[0].split("_")[0].lower()
    for question in questions:
        match = _QUESTION.fullmatch(question.strip())
        if not match or match[1].lower() != verb.removesuffix("e") + "ed":
            return None
    try:
        edges, ambiguous = artifact_edges(steps, catalog, roles)
    except (TypeError, KeyError, ValueError):
        return None
    if ambiguous or len(edges) != 1 or edges[0]["parent"] != writer["id"]:
        return None
    edge = edges[0]
    inputs = [field for direction, field, ns in roles[names[0]]
              if direction == "consume" and ns == edge["namespace"]]
    if len(inputs) != 1:
        return None
    source_key, output_key = inputs[0], edge["producer_argument"]
    source = writer["arguments"].get(source_key)
    output = edge["identifier"]
    if (not isinstance(source, str) or source.casefold() == output.casefold()
            or not all(re.fullmatch(_FILE, v) for v in (source, output))):
        return None

    # Require a single input followed by an explicit output declaration.
    # Only words from the producing capability and neutral articles may
    # precede the source. A substring inside another identifier never counts.
    left = tasks[0]["source"].strip()
    parts = re.split(r"(?<!\S)" + re.escape(source) + r"(?=\s)", left)
    if len(parts) != 2:
        return None
    prefix = parts[0].lower().split()
    if not prefix or prefix[0] != verb or not set(prefix) <= set(names[0].split("_")) | {
            "a", "the", "file", "input", "from"}:
        return None
    marker, sep, literal = parts[1].strip().rpartition(" ")
    if not sep or literal != output or not _OUTPUT.fullmatch(marker):
        return None
    right = tasks[1]["source"].strip().removesuffix(".")
    # Reject alternatives, multiple references and path-like tokens even
    # when a model selects the one shared name from the candidate inputs.
    if any("." in token and token != output for token in right.split()):
        return None
    if (re.findall(r"(?<!\S)" + _FILE + r"(?!\S)", right) != [output]
            or not re.search(r"(?i:\b(?:on|from|using|with))\s+" + re.escape(output) + r"(?!\S)", right)
            or re.search(r"\b(?:or|not|never|except|instead|unless|without)\b", right, re.I)):
        return None

    fields = {names[0]: (source_key, output_key), names[1]: (edge["consumer_argument"],)}
    corrected = []
    for item in items:
        name = item["name"]
        args = dict(item["entities"])
        for key in fields[name]:
            if key not in args and key in item["missing_arguments"]:
                # A missing resource must be a declared required input and
                # independently proven by the two task spans above.
                if key not in catalog[name]["input_schema"]["required"]:
                    return None
            elif args.get(key) not in (source, output):
                return None
            args[key] = source if name == names[0] and key == source_key else output
        missing = [k for k in item["missing_arguments"] if k not in fields[name]]
        corrected.append({**item, "entities": args, "missing_arguments": missing})
    return corrected


def unrequested_selector(task, reader, baseline_args, contract, selector):
    """Prove omission by accounting for every word in the consumer clause.

    Call only after verifying the artifact roles and unchanged file bindings.
    An unknown value alone is never evidence of omission. Any unexplained
    text, including an unfamiliar user option, keeps the original comparison.
    """
    field, choices = selector
    schema = contract["input_schema"]
    props = schema["properties"]
    if (reader["permission"] != "read" or field in schema["required"]
            or props.get(field, {}).get("type") != "string"):
        return False
    proposed = [args[field] for args in (baseline_args, reader["arguments"]) if field in args]
    known = {v.casefold() for v in choices}
    if not proposed or any(not isinstance(v, str) or v.casefold() in known for v in proposed):
        return False

    # Consume complete tokens only. Filenames, labeled values and operation
    # names already have a role and cannot double as an implicit selection.
    words = task["source"].strip().removesuffix(".").split()
    for key, value in reader["arguments"].items():
        if key == field:
            continue
        if props[key].get("x-explicit-label"):
            labels = key.split("_")
        elif key in schema["required"]:
            labels = []
        else:
            return False
        positions = [i for i, token in enumerate(words) if token == str(value)]
        if len(positions) != 1:
            return False
        end = positions[0]
        start = end - len(labels)
        if start < 0 or [w.lower() for w in words[start:end]] != labels:
            return False
        del words[start:end + 1]
    neutral = {"a", "an", "the", "and", "then", "on", "from", "with"}
    action = reader["capability"].split("_")
    rest = [w.casefold() for w in words if w.casefold() not in neutral]
    return rest == action and not known.intersection(rest)
