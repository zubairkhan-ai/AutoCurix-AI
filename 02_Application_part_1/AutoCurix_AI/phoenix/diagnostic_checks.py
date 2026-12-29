"""Bounded checks on inputs from a trusted local run. No model, I/O or execution."""
import ast
from dataclasses import dataclass
import io
import tokenize
import unicodedata


@dataclass(frozen=True)
class Check:
    """A verdict concerns an explicit mechanism, never a guess about user intent."""
    key: str
    test: str
    result: str
    basis: str


def _label(key, requested, choices, normalize, test):
    if requested in choices:
        return Check(key, test, "conflict", "exact_key_present_despite_absence")
    value = normalize(requested)
    matches = sum(normalize(v) == value for v in choices) if value else 0
    if matches == 1:
        return Check(key, test, "confirmed", "one_normalized_match_no_exact_key")
    if matches:
        return Check(key, test, "supported", "multiple_normalized_matches")
    # Failure of this particular normalization does not rule out a spelling error.
    return Check(key, test, "unresolved", "no_normalized_match")


def target_check(args, details):
    choices = details["available_columns"]
    # The adapter truncates at 200 characters. An apparent match at the
    # truncation boundary need not be a match against a real column.
    if any(len(x) >= 200 for x in [args["target"], *choices]):
        return Check("target_label_difference", "header_case_whitespace", "unresolved",
                     "possibly_truncated_header")
    return _label("target_label_difference", args["target"], choices,
                  lambda s: " ".join(s.casefold().split()), "header_case_whitespace")


def category_check(args, details):
    return _label("category_label_difference", args["category"], details["categories"],
                  lambda s: s.replace("-", "_"), "policy_hyphen_underscore")


def syntax_check(source, line):
    """Require an independent lexical witness and agreement with the parser."""
    def finding(result, basis):
        return Check("incomplete_expression", "unclosed_delimiter", result, basis)

    if not source or len(source) > 65536:
        return finding("unresolved", "outside_parser_check_bounds")
    try:
        ast.parse(source)
    except SyntaxError as exc:
        if exc.lineno != line:
            return finding("conflict", "parser_line_disagrees")
        if "was never closed" not in exc.msg:
            return finding("unresolved", "other_syntax_failure")
    except (RecursionError, ValueError, OverflowError):
        return finding("unresolved", "parser_limit")
    else:
        return finding("conflict", "parser_accepted_failed_source")

    pairs = {")": "(", "]": "[", "}": "{"}
    stack = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type != tokenize.OP:
                continue
            if token.string in pairs.values():
                stack.append((token.string, token.start[0]))
            elif token.string in pairs:
                if not stack or stack.pop()[0] != pairs[token.string]:
                    return finding("unresolved", "mixed_delimiters")
    except tokenize.TokenError as exc:
        if (exc.args[0].endswith("EOF in multi-line statement") and stack
                and any(n == line for _, n in stack)):
            return finding("confirmed", "parser_and_tokenizer_agree_on_open_delimiter")
    except (SyntaxError, ValueError, RecursionError):
        pass
    return finding("unresolved", "no_independent_token_evidence")


def phrase_check(text, query):
    """Compare against the same lines inspected by the case-insensitive literal search."""
    def normalize(value):
        return " ".join(unicodedata.normalize("NFC", value.casefold()).split())

    def finding(result, basis):
        return Check("phrase_difference", "line_whitespace_or_unicode", result, basis)

    if not query.strip() or len(query) > 160 or len(text) > 262144:
        return finding("unresolved", "outside_search_check_bounds")
    term = query.casefold()
    normalized = normalize(query)
    near = False
    for line in text.splitlines():
        if term in line.casefold():
            return finding("conflict", "literal_hit_despite_zero_matches")
        # Bound Unicode normalization work even on a pathological long line.
        if not near and len(line) <= 1000 and normalized in normalize(line):
            near = True
    if near:
        return finding("confirmed", "normalized_line_hit_without_literal_hit")
    return finding("unresolved", "no_normalized_hit_in_checked_lines")


# Version pins keep these probes local to their known input semantics.
_LOCAL = {
    ("software_engineering", "inspect_module", 1, "MODULE_SYNTAX_ERROR"): "module",
    ("research_assistant", "search_document", 1, "QUERY_NOT_FOUND"): "document",
}


def local_check(contract, code, text, args, line):
    kind = _LOCAL.get((*contract, code))
    if kind == "module":
        return syntax_check(text, line)
    if kind == "document":
        return phrase_check(text, args["query"])
    # A policy needs only the existing bounded list of keys and the content
    # identity. There is no need to inspect queue names or response times.
    return None


def outcome_check(contract, code, args, details):
    domain, operation, version = contract
    if version != 1:
        return None
    if code == "TARGET_NOT_FOUND" and domain == "data_science":
        return target_check(args, details)
    if (domain, operation, code) == ("business_automation", "route_ticket", "UNKNOWN_TICKET_CATEGORY"):
        return category_check(args, details)
    if (domain, operation, code) == ("software_engineering", "check_python_syntax", "PYTHON_SYNTAX_ERROR"):
        return syntax_check(args["source"], details["line"])
    return None
