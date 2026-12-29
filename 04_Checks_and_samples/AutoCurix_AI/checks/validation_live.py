"""Opt-in end-to-end acceptance with the project's existing local model."""
import os

import pytest

from phoenix.config import Config
from phoenix.validation_demo import validate_request


@pytest.mark.parametrize("case", ["read", "shared", "ordered", "unrelated", "unsupported"])
def test_live_validation(case):
    assert os.getenv("PHOENIX_LIVE_TEST") == "1", "Enable PHOENIX_LIVE_TEST=1 first"
    config = Config.from_env()
    assert config.model == "qwen2.5:3b"
    clean = "Clean dataset orders.csv and save as cleaned_orders.csv"
    requests = {
        "read": "List available dataset files.",
        "shared": clean + " and train a classifier on cleaned_orders.csv with target purchased.",
        "ordered": "Train a classifier on leads.csv with target converted and then check Python syntax of y = 2.",
        "unrelated": clean + " and train a classifier on leads.csv with target converted.",
        "unsupported": "Book a flight to Tokyo.",
    }
    result = validate_request(requests[case], config=config)
    assert result["execution_authorized"] is False
    if case == "unsupported":
        assert result["status"] == "blocked" and result["plan"] is None, result
        assert result["reason"] == "upstream_blocked" and result["detail"]["upstream_status"] == "unsupported", result
        return
    assert result["status"] == ("valid" if case == "read" else "review_required"), (
        f"preview={result['status']} reason={result.get('reason')} detail={result.get('detail')}"
    )
    plan = result["plan"]
    assert plan["objective"] == requests[case] and plan["execution_authorized"] is False
    assert len(result["plan_sha256"]) == 64
    if case == "read":
        step, = plan["steps"]
        assert step["capability"] == "list_datasets" and step["arguments"] == {}
        assert result["reviews"] == []
        return
    first, second = plan["steps"]
    codes = {r["code"] for r in result["reviews"]}
    assert "dependency_review" in codes
    assert not first["depends_on"]
    assert second["depends_on"] == ([] if case == "unrelated" else [first["id"]])
    assert ("unresolved_order" in codes) == (case == "unrelated")
    if case == "ordered":
        assert first["capability"] == "train_classifier"
        assert first["arguments"] == {"file_name": "leads.csv", "target": "converted"}
        assert second["capability"] == "check_python_syntax"
        assert second["arguments"] == {"source": "y = 2"}
        assert "approval_required" not in codes
    else:
        assert first["capability"] == "clean_dataset"
        assert first["arguments"] == {"file_name": "orders.csv", "output_name": "cleaned_orders.csv"}
        assert {"code": "approval_required", "step_id": first["id"], "permission": "write"} in result["reviews"]
        assert second["capability"] == "train_classifier"
        assert second["arguments"] == (
            {"file_name": "cleaned_orders.csv", "target": "purchased"} if case == "shared"
            else {"file_name": "leads.csv", "target": "converted"})
