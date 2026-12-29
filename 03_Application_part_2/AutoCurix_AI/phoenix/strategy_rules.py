"""Bounded generators of advisory edits for registered, diagnosed failures."""
import ast
from dataclasses import dataclass
import io
import re
import tokenize
import unicodedata
from typing import Callable


MAX_OPTIONS = 3


@dataclass(frozen=True)
class Rule:
    """One versioned recovery mechanism, with its expected verification outcome."""
    cause: str
    mechanism: str
    field: str
    action: str
    expected: str
    generate: Callable
    choices_key: str | None = None
    needs_text: bool = False
    manual: bool = False


def _unique(current, choices, normalize):
    key = normalize(current)
    matches = [s for s in choices if key and normalize(s) == key]
    if len(matches) == 1 and matches[0] != current:
        return (matches[0],)
    return ()


def _heading(current, choices, text):
    if any(len(s) >= 200 for s in (*choices, current)):
        return ()
    return _unique(current, choices, lambda s: " ".join(s.casefold().split()))


def _category(current, choices, text):
    return _unique(current, choices, lambda s: s.replace("-", "_"))


def _term(word):
    return unicodedata.normalize("NFC", word.casefold())


def _phrases(current, choices, text):
    """Return actual line substrings, preserving their original spacing.

    The diagnostic normalization can match inside a longer word. Proposals
    are stricter and require a whole sequence of whitespace-delimited words.
    """
    if not text or len(text) > 262144 or not 1 <= len(current) <= 160:
        return ()
    words = [_term(word) for word in current.split()]
    if not words:
        return ()
    size, options = len(words), {}
    for line in text.splitlines():
        if len(line) > 1000:
            continue
        spans = list(re.finditer(r"\S+", line))
        terms = [_term(token[0]) for token in spans]
        for i in range(len(terms) - size + 1):
            if terms[i] != words[0] or terms[i:i + size] != words:
                continue
            literal = line[spans[i].start():spans[i + size - 1].end()]
            if (literal.isprintable() and len(literal) <= 160
                    and literal.casefold() != current.casefold()):
                options.setdefault(literal.casefold(), literal)
                if len(options) > MAX_OPTIONS:
                    # Do not silently choose the first few out of a larger set.
                    return ()
    return tuple(options.values())


def _suffix(source):
    """Close only outstanding lexical delimiters, without executing any code."""
    if not source or len(source) > 65536:
        return ""
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = []
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.ERRORTOKEN:
                return ""
            if token.type != tokenize.OP:
                continue
            if token.string in pairs:
                stack.append(pairs[token.string])
            elif token.string in pairs.values() and (not stack or stack.pop() != token.string):
                return ""
    except tokenize.TokenError as exc:
        if not exc.args[0].endswith("EOF in multi-line statement"):
            return ""
    except (ValueError, SyntaxError, RecursionError):
        return ""
    if not 1 <= len(stack) <= 8:
        return ""
    suffix = "".join(reversed(stack))
    try:
        ast.parse(source + suffix)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return ""
    return suffix


def _inline(current, choices, text):
    if len(current) > 1000 or not current.isprintable():
        return ()
    suffix = _suffix(current)
    return (current + suffix,) if suffix else ()


def _module(current, choices, text):
    # A module is a file binding, never a replaceable inline source argument.
    suffix = _suffix(text)
    return (suffix,) if suffix else ()


_TARGET = Rule("target_label_difference", "one_normalized_match_no_exact_key",
               "target", "use_observed_header", "target_present_and_step_verified",
               _heading, choices_key="available_columns")
_SYNTAX = "parser_and_tokenizer_agree_on_open_delimiter"

# This is a trusted, capability-version-scoped catalog. No request text, file
# names, model responses or imported reports can register a generator.
RULES = {
    **{("data_science", operation, 1, "TARGET_NOT_FOUND"): _TARGET
       for operation in ("train_classifier", "train_regressor", "preprocess_dataset", "automl_search")},
    ("software_engineering", "check_python_syntax", 1, "PYTHON_SYNTAX_ERROR"):
        Rule("incomplete_expression", _SYNTAX, "source", "close_inline_delimiters",
             "syntax_tree_verified", _inline),
    ("software_engineering", "inspect_module", 1, "MODULE_SYNTAX_ERROR"):
        Rule("incomplete_expression", _SYNTAX, "module", "review_module_delimiters",
             "reviewed_module_outline_verified", _module, needs_text=True, manual=True),
    ("research_assistant", "search_document", 1, "QUERY_NOT_FOUND"):
        Rule("phrase_difference", "normalized_line_hit_without_literal_hit", "query",
             "use_observed_phrase", "literal_citation_verified", _phrases, needs_text=True),
    ("business_automation", "route_ticket", 1, "UNKNOWN_TICKET_CATEGORY"):
        Rule("category_label_difference", "one_normalized_match_no_exact_key", "category",
             "use_observed_policy_key", "local_route_verified_without_dispatch",
             _category, choices_key="categories"),
}
