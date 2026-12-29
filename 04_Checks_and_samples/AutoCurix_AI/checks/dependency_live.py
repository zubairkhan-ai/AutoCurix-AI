"""Run from project root with python -m pytest checks/dependency_live.py -q."""
import os

import pytest

from phoenix.config import Config
from phoenix.decomposition import DecompositionEngine
from phoenix.dependencies import DependencyEngine
from phoenix.domain_adapters import artifact_dependency_roles, build_registry, register_software_probe
from phoenix.llm import OllamaClient
from phoenix.staged_understanding import StagedTaskInterpreter


@pytest.mark.parametrize("case", ["shared", "ordered", "unrelated"])
def test_live_preview(case):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Enable PHOENIX_LIVE_TEST=1 for this live check"
    config = Config.from_env()
    assert config.model == "qwen2.5:3b"
    registry = build_registry(config)
    register_software_probe(registry)
    model = OllamaClient(config)
    engine = DependencyEngine(
        DecompositionEngine(registry, StagedTaskInterpreter(registry, model), model),
        registry=registry, roles=artifact_dependency_roles(),
    )
    clean = "Clean dataset orders.csv and save as cleaned_orders.csv"
    train = "train a classifier on leads.csv with target converted"
    requests = {
        "shared": clean + " and train a classifier on cleaned_orders.csv with target purchased.",
        "ordered": "Train a classifier on leads.csv with target converted and then check Python syntax of y = 2.",
        "unrelated": clean + " and " + train + ".",
    }
    result = engine.preview(requests[case])
    assert result["status"] == "planned", (result.get("reason"), result.get("detail"))
    assert result["execution_authorized"] is False
    assert result["dependency_review_required"] is True
    assert not result["ambiguous_artifact_dependencies"]
    first, second = result["steps"]
    assert not first["depends_on"]
    assert second["depends_on"] == ([] if case == "unrelated" else [first["id"]])
    assert bool(result["unresolved_dependency_boundaries"]) == (case == "unrelated")
    if case == "ordered":
        assert first["capability"] == "train_classifier"
        assert first["arguments"] == {"file_name": "leads.csv", "target": "converted"}
        assert second["capability"] == "check_python_syntax"
        assert second["arguments"] == {"source": "y = 2"}
        assert result["dependency_evidence"][0]["marker"].strip() == "and then"
    else:
        assert first["capability"] == "clean_dataset"
        assert first["arguments"] == {"file_name": "orders.csv", "output_name": "cleaned_orders.csv"}
        assert first["permission"] == "write" and first["approval_required"] is True
        assert second["capability"] == "train_classifier"
        if case == "shared":
            assert second["arguments"] == {"file_name": "cleaned_orders.csv", "target": "purchased"}
            edge, = result["dependency_evidence"]
            assert edge["kind"] == "artifact_identity" and edge["identifier"] == "cleaned_orders.csv"
        else:
            assert second["arguments"] == {"file_name": "leads.csv", "target": "converted"}
            assert result["dependency_evidence"] == []
