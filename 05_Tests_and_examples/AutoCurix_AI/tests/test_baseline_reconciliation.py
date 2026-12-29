"""Exercise the real non-executing pipeline with controlled model responses."""
import json

import pytest

from phoenix.config import Config
from phoenix.decomposition import DecompositionEngine
from phoenix.dependencies import DependencyEngine
from phoenix.domain_adapters import artifact_dependency_roles, build_registry
from phoenix.staged_understanding import StagedTaskInterpreter

FIRST = "Clean dataset orders.csv and save as cleaned_orders.csv"
SECOND = "and train a classifier on cleaned_orders.csv with target purchased."
REQUEST = FIRST + " " + SECOND
META = "Is there any enum provided for this CAPABILITY?"


class Model:
    def __init__(self, questions, changed=False, retry=False):
        self.questions = questions
        self.changed = changed
        self.retry = retry
        self.groups = []

    def generate(self, prompt, schema):
        props = schema["properties"]
        if "tasks" in props:
            return json.dumps({"tasks": [FIRST, SECOND]})
        body, raw = prompt.rsplit("\nREQUEST JSON:\n", 1)
        request = json.loads(raw)
        if "names" in props:
            names = []
            if FIRST in request:
                names.append("clean_dataset")
            if SECOND in request:
                names.append("train_classifier")
            return json.dumps({"names": names})
        contract = json.loads(body.split("\nCAPABILITY:\n")[1])
        fields = props["arguments"]["properties"]
        questions = []
        if contract["name"] == "clean_dataset":
            args = {"file_name": "orders.csv", "output_name": "cleaned_orders.csv"}
        else:
            args = {"file_name": "cleaned_orders.csv", "target": "purchased"}
            if request == REQUEST:
                if self.retry and "file_name" in fields and "enum" not in fields["file_name"]:
                    args["model"] = "invented"
                elif self.retry:
                    assert set(contract["arguments"]) == set(fields)
                    assert set(contract["required"]) == set(fields) & set(args)
                    self.groups.append(set(fields))
                    args = {k: v for k, v in args.items() if k in fields}
                else:
                    questions = self.questions
                    if self.changed:
                        args["file_name"] = "orders.csv"
        return json.dumps({"arguments": args, "questions": questions, "constraints": []})


def preview(tmp_path, model):
    registry = build_registry(Config(tmp_path))
    engine = DecompositionEngine(registry, StagedTaskInterpreter(registry, model), model)
    return DependencyEngine(engine, registry=registry, roles=artifact_dependency_roles()).preview(REQUEST)


@pytest.mark.parametrize("retry", [False, True])
def test_grounded_artifact(tmp_path, retry):
    model = Model([META], retry=retry)
    result = preview(tmp_path, model)
    assert result["status"] == "planned", result
    if retry:
        assert len(model.groups) > 1
    first, second = result["steps"]
    assert first["approval_required"] and not result["execution_authorized"]
    assert second["depends_on"] == [first["id"]]
    assert second["arguments"] == {"file_name": "cleaned_orders.csv", "target": "purchased"}
    assert result["dependency_evidence"][0]["kind"] == "artifact_identity"


@pytest.mark.parametrize("questions,changed", [
    ([META], True), (["Which version should be used?"], False),
    ([META, "May I overwrite the existing output?"], False),
])
def test_uncertain_baseline_preserves_evidence(tmp_path, questions, changed):
    result = preview(tmp_path, Model(questions, changed))
    assert result["reason"] == "baseline_ambiguity", result
    assert result["detail"]["questions"] == questions
    assert result["detail"]["typed_steps_agree"] == (not changed)
    assert not result["execution_authorized"] and result["steps"] == []
