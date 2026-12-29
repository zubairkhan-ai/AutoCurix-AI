"""Regression tests for conflicting whole-request and per-task extractions."""
from copy import deepcopy
import json

import pytest

from phoenix.config import Config
from phoenix.decomposition import DecompositionEngine
from phoenix.dependencies import DependencyEngine
from phoenix.domain_adapters import build_registry, artifact_dependency_roles
from phoenix.staged_understanding import StagedTaskInterpreter

QUESTION = "What is the name of the file to be cleaned?"


class Replay:
    """Controlled model outputs. Only the question was recorded in the live log."""
    def __init__(self, src="raw.csv", dst="ready.csv"):
        self.parts = [f"Clean dataset {src} and save as {dst}",
                      f"and train a classifier on {dst} with target retained."]
        self.split = {"clean_dataset": {"file_name": src, "output_name": dst},
                      "train_classifier": {"file_name": dst, "target": "retained"}}
        self.whole = deepcopy(self.split)
        self.whole["train_classifier"]["file_name"] = src
        self.questions = [QUESTION]

    def generate(self, prompt, schema):
        props = schema["properties"]
        if "tasks" in props:
            return json.dumps({"tasks": self.parts})
        header, raw = prompt.rsplit("\nREQUEST JSON:\n", 1)
        text = json.loads(raw)
        full = text == " ".join(self.parts)
        if "names" in props:
            names = list(self.whole) if full else [list(self.split)[self.parts.index(text)]]
            return json.dumps({"names": names})
        name = json.loads(header.split("\nCAPABILITY:\n")[1])["name"]
        return json.dumps({"arguments": (self.whole if full else self.split)[name],
                           "constraints": [], "questions": self.questions
                           if full and name == "clean_dataset" else []})


def run(tmp_path, model, roles=None):
    registry = build_registry(Config(tmp_path))
    dec = DecompositionEngine(registry, StagedTaskInterpreter(registry, model), model)
    return DependencyEngine(dec, registry=registry, roles=(
        artifact_dependency_roles() if roles is None else roles)).preview(" ".join(model.parts))


@pytest.mark.parametrize("variant", ["reader", "writer", "swapped", "same"])
def test_shared_resource(tmp_path, variant):
    m = Replay("batch_07.csv", "final_batch_07.csv")
    if variant != "reader":
        m.whole = deepcopy(m.split)
    if variant in ("writer", "swapped"):
        m.whole["clean_dataset"]["file_name"] = "final_batch_07.csv"
    if variant == "swapped":
        m.whole["clean_dataset"]["output_name"] = "batch_07.csv"
    result = run(tmp_path, m)
    assert result["status"] == "planned", result
    producer, reader = result["steps"]
    assert producer["arguments"] == m.split["clean_dataset"]
    assert reader["arguments"] == m.split["train_classifier"]
    assert reader["depends_on"] == [producer["id"]]
    assert producer["approval_required"] and not result["execution_authorized"]
    assert result["dependency_review_required"]
    assert result["dependency_evidence"][0]["identifier"] == "final_batch_07.csv"


@pytest.mark.parametrize("variant", [
    "permission", "different_action", "third_file", "wrong_split", "target", "optional",
    "absent_roles", "namespace", "negation", "unrelated", "extensionless", "path",
])
def test_unproven_change_stays_blocked(tmp_path, variant):
    m = Replay()
    roles = artifact_dependency_roles()
    if variant == "permission":
        m.questions.append("May I overwrite the existing file?")
    elif variant == "different_action":
        m.questions = ["What is the name of the file to be deleted?"]
    elif variant == "third_file":
        m.parts[0] = m.parts[0].replace("raw.csv", "raw.csv or extra.csv")
    elif variant == "wrong_split":
        m.split["clean_dataset"]["file_name"] = "ready.csv"
    elif variant == "target":
        m.whole["train_classifier"]["target"] = "classifier"
    elif variant == "optional":
        m.whole["train_classifier"]["model"] = "classifier"
    elif variant == "absent_roles":
        roles = {}
    elif variant == "namespace":
        roles["train_classifier"] = (("consume", "file_name", "another"),)
    elif variant == "negation":
        m.parts[0] = "Do not " + m.parts[0]
    elif variant == "unrelated":
        m.parts[1] = m.parts[1].replace("ready.csv", "other.csv")
        m.split["train_classifier"]["file_name"] = "other.csv"
    elif variant == "extensionless":
        m = Replay("raw", "ready")
    elif variant == "path":
        m = Replay("../raw.csv", "ready.csv")
    result = run(tmp_path, m, roles)
    assert result["status"] == "blocked" and result["steps"] == []
    assert not result["execution_authorized"]


