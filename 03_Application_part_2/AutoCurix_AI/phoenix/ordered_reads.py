"""Locate explicit read-only task boundaries without inferring any argument."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Clause:
    capability: str
    source: str     # exact task span, including any ordering connector
    command: str    # independent input for the task-local interpreter


_ORDER = re.compile(r"(?:,\s*|\s+)(?:and\s+)?then\s+", re.I)
_UNSAFE = re.compile(
    r"""['"`“”‘’\[\]{}()#;|\\\r\n]|\b(?:if|unless|or|except|instead|not|nor|before|after|"""
    r"""without|never|must|avoid|only|exclude|otherwise|until|while)\b""", re.I)


def _leading_operation(command, catalog):
    matches = []
    for contract in catalog:
        parts = contract["name"].split("_")
        if len(parts) < 2:
            continue
        phrase = r"\s+(?:(?:a|an|the)\s+)?".join(map(re.escape, parts))
        if re.match(r"^\s*(?:please\s+)?" + phrase + r"(?=\s|[.]?$)", command, re.I):
            matches.append(contract)
    if len(matches) == 1 and matches[0]["permission"] == "read":
        return matches[0]
    return None


def _single_command(text, contract):
    # A trailing conjunction may attach an explicitly labeled scalar.
    # Unknown or additional actions belong to the general decomposer.
    parts = re.split(r"\band\b", text, flags=re.I)
    if len(parts) == 1:
        return True
    labels = [re.escape(k).replace("_", "[ _]") for k, prop in
              contract["input_schema"]["properties"].items() if prop.get("x-explicit-label")]
    return bool(labels) and all(
        re.fullmatch(r"\s+(?:" + "|".join(labels) + r")\s+[\w.-]+\s*", tail, re.I)
        for tail in parts[1:])


def ordered_reads(request, catalog, selected):
    """Scope two already selected commands only when both boundaries are explicit.

    No inferred operations, fuzzy names, quoted text, conditionals or repeated
    capabilities. All other inputs continue through the general decomposer.
    """
    if len(selected) != 2 or len(request) > 1000 or _UNSAFE.search(request):
        return ()
    markers = list(_ORDER.finditer(request))
    if len(markers) != 1:
        return ()
    marker = markers[0]
    left = request[:marker.start()].rstrip()
    right = request[marker.end():]
    if not left or not right.strip() or "=" in left or re.search(r"\bthen\b", left + " " + right, re.I):
        return ()
    a = _leading_operation(left, catalog)
    b = _leading_operation(right, catalog)
    if (not a or not b or a["name"] == b["name"] or {a["name"], b["name"]} != set(selected)
            or not _single_command(left, a) or not _single_command(right, b)):
        return ()
    return Clause(a["name"], left, left), Clause(b["name"], request[marker.start():].lstrip(), right)
