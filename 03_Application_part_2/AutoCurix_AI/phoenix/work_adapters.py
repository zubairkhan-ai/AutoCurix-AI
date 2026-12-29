"""Three supervised local operations. Each contract has an explicit evidence check."""
import ast
from dataclasses import dataclass
import json
import re
from typing import Callable

from .capabilities import Argument, Capability
from .diagnosis import Finding
from .failures import FailureSignal, describe_failure
from .local_inputs import LocalSource, safe_name
from .reviewed_repair import CorrectionRule
from .understanding import reject_constant, strict_object
from .validation_adapters import _filename
from .verification import Verified, require


def _arg(description, label=True):
    return Argument("string", required=True, description=description, explicit_label=label)


def _invalid(message, code, **evidence):
    raise FailureSignal(message, code, "INPUT", "analysis", evidence)


def _search_policy(args):
    term = args["query"]
    if len(term) > 160 or term != term.strip() or not term.isprintable():
        return "invalid_search_phrase"


def _outline(text, args):
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        _invalid("Cannot inspect malformed source", "MODULE_SYNTAX_ERROR", line=exc.lineno)
    except (RecursionError, ValueError):
        _invalid("Source exceeds parser limits", "MODULE_PARSE_LIMIT")
    kinds = {ast.FunctionDef: "function", ast.AsyncFunctionDef: "async_function", ast.ClassDef: "class"}
    symbols = [{"name": node.name, "kind": kinds[type(node)], "line": node.lineno}
               for node in tree.body if type(node) in kinds]
    if len(symbols) > 256 or any(len(x["name"]) > 128 for x in symbols):
        _invalid("Module outline exceeds supported size", "MODULE_OUTLINE_LIMIT")
    return {"module": args["module"], "symbols": symbols}


def _verify_outline(text, args):
    # Compile only to the syntax tree. Never import or evaluate the module.
    tree = compile(text, "<review>", "exec", flags=ast.PyCF_ONLY_AST, dont_inherit=True)
    expected = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else (
                "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function")
            expected.append(dict(line=node.lineno, kind=kind, name=node.name))
    require(len(expected) <= 256 and all(len(x["name"]) <= 128 for x in expected),
            "outline_too_large")
    return {"module": args["module"], "symbols": expected}


MAX_HITS = 10
MAX_LINE = 1000


def _search(text, args):
    term = args["query"].casefold()
    hits = []
    count = 0
    for number, line in enumerate(text.splitlines(), 1):
        if term in line.casefold():
            count += 1
            if count <= MAX_HITS:
                if len(line) > MAX_LINE:
                    _invalid("Matching line too long to cite", "CITATION_LIMIT")
                hits.append({"line": number, "quote": line})
    if not count:
        _invalid("No line contains this phrase", "QUERY_NOT_FOUND",
                 requested=args["query"], matches=0)
    return {"document": args["document"], "matching_lines": count, "citations": hits}


def _verify_search(text, args):
    # Reconstruct line numbers and full verbatim quotes from the actual source.
    lines = text.splitlines()
    positions = [i for i, line in enumerate(lines) if args["query"].casefold() in line.casefold()]
    require(positions and all(len(lines[i]) <= MAX_LINE for i in positions[:MAX_HITS]),
            "unsupported_citation")
    return {"document": args["document"], "matching_lines": len(positions),
            "citations": [dict(line=i + 1, quote=lines[i]) for i in positions[:MAX_HITS]]}


_CATEGORY = re.compile(r"[a-z][a-z0-9_-]{0,39}")
_TICKET = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")


def _ticket_policy(args):
    if not _TICKET.fullmatch(args["ticket"]) or not _CATEGORY.fullmatch(args["category"]):
        return "invalid_ticket_fields"


def _routing_rules(text):
    try:
        rules = json.loads(text, object_pairs_hook=strict_object, parse_constant=reject_constant)
        if type(rules) is not dict or not 1 <= len(rules) <= 100:
            raise ValueError
        for key, rule in rules.items():
            if (not _CATEGORY.fullmatch(key) or type(rule) is not dict
                    or set(rule) != {"queue", "response_hours"}
                    or type(rule["queue"]) is not str or not _TICKET.fullmatch(rule["queue"])
                    or type(rule["response_hours"]) is not int
                    or not 1 <= rule["response_hours"] <= 720):
                raise ValueError
    except (ValueError, RecursionError):
        _invalid("Invalid ticket routing policy", "INVALID_ROUTING_POLICY")
    return rules


def _route(text, args):
    rules = _routing_rules(text)
    category = args["category"]
    if category not in rules:
        _invalid("No routing rule for category", "UNKNOWN_TICKET_CATEGORY",
                 requested=category, categories=sorted(rules))
    return {**args, **rules[category], "dispatched": False}


def _verify_route(text, args):
    entry = _routing_rules(text)[args["category"]]
    return {"ticket": args["ticket"], "category": args["category"], "queue": entry["queue"],
            "response_hours": entry["response_hours"], "dispatched": False}


@dataclass(frozen=True)
class Correction:
    code: str
    field: str
    route: str
    choices: str | None = None

    def diagnose(self, args, evidence):
        if evidence.get("requested") != args[self.field]:
            return None
        if self.choices:
            values = evidence.get(self.choices)
            if (type(values) is not list or not 1 <= len(values) <= 100
                    or not all(type(x) is str and _CATEGORY.fullmatch(x) for x in values)
                    or values != sorted(set(values)) or args[self.field] in values):
                return None
        if self.code == "QUERY_NOT_FOUND" and evidence.get("matches") != 0:
            return None
        return Finding("input", self.code.lower(), self.route)


