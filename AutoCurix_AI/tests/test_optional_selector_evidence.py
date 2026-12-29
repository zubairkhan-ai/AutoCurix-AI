"""Real preview pipeline, controlled model responses. No live Ollama required."""
from copy import deepcopy
import json

import pytest

from phoenix.config import Config
from phoenix.decomposition import DecompositionEngine
from phoenix.dependencies import DependencyEngine
from phoenix.domain_adapters import artifact_dependency_roles, build_registry
from phoenix.staged_understanding import StagedTaskInterpreter


class Responses:
    def __init__(self, source="raw.csv", output="ready.csv", target="flag", suffix=""):
        self.parts = [f"Clean dataset {source} and save as {output}",
                      f"and train a classifier on {output} with target {target}{suffix}."]
        self.whole = {"clean_dataset": {"file_name": source, "output_name": output},
                      "train_classifier": {"file_name": output, "target": target}}
        self.split = deepcopy(self.whole)
        self.questions = []
        self.calls = 0
        self.force_retry = False

    def generate(self, prompt, schema):
        self.calls += 1
        props = schema["properties"]
        if "tasks" in props:
            return json.dumps({"tasks": self.parts})
        header, data = prompt.rsplit("\nREQUEST JSON:\n", 1)
        request = json.loads(data)
        full = request == " ".join(self.parts)
        if "names" in props:
            names = list(self.whole) if full else [list(self.split)[self.parts.index(request)]]
            return json.dumps({"names": names})
        name = json.loads(header.split("\nCAPABILITY:\n")[1])["name"]
        fields = props["arguments"]["properties"]
        args = (self.whole if full else self.split)[name]
        args = {key: value for key, value in args.items() if key in fields}
        if self.force_retry and full and name == "train_classifier" and "model" in fields:
            if "enum" not in fields["model"]:
                args["model"] = "not_user_supplied"
        return json.dumps({"arguments": args, "constraints": [], "questions":
                           self.questions if full and name == "clean_dataset" else []})


def preview(tmp_path, llm, roles=None):
    registry = build_registry(Config(tmp_path))
    engine = DecompositionEngine(registry, StagedTaskInterpreter(registry, llm), llm)
    return DependencyEngine(engine, registry=registry, roles=(
        artifact_dependency_roles() if roles is None else roles)).preview(" ".join(llm.parts))


@pytest.mark.parametrize("whole,split", [
    ("classifier", None), (None, "classifier"), ("raw.csv", None),
    ("ready.csv", "classifier"), ("train a classifier", "flag"), (None, "flag"),
    ("classifier", "classifier"),
])
def test_unclaimed_option_on_verified_transfer(tmp_path, whole, split):
    llm = Responses()
    if whole:
        llm.whole["train_classifier"]["model"] = whole
    if split:
        llm.split["train_classifier"]["model"] = split
    result = preview(tmp_path, llm)
    assert result["status"] == "planned", result
    first, second = result["steps"]
    assert first["arguments"] == {"file_name": "raw.csv", "output_name": "ready.csv"}
    assert second["arguments"] == {"file_name": "ready.csv", "target": "flag"}
    assert first["approval_required"] and result["execution_authorized"] is False
    assert result["dependency_review_required"]
    assert second["depends_on"] == [first["id"]]
    assert result["dependency_evidence"][0]["identifier"] == "ready.csv"
    assert result["clarification_evidence"]["corrected_fields"] == {"train_classifier": ["model"]}
    assert llm.calls == 9


def test_recovery_with_longer_identifiers(tmp_path):
    llm = Responses("source_data.csv", "prepared_source_data.csv", "responded")
    llm.force_retry = True
    llm.whole["train_classifier"]["model"] = "classifier"
    result = preview(tmp_path, llm)
    assert result["status"] == "planned", result
    assert llm.calls > 9
    assert result["steps"][1]["arguments"] == {
        "file_name": "prepared_source_data.csv", "target": "responded"}


@pytest.mark.parametrize("suffix,proposal", [
    (" using knn", "knn"), (" using random_forest", "classifier"),
    (" using experimental", "experimental"), (" model=classifier", "classifier"),
    (" using random forest", "random forest"), (" with model flag", "flag"),
    (" without scaling", "classifier"), (" using classifier", "classifier"),
])
def test_unexplained_user_text_keeps_conflict_blocked(tmp_path, suffix, proposal):
    llm = Responses(suffix=suffix)
    llm.whole["train_classifier"]["model"] = proposal
    result = preview(tmp_path, llm)
    assert result["reason"] == "baseline_evidence_changed", result
    assert result["steps"] == [] and result["execution_authorized"] is False


