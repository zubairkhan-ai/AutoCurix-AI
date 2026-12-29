"""Offline regressions for punctuation at the boundary of a prose request."""
import json

import pytest

from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.domain_adapters import register_software_probe
from phoenix.llm import OllamaClient
from phoenix.staged_understanding import StagedTaskInterpreter
from phoenix.validation_demo import validate_request


def extraction(**values):
    return {"arguments": values, "constraints": [], "questions": []}


def interpret(request, source, *, method="understand", registry=None, name="check_python_syntax"):
    if registry is None:
        registry = CapabilityRegistry()
        register_software_probe(registry)

    class Model:
        def generate(self, prompt, schema):
            if "names" in schema["properties"]:
                return json.dumps({"names": [name]})
            return json.dumps(extraction(source=source))

    return getattr(StagedTaskInterpreter(registry, Model()), method)(request)


@pytest.mark.parametrize("method", ["understand", "recover"])
@pytest.mark.parametrize("value,expected", [
    ("y = 2.", "y = 2"),
    ("count=43.", "count=43"),
    ("delta  =  -12.", "delta  =  -12"),
    ("ratio = 2.75.", "ratio = 2.75"),
    ("offset = .125.", "offset = .125"),
    ("k = 1.2e-4.", "k = 1.2e-4"),
    ("z = 2.0", "z = 2.0"),
    ("a = ...", "a = ..."),
    ("a = 2..", "a = 2.."),
    ("a = obj.", "a = obj."),
    ("a = obj.field2.", "a = obj.field2."),
    ("a = (2.", "a = (2."),
    ("a = 1 # step 2.", "a = 1 # step 2."),
    ('label = "v2."', 'label = "v2."'),
])
def test_only_prose_period_after_number(method, value, expected):
    request = "Validate Python syntax for " + value + "  "
    report = interpret(request, value, method=method)
    assert report["status"] == "understood", report
    assert report["capabilities"][0]["entities"] == {"source": expected}
    assert report["objective"] == request and report["questions"] == []
    assert report["interpretation_trace"]["model_calls"] == 2


@pytest.mark.parametrize("request_text", [
    "Check Python syntax of `price = 12.`",
    'Check Python syntax of "price = 12."',
    "Check Python syntax of price = 12. without running it",
    "Check Python syntax of\nprice = 12.",
    "Check Python syntax of price = 12. and then list datasets",
    "Check Python syntax verbatim of price = 12.",
    "Check this exact Python code price = 12.",
])
def test_explicit_or_internal_float_literal_unchanged(request_text):
    report = interpret(request_text, "price = 12.")
    assert report["status"] == "understood", report
    assert report["capabilities"][0]["entities"]["source"] == "price = 12."


def test_no_normalization_before_verbatim_validation():
    report = interpret("Check Python syntax of units = 8", "units = 8.")
    assert report["status"] == "invalid_llm_response"
    assert report["validation_reason"] == "Ungrounded entity: source"


def test_old_registration_interface_remains_supported():
    class LegacyRegistry:
        def register(self, contract, handler):
            self.contract = contract
            self.handler = handler

    r = LegacyRegistry()
    register_software_probe(r)
    assert r.contract.name == "check_python_syntax"
    assert r.handler({"source": "level = 6."})["result"]["valid"] is True


def test_filename_in_an_earlier_clause_is_not_a_literal_directive():
    request = "Analyze raw.csv and check Python syntax of total = 36."
    report = interpret(request, "total = 36.")
    assert report["capabilities"][0]["entities"]["source"] == "total = 36"


def test_other_domains_and_explicit_invocation_preserve_text():
    r = CapabilityRegistry()
    r.register(Capability("inspect_source", "editorial", "Inspect source", {"source": Argument("string", True)}),
               lambda args: {"status": "ok", "tool": "inspect_source", "result": dict(args)})
    register_software_probe(r)
    before = r.discover()
    source = "Section 12."
    request = "Inspect source of " + source
    report = interpret(request, source, registry=r, name="inspect_source")
    assert report["capabilities"][0]["entities"]["source"] == source
    r.register_sentence_period_rule("inspect_source", "source", lambda prefix, text: True)
    assert r.discover() == before
    assert r.invoke("inspect_source", {"source": source})["result"]["source"] == source
    with pytest.raises(ValueError):
        r.register_sentence_period_rule("inspect_source", "source", lambda prefix, text: True)


@pytest.mark.parametrize("permission,arg", [
    ("write", Argument("string")),
    ("read", Argument("integer")),
    ("read", Argument("string", choices=("no.", "yes."))),
])
def test_rule_is_only_for_unconstrained_read_text(permission, arg):
    r = CapabilityRegistry()
    r.register(Capability("read_value", "sample", "Read a value", {"value": arg}, permission),
               lambda _: pytest.fail("Unexpected invocation"))
    with pytest.raises(ValueError):
        r.register_sentence_period_rule("read_value", "value", lambda prefix, text: True)


def _ordered_preview(tmp_path, monkeypatch, baseline, local):
    train = {"names": ["train_classifier"]}
    check = {"names": ["check_python_syntax"]}
    both = {"names": train["names"] + check["names"]}
    fit = extraction(file_name="cohort.csv", target="label")
    answers = iter([both, both, fit, extraction(source=baseline),
                    train, fit, check, extraction(source=local)])

    def reply(self, path, payload):
        assert path == "/api/generate" and payload["model"] == "qwen2.5:3b"
        data = next(answers)
        if "source" in data.get("arguments", {}):
            choices = payload["format"]["properties"]["arguments"]["properties"]["source"]["enum"]
            assert data["arguments"]["source"] in choices
        return {"done": True, "response": json.dumps(data)}

    monkeypatch.setattr(OllamaClient, "_request", reply)
    objective = ("Train a classifier on cohort.csv with target label "
                 "and then check Python syntax of counter = 41.")
    report = validate_request(objective, config=Config(tmp_path))
    assert next(answers, None) is None
    return report


@pytest.mark.parametrize("first,second", [
    ("counter = 41.", "counter = 41."),
    ("counter = 41.", "counter = 41"),
    ("counter = 41", "counter = 41."),
])
def test_both_passes_match_clean_plan_and_digest(tmp_path, monkeypatch, first, second):
    clean = _ordered_preview(tmp_path, monkeypatch, "counter = 41", "counter = 41")
    result = _ordered_preview(tmp_path, monkeypatch, first, second)
    assert result["status"] == "review_required", result
    assert result == clean and result["execution_authorized"] is False
    plan = result["plan"]
    assert plan["objective"].endswith("counter = 41.")
    assert plan["tasks"][1]["source"] == "and then check Python syntax of counter = 41."
    train, check = plan["steps"]
    assert train["arguments"] == {"file_name": "cohort.csv", "target": "label"}
    assert check["arguments"] == {"source": "counter = 41"}
    assert check["depends_on"] == [train["id"]]
    assert not list(tmp_path.iterdir())


def test_real_source_disagreement_stays_blocked(tmp_path, monkeypatch):
    result = _ordered_preview(tmp_path, monkeypatch, "counter = 41.", "counter")
    assert result["status"] == "blocked" and result["plan"] is None
    assert result["detail"]["argument_differences"] == {"check_python_syntax": ["source"]}
    assert result["execution_authorized"] is False
