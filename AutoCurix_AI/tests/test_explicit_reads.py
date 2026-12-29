"""Complete, labelled read previews. No Ollama service or benchmark lookups."""
from copy import deepcopy
import json

import pytest

from phoenix import domains
from phoenix.capabilities import Argument, Capability
from phoenix.config import Config
from phoenix.execution import ExecutionApproval
from phoenix.explicit_reads import labelled_read
from phoenix.llm import LLMError


class Intent:
    def __init__(self, reply='{"names":["route_ticket"]}'):
        self.reply = reply
        self.calls = []

    def generate(self, prompt, schema):
        self.calls.append((prompt, schema))
        if set(schema["properties"]) != {"names"}:
            raise AssertionError("A complete read needs no generated argument values or spans")
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def service(tmp_path):
    return domains.build_coordinator(Config(tmp_path))


@pytest.mark.parametrize("source,ticket,category", [
    ("Route ticket OP-530 with category shipping", "OP-530", "shipping"),
    ("Please route the ticket BX-41 with category account.", "BX-41", "account"),
    ("ROUTE TICKET: S_204, CATEGORY: local_pickup", "S_204", "local_pickup"),
    ("Route ticket=K-52 and category=credit-note", "K-52", "credit-note"),
    ("Route a ticket 84319 using category billing", "84319", "billing"),
    ("Route ticket 01a-a with category unlisted", "01a-a", "unlisted"),
])
def test_full_span_one_intent_call_and_same_plan_as_typed_input(service, tmp_path, source, ticket, category):
    model = Intent()
    result = domains.preview_request(service, source, model)
    expected = domains.preview_tasks(service, source, [{"source": source, "capability": "route_ticket",
                                                       "arguments": dict(ticket=ticket, category=category)}])
    assert result == expected and result["status"] == "valid", result
    assert not result["execution_authorized"]
    assert result["plan"]["tasks"][0]["source"] == source
    assert len(model.calls) == 1
    prompt, schema = model.calls[0]
    assert json.loads(prompt.split("REQUEST JSON:\n")[-1]) == source
    assert "minItems" not in schema["properties"]["names"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("reply,expected", [
    ('{"names":[]}', "unsupported"),
    ('{"names":["check_python_syntax"]}', "invalid_llm_response"),
    ('{"names":["route_ticket","route_ticket"]}', "invalid_llm_response"),
    ('{"names":["route_ticket"],"execute":true}', "invalid_llm_response"),
    ('{"names":[],"names":["route_ticket"]}', "invalid_llm_response"),
    ('{"names":["route_ticket"],"score":NaN}', "invalid_llm_response"),
    ("broken", "invalid_llm_response"),
    (" " * 5000, "invalid_llm_response"),
    (None, "invalid_llm_response"),
    (LLMError("sensitive detail"), "llm_unavailable"),
])
def test_failed_intent_never_becomes_a_plan(service, tmp_path, reply, expected):
    model = Intent(reply)
    result = domains.preview_request(service, "Route ticket INV-823 with category invoices", model)
    assert result["status"] == "blocked" and result["plan"] is None
    assert not result["execution_authorized"] and len(model.calls) == 1
    assert result["detail"]["upstream_status"] == expected
    assert result["detail"]["stage"] == "selection" and "sensitive" not in json.dumps(result)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("source", [
    "Route ticket ID-3", "Route ticket ID-3 with category",
    "Do not route ticket ID-3 with category payments", "Route ticket ID-3 without category payments",
    "Route ticket ID-3 if category payments", "Route ticket ID-3 with category payments unless closed",
    "Route ticket ID-3 with category payments or orders",
    "Route ticket ID-3 with category payments with category sales",
    "Route ticket ID-3 with category payments and then check Python syntax of done = 1",
    "Route ticket ID-3 with category payments and send a message",
    "Route ticket ID-3 with category payments and priority urgent",
    "Route ticket ID-3 with category payments\n", "Route ticket ID-3 with category payments?",
    "Route ticket ID-3 with category payments..", "Route ticket ..\\bad with category payments",
    "Route ticket ID-3 with category 'two words'", "Route ticket ID-3 with category if",
    "Search document note.md for returns", "Inspect module api.py", "List available dataset files.",
    "Train a classifier on mail.csv with target opened and seed 7.",
    "Route ticket B-09 with category " + "a"*1001, "", None,
])
def test_partial_or_unrelated_requests_stay_on_the_general_path(service, source):
    assert labelled_read(source, service.executor.validator.registry.discover()) is None


def test_match_is_contract_based_and_never_guesses_permissions():
    fields = {key: Argument("string", required=True, explicit_label=True) for key in ("parcel", "region")}
    entry = Capability("locate_parcel", "logistics", "Locate a parcel", fields).schema()
    source = "Locate parcel PX-380 with region south"
    assert labelled_read(source, [entry]) == (entry, {"parcel": "PX-380", "region": "south"})
    assert labelled_read(source, [entry, entry]) is None
    for mode in ("write", "network", "execute"):
        assert labelled_read(source, [{**entry, "permission": mode}]) is None
    for change in ({"x-explicit-label": False}, {"type": "integer"}):
        modified = deepcopy(entry)
        modified["input_schema"]["properties"]["region"].update(change)
        assert labelled_read(source, [modified]) is None
    modified = deepcopy(entry)
    modified["input_schema"]["required"].remove("region")
    assert labelled_read(source, [modified]) is None


def test_ticket_policy_remains_authoritative(service, tmp_path):
    report = domains.preview_request(service, "Route ticket Z-003 with category INVALID", Intent())
    assert report["status"] == "blocked" and report["reason"] == "invalid_ticket_fields"
    assert not list(tmp_path.iterdir())


def test_real_routing_requires_digest_and_verified_policy(service, tmp_path):
    policy = tmp_path / "business" / "routing.json"
    policy.parent.mkdir()
    policy.write_text(json.dumps({"exchange": {"queue": "ServiceDesk", "response_hours": 5}}))
    source = "Route ticket TX-921 with category exchange"
    model = Intent()
    report = domains.preview_request(service, source, model)
    assert report["status"] == "valid" and "ServiceDesk" not in model.calls[0][0]
    for approval in (None, ExecutionApproval("0"*64)):
        result = service.execute(report["plan"], objective=source, approval=approval)
        assert result["status"] == "blocked" and not result["execution_authorized"]
    result = service.execute(report["plan"], objective=source, approval=ExecutionApproval(report["plan_sha256"]))
    assert result["verified"] and result["steps"][0]["verification"]["code"] == "ticket_policy_match"
    route = result["steps"][0]["outcome"]["result"]
    assert route["queue"] == "ServiceDesk" and route["response_hours"] == 5 and route["dispatched"] is False


def test_unknown_category_still_needs_reviewed_repair(service, tmp_path):
    policy = tmp_path / "business" / "routing.json"
    policy.parent.mkdir()
    policy.write_text('{"tracking":{"queue":"Logistics","response_hours":6}}')
    source = "Route ticket PK-11 with category parcel"
    model = Intent()
    report = domains.preview_request(service, source, model)
    session = domains.repair_session(service)
    result = session.start(report["plan"], objective=source, approval=ExecutionApproval(report["plan_sha256"]))
    assert result["route"] == "request_ticket_category" and result["repair"]["choices"] == ["tracking"]
    assert result["repair"]["current"] == "parcel"
    updated = session.propose("tracking")
    assert not session.resume(reviewed_sha256=report["plan_sha256"])["verified"]
    assert session.resume(reviewed_sha256=updated["repair_sha256"])["verified"]


def test_general_interpreter_still_handles_noncanonical_ticket_wording(service):
    request = "Route support ticket CX-6 with category delivery."

    class General:
        stages = []

        def generate(self, prompt, schema):
            stage = next(iter(schema["properties"]))
            self.stages.append(stage)
            return json.dumps({
                "names": {"names": ["route_ticket"]},
                "arguments": {"arguments": {"ticket": "CX-6", "category": "delivery."},
                              "constraints": [], "questions": []},
                "tasks": {"tasks": [request]},
            }[stage])

    model = General()
    result = domains.preview_request(service, request, model)
    assert result["status"] == "valid", result
    assert result["plan"]["steps"][0]["arguments"] == {"ticket": "CX-6", "category": "delivery"}
    assert model.stages == ["names", "arguments", "tasks"]