@pytest.mark.parametrize("arg", ["target", "file_name", "seed", "imputation", "model"])
def test_never_erase_other_conflicts(tmp_path, arg):
    # Give the model two distinct literal numbers. A missing seed alone
    # would be filled by the existing explicit-label extractor.
    llm = Responses(target="17", suffix=" and seed 23") if arg == "seed" else Responses()
    if arg == "model":
        llm.questions = ["May I overwrite the existing resource?"]
    else:
        llm.whole["train_classifier"][arg] = {
            "target": "classifier", "file_name": "raw.csv", "seed": "17", "imputation": "flag"
        }[arg]
    llm.whole["train_classifier"]["model"] = "classifier"
    result = preview(tmp_path, llm)
    assert result["status"] == "blocked" and result["steps"] == []
    assert result["execution_authorized"] is False


def test_explicit_model_and_typed_seed_remain(tmp_path):
    llm = Responses(suffix=" using knn and seed 17")
    for data in (llm.whole, llm.split):
        data["train_classifier"].update(model="knn", seed="17")
    result = preview(tmp_path, llm)
    assert result["status"] == "planned", result
    assert result["steps"][1]["arguments"] == {
        "file_name": "ready.csv", "target": "flag", "model": "knn", "seed": 17}
    assert "clarification_evidence" not in result


def test_no_artifact_proof_no_change(tmp_path):
    llm = Responses()
    llm.whole["train_classifier"]["model"] = "classifier"
    assert preview(tmp_path, llm, roles={})["reason"] == "baseline_evidence_changed"


def test_missing_explicit_seed_still_recovered(tmp_path):
    llm = Responses(suffix=" and seed 23")
    llm.whole["train_classifier"].update(seed="23", model="classifier")
    result = preview(tmp_path, llm)
    assert result["steps"][1]["arguments"] == {
        "file_name": "ready.csv", "target": "flag", "seed": 23}


def test_shared_filename_question_and_phantom_option(tmp_path):
    llm = Responses()
    llm.questions = ["What is the name of the file to be cleaned?"]
    llm.split["train_classifier"]["model"] = "classifier"
    result = preview(tmp_path, llm)
    assert result["status"] == "planned", result
    assert "model" not in result["steps"][1]["arguments"]
    assert result["steps"][0]["approval_required"] and not result["execution_authorized"]


def test_supported_choice_never_silently_removed(tmp_path):
    llm = Responses(target="knn")
    llm.whole["train_classifier"]["model"] = "knn"
    result = preview(tmp_path, llm)
    assert result["reason"] == "baseline_evidence_changed"


def test_non_training_adapter_opt_in_preserves_contracts():
    from phoenix.capabilities import Argument, Capability, CapabilityRegistry
    from phoenix.planning import _fingerprint

    registry = CapabilityRegistry()
    required = Argument("string", True)

    def forbidden(args):
        pytest.fail("Preview cannot execute tools")

    registry.register(Capability("convert_document", "publishing", "Convert a document",
                                 {"src": required, "dst": required}, "write"), forbidden)
    registry.register(Capability("search_index", "research", "Search index",
                                 {"index": required, "strategy": Argument("string")}), forbidden)
    roles = {"convert_document": (("consume", "src", "text"), ("produce", "dst", "text")),
             "search_index": (("consume", "index", "text"),)}
    parts = ["Convert document raw.txt and export to digest.txt",
             "then search index from digest.txt."]
    objective = " ".join(parts)

    class Interpreter:
        def generate(self, prompt, schema):
            return json.dumps({"tasks": parts})

        def understand(self, text):
            items = []
            if parts[0] in text:
                items.append(dict(name="convert_document", domain="publishing", permission="write",
                                  entities={"src": "raw.txt", "dst": "digest.txt"}, missing_arguments=[]))
            if parts[1] in text:
                arguments = {"index": "digest.txt"}
                if text == objective:
                    arguments["strategy"] = "index"
                items.append(dict(name="search_index", domain="research", permission="read",
                                  entities=arguments, missing_arguments=[]))
            return dict(objective=text, domains=sorted(i["domain"] for i in items), capabilities=items,
                        constraints=[], questions=[], status="understood")

    dec = DecompositionEngine(registry, Interpreter(), Interpreter())
    engine = DependencyEngine(dec, registry=registry, roles=roles)
    assert engine.preview(objective)["status"] == "blocked"
    before = registry.discover()
    with pytest.raises(ValueError):
        registry.register_optional_selector("search_index", "index", ("fast",))
    registry.register_optional_selector("search_index", "strategy", ("fast", "exact"))
    assert registry.discover() == before
    result = engine.preview(objective)
    assert result["status"] == "planned", result
    assert result["steps"][1]["arguments"] == {"index": "digest.txt"}
    assert result["steps"][1]["contract_hash"] == _fingerprint(before[1])
    assert result["steps"][0]["approval_required"] and not result["execution_authorized"]
