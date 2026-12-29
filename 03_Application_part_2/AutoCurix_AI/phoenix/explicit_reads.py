"""Recognize a complete, labelled read without asking a model to rewrite its span."""
import json
import re

from .llm import LLMError
from .staged_understanding import explicit_arguments, object_schema, restriction_candidate
from .understanding import reject_constant, strict_object


# Identifier arguments only. Prose, paths, quotes and punctuation inside values
# belong to the regular interpreter. An operation must consume the whole request.
_HEAD = re.compile(r"(?:please\s+)?([a-z]+)\s+(?:(?:the|a|an)\s+)?", re.I | re.ASCII)
_BINDING = re.compile(r"([a-z][a-z0-9_]*)\b(?:\s*[:=]\s*|\s+)([a-z0-9][a-z0-9_-]*)",
                      re.I | re.ASCII)
_JOIN = re.compile(r"(?:\s+(?:with|using|and)\s+|\s*,\s*)", re.I | re.ASCII)
_RESERVED = frozenset("and then if unless or except instead not nor with without never avoid "
                      "only otherwise until while using please do must before after".split())


def labelled_read(request, catalog):
    """Require a unique verb/subject, one label per field and no unconsumed text."""
    if (type(request) is not str or not 1 <= len(request) <= 1000
            or not request.isascii() or not request.isprintable() or restriction_candidate(request)):
        return None
    text = request.strip().removesuffix(".")
    head = _HEAD.match(text)
    if not head:
        return None
    cursor = head.end()
    args = {}
    while True:
        pair = _BINDING.match(text, cursor)
        if not pair:
            return None
        field, value = pair[1].lower(), pair[2]
        if field in args or field in _RESERVED or value.lower() in _RESERVED:
            return None
        args[field] = value
        if pair.end() == len(text):
            break
        join = _JOIN.match(text, pair.end())
        if not join:
            return None
        cursor = join.end()
    verb = head[1].lower()
    name = f"{verb}_{next(iter(args))}"
    matches = [entry for entry in catalog if entry["name"] == name]
    if len(matches) != 1 or matches[0]["permission"] != "read":
        return None
    contract = matches[0]
    schema = contract["input_schema"]
    props = schema["properties"]
    if (set(schema["required"]) != args.keys() or props.keys() != args.keys()
            or not all(p["type"] == "string" and p.get("x-explicit-label") is True
                       for p in props.values())
            or explicit_arguments(request, props) != args):
        return None
    return contract, args


def confirm_intent(model, request, contract):
    """A model rejection, transport failure or malformed reply cannot approve a match."""
    name = contract["name"]
    schema = object_schema({"names": {"type": "array", "maxItems": 1,
                            "items": {"type": "string", "enum": [name]}}})
    prompt = (
        "Is this operation explicitly requested? Return its name in the names array if yes. "
        "Return an empty array for a different, negated, conditional or additional action. "
        "Judge the requested action only. Argument validation is separate. Never execute.\n"
        "OPERATION JSON:\n" + json.dumps({"name": name, "description": contract["description"]})
        + "\nREQUEST JSON:\n" + json.dumps(request))
    try:
        raw = model.generate(prompt, schema)
        if type(raw) is not str or len(raw) > 4096:
            return "invalid_llm_response"
        reply = json.loads(raw, object_pairs_hook=strict_object, parse_constant=reject_constant)
    except LLMError:
        return "llm_unavailable"
    except (ValueError, TypeError, RecursionError):
        return "invalid_llm_response"
    if reply == {"names": []}:
        return "unsupported"
    if reply != {"names": [name]}:
        return "invalid_llm_response"
    return "confirmed"