def test_only_changed_field_names_reported(tmp_path):
    m = Replay()
    m.whole["train_classifier"]["model"] = "classifier"
    result = run(tmp_path, m)
    assert result["detail"]["argument_differences"] == {
        "train_classifier": ["file_name", "model"]}
    assert result["detail"]["baseline_plan_status"] == "planned"


def test_second_domain_and_custom_roles():
    from phoenix.capabilities import Argument, Capability, CapabilityRegistry

    registry = CapabilityRegistry()
    field = Argument("string", True)
    def forbidden(args):
        pytest.fail("Preview executed a tool")
    registry.register(Capability("convert_document", "publishing", "Convert a document",
                                 {"src": field, "dst": field}, "write"), forbidden)
    registry.register(Capability("search_index", "research", "Search index",
                                 {"index": field}), forbidden)
    roles = {"convert_document": (("consume", "src", "text"), ("produce", "dst", "text")),
             "search_index": (("consume", "index", "text"),)}
    parts = ["Convert document draft.txt and export to final.txt", "then search index using final.txt."]
    request = " ".join(parts)

    class Interpreter:
        def generate(self, prompt, schema):
            return json.dumps({"tasks": parts})

        def understand(self, text):
            items = []
            if parts[0] in text:
                items.append(dict(name="convert_document", domain="publishing", permission="write",
                                  entities={"src": "draft.txt", "dst": "final.txt"}, missing_arguments=[]))
            if parts[1] in text:
                items.append(dict(name="search_index", domain="research", permission="read",
                                  entities={"index": "draft.txt" if text == request else "final.txt"},
                                  missing_arguments=[]))
            return dict(objective=text, domains=sorted(i["domain"] for i in items), capabilities=items,
                        constraints=[], questions=["Which file should be converted?"] if text == request else [],
                        status="clarification_required" if text == request else "understood")

    model = Interpreter()
    dec = DecompositionEngine(registry, model, model)
    assert dec.preview(request)["status"] == "blocked"
    result = DependencyEngine(dec, registry=registry, roles=roles).preview(request)
    assert result["status"] == "planned", result
    assert result["clarification_evidence"]["corrected_fields"] == {"search_index": ["index"]}
    assert result["steps"][1]["depends_on"] == [result["steps"][0]["id"]]
    assert result["steps"][0]["approval_required"] and not result["execution_authorized"]


@pytest.mark.parametrize("missing", [None, "file_name", "output_name"])
def test_file_conflict_without_free_text(tmp_path, missing):
    model = Replay("before_9.csv", "after_9.csv")
    model.questions = []
    if missing:
        del model.whole["clean_dataset"][missing]
    result = run(tmp_path, model)
    assert result["status"] == "planned", result
    producer, consumer = result["steps"]
    assert producer["arguments"] == model.split["clean_dataset"]
    assert consumer["arguments"] == model.split["train_classifier"]
    assert consumer["depends_on"] == [producer["id"]]
    assert result["clarification_evidence"]["corrected_fields"]["train_classifier"] == ["file_name"]
    assert producer["approval_required"] and not result["execution_authorized"]


@pytest.mark.parametrize("missing", [False, True])
@pytest.mark.parametrize("failure", ["model", "target", "no_roles", "extra_file", "wrong_split"])
def test_evidence_conflict_detail(tmp_path, missing, failure):
    model = Replay()
    model.questions = []
    if missing:
        del model.whole["clean_dataset"]["output_name"]
    if failure == "model":
        model.whole["train_classifier"]["model"] = "classifier"
    elif failure == "target":
        model.whole["train_classifier"]["target"] = "classifier"
    elif failure == "extra_file":
        model.parts[0] = model.parts[0].replace("raw.csv", "raw.csv or another.csv")
    elif failure == "wrong_split":
        model.split["clean_dataset"]["file_name"] = "ready.csv"
    result = run(tmp_path, model, {} if failure == "no_roles" else None)
    assert result["reason"] == "baseline_evidence_changed", result
    assert result["steps"] == [] and not result["execution_authorized"]
    detail = result["detail"]
    assert detail["comparison"] == ("partial" if missing else "typed")
    assert "file_name" in detail["argument_differences"]["train_classifier"]
    if failure in {"model", "target"}:
        assert failure in detail["argument_differences"]["train_classifier"]
    assert ".csv" not in json.dumps(detail)


def test_consistent_artifact_does_not_trigger_repair(tmp_path):
    model = Replay()
    model.whole = deepcopy(model.split)
    model.questions = []
    result = run(tmp_path, model)
    assert result["status"] == "planned" and "clarification_evidence" not in result