@dataclass(frozen=True)
class LocalRead:
    contract: Capability
    source: LocalSource
    file_field: str | None
    operation: Callable
    check: Callable
    proof: str
    corrections: tuple[Correction, ...]
    input_policy: Callable | None = None
    fixed_file: str | None = None
    failure_observer: Callable | None = None

    def __post_init__(self):
        if (self.file_field is None) == (self.fixed_file is None):
            raise ValueError("A local read needs exactly one file binding")

    @property
    def key(self):
        return self.contract.domain, self.contract.name, self.contract.version

    def policy(self, args, source=None):
        if self.file_field:
            value = args[self.file_field]
            if not safe_name(value, self.source.extensions) or (
                    source is not None and not _filename(value, source)):
                return "invalid_local_filename"
        if self.input_policy:
            return self.input_policy(args)

    def register(self, registry, workspace):
        registry.register(self.contract, lambda args: self.invoke(workspace, args))
        # A terminal sentence period is invalid in all these identifier fields.
        # Free text such as a quoted search phrase must retain its punctuation.
        if self.file_field:
            registry.register_sentence_period_rule(
                self.contract.name, self.file_field,
                lambda prefix, value: safe_name(value, self.source.extensions))
        for field, pattern in (("ticket", _TICKET), ("category", _CATEGORY)):
            if field in self.contract.arguments:
                registry.register_sentence_period_rule(
                    self.contract.name, field,
                    lambda prefix, value, pattern=pattern: pattern.fullmatch(value) is not None)

    def _load(self, workspace, args):
        error = self.policy(args)
        if error:
            _invalid("Invalid local arguments", error.upper())
        name = args[self.file_field] if self.file_field else self.fixed_file
        return self.source.load(workspace, name)

    def invoke(self, workspace, args):
        name = self.contract.name
        text = None
        try:
            text, artifact = self._load(workspace, args)
            payload = self.operation(text, args)
            return {"status": "ok", "tool": name, "result": {**payload, "sha256": artifact.sha256}}
        except FailureSignal as exc:
            failure = describe_failure(name, exc)
            if text is not None and self.failure_observer is not None:
                # Observe the text already admitted by LocalSource. Never reopen
                # a path or change the outcome if optional diagnostics fail.
                try:
                    self.failure_observer(self.key, text, artifact.sha256, dict(args),
                                          failure["failure_id"], failure["failure_code"],
                                          failure["evidence"].get("line"))
                except Exception:
                    pass
            return failure

    def verify(self, workspace, args, result):
        text, artifact = self._load(workspace, args)
        require(result.get("sha256") == artifact.sha256, "source_changed")
        expected = self.check(text, args)
        expected["sha256"] = artifact.sha256
        # Canonical JSON also distinguishes true from 1 in proof fields.
        require(json.dumps(result, sort_keys=True, allow_nan=False) ==
                json.dumps(expected, sort_keys=True, allow_nan=False), "result_mismatch")
        return Verified(self.proof, artifact)

    def diagnose(self, args, code, evidence):
        for item in self.corrections:
            if code == item.code:
                return item.diagnose(args, evidence)
        if code == "MODULE_SYNTAX_ERROR":
            return Finding("syntax", "invalid_module", "review_source_file")
        if code in ("INVALID_ROUTING_POLICY", "ROUTING_POLICY_MISSING"):
            return Finding("configuration", "routing_policy_unavailable", "review_routing_policy")
        if code in {"LOCAL_READ_DENIED", "UNSAFE_LOCAL_INPUT", "INVALID_LOCAL_TEXT",
                    "UNSTABLE_LOCAL_INPUT", "LOCAL_INPUT_TOO_LARGE", "CITATION_LIMIT",
                    "MODULE_PARSE_LIMIT", "MODULE_OUTLINE_LIMIT"}:
            return Finding("input", code.lower(), "review_local_input")
        return None

    def repair_rules(self):
        return {(self.contract.domain, item.code, item.route): CorrectionRule(item.field, item.choices)
                for item in self.corrections}


READS = (
    LocalRead(
        Capability("inspect_module", "software_engineering",
                   "Inspect Python module definitions in a local .py file without running it",
                   {"module": _arg("Exact Python filename including .py")},
                   result_fields=("module", "symbols", "sha256")),
        LocalSource("sources", (".py",), 128_000, "MODULE_NOT_FOUND"), "module",
        _outline, _verify_outline, "static_python_outline",
        (Correction("MODULE_NOT_FOUND", "module", "request_module"),)),
    LocalRead(
        Capability("search_document", "research_assistant",
                   "Search local document text for a literal phrase and cite matching lines",
                   {"document": _arg("Exact .txt or .md filename"),
                    "query": _arg("Exact phrase to search for", label=False)},
                   result_fields=("document", "matching_lines", "citations", "sha256")),
        LocalSource("documents", (".md", ".txt"), 1_000_000, "DOCUMENT_NOT_FOUND"), "document",
        _search, _verify_search, "local_line_citations",
        (Correction("DOCUMENT_NOT_FOUND", "document", "request_document"),
         Correction("QUERY_NOT_FOUND", "query", "request_search_phrase")), input_policy=_search_policy),
    LocalRead(
        Capability("route_ticket", "business_automation",
                   "Route a support ticket by category using local rules, returning the queue and response time",
                   {"ticket": _arg("Ticket identifier"), "category": _arg("Exact category code")},
                   result_fields=("ticket", "category", "queue", "response_hours", "dispatched", "sha256")),
        LocalSource("business", (".json",), 32_000, "ROUTING_POLICY_MISSING"), None,
        _route, _verify_route, "ticket_policy_match",
        (Correction("UNKNOWN_TICKET_CATEGORY", "category", "request_ticket_category", "categories"),),
        input_policy=_ticket_policy, fixed_file="routing.json"),
)
