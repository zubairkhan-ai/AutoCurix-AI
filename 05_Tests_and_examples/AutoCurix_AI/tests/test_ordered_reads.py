"""Real planning + coordination with controlled JSON responses. No live model."""
from collections import Counter
import json
from pathlib import Path

import pytest

from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.coordination_demo import build_coordinator
from phoenix.decomposition import DecompositionEngine
from phoenix.dependencies import DependencyEngine
from phoenix.domain_adapters import build_registry, register_software_probe
from phoenix.execution import ExecutionApproval
from phoenix.llm import OllamaClient
from phoenix.ordered_reads import ordered_reads
from phoenix.plan_validation import PlanValidator
from phoenix.staged_understanding import StagedTaskInterpreter
from phoenix.validation_demo import validate_request


LEFT = "Train a classifier on leads.csv with target converted"
RIGHT = "check Python syntax of y = 2."
NAMES = ["train_classifier", "check_python_syntax"]
META = "Is there any enum provided for this CAPABILITY?"


class Model:
    """A noisy extractor can mistake a number from a different operation for a seed."""
    def __init__(self, left=LEFT, right=RIGHT, code="y = 2", question=None, corrupt=None):
        self.left = left
        self.right = right
        self.code = code
        self.question = question
        self.corrupt = corrupt
        self.counts = Counter()
        self.fields = []

    def generate(self, prompt, schema):
        props = schema["properties"]
        if "tasks" in props:
            pytest.fail("Explicitly aligned commands do not need a model to rewrite the spans")
        body, data = prompt.rsplit("\nREQUEST JSON:\n", 1)
        request = json.loads(data)
        if "names" in props:
            names = [n for n, clause in zip(NAMES, [self.left, self.right]) if clause in request]
            return json.dumps({"names": names[::-1]})
        name = json.JSONDecoder().raw_decode(body.split("\nCAPABILITY:\n")[-1])[0]["name"]
        self.counts[name] += 1
        fields = props["arguments"]["properties"]
        self.fields.append((name, request, fields))
        questions = []
        if name == NAMES[0]:
            args = {"file_name": "leads.csv", "target": "converted"}
            if "2" in fields["seed"].get("enum", []):
                args["seed"] = "2"
            if self.corrupt == "foreign":
                args["seed"] = "2"
            if self.corrupt == "disagree" and self.counts[name] == 2:
                args["target"] = "classifier"
            if self.corrupt == "missing":
                args.pop("file_name")
        else:
            args = {"source": self.code}
            if self.question:
                questions.append(self.question)
        return json.dumps({"arguments": args, "constraints": [], "questions": questions})


def preview(config, monkeypatch, model, connector=" and then "):
    monkeypatch.setattr(OllamaClient, "generate", lambda self, prompt, schema: model.generate(prompt, schema))
    return validate_request(model.left + connector + model.right, config=config)


@pytest.mark.parametrize("present", [True, False], ids=["cross_domain", "missing_input"])
def test_ordered_request_through_the_coordinator(tmp_path, monkeypatch, present):
    config = Config(tmp_path)
    config.initialize()
    if present:
        example = Path(__file__).resolve().parents[1] / "examples" / "customers.csv"
        (tmp_path / "datasets" / "leads.csv").write_bytes(
            example.read_bytes().replace(b"purchased", b"converted", 1))
    model = Model()
    report = preview(config, monkeypatch, model)
    assert report["status"] == "review_required" and not report["execution_authorized"], report
    plan = report["plan"]
    assert model.counts == {n: 2 for n in NAMES}
    assert [t["source"] for t in plan["tasks"]] == [LEFT, "and then " + RIGHT]
    assert [s["arguments"] for s in plan["steps"]] == [
        {"file_name": "leads.csv", "target": "converted"}, {"source": "y = 2"}]
    assert plan["steps"][1]["depends_on"] == ["task_1:train_classifier"]
    for name, text, fields in model.fields:
        if name == NAMES[0]:
            assert text == LEFT and fields["seed"]["enum"] == [""]
            assert "y = 2" not in fields["model"]["enum"]
        else:
            assert text == RIGHT and "leads.csv" not in fields["source"]["enum"]
    assert not list((tmp_path / "logs").iterdir())
    agent = build_coordinator(config)
    objective = LEFT + " and then " + RIGHT
    digest = report["plan_sha256"]
    denied = agent.execute(plan, objective=objective, approval=ExecutionApproval(digest))
    assert denied["reason"] == "dependency_review_required" and denied["budget"]["calls_used"] == 0
    result = agent.execute(plan, objective=objective, approval=ExecutionApproval(digest, (), True))
    if present:
        assert result["verified"] is True and result["route"] == "complete"
        assert all(s["verification"]["status"] == "passed" for s in result["steps"])
    else:
        assert result["status"] == "failed" and result["route"] == "request_dataset"
        assert result["steps"][1]["status"] == "skipped" and result["budget"]["calls_used"] == 1


@pytest.mark.parametrize("connector", [" and then ", ", then ", " THEN ", "  and   then  "])
@pytest.mark.parametrize("label", [" with seed 37", " and seed 37"])
def test_explicit_seed_and_code_are_separate(tmp_path, monkeypatch, connector, label):
    model = Model(left=LEFT + label, right="check Python syntax of seed = 91.", code="seed = 91")
    r = preview(Config(tmp_path), monkeypatch, model, connector)
    assert r["status"] == "review_required", r
    train, syntax = r["plan"]["steps"]
    assert train["arguments"]["seed"] == 37 and syntax["arguments"]["source"] == "seed = 91"
    assert syntax["depends_on"] == [train["id"]]
    assert r["plan"]["tasks"][1]["source"] == connector.lstrip() + model.right


def test_repeated_schema_question_only_with_matching_typed_evidence(tmp_path, monkeypatch):
    r = preview(Config(tmp_path), monkeypatch, Model(question=META))
    assert r["status"] == "review_required", r
    assert r["execution_authorized"] is False


@pytest.mark.parametrize("model,reason", [
    (Model(corrupt="foreign"), "baseline_blocked"),
    (Model(corrupt="disagree"), "baseline_evidence_changed"),
    (Model(corrupt="missing"), "unresolved_task"),
    (Model(question="Which version should I use?"), "unresolved_task"),
    (Model(question=META, corrupt="disagree"), "baseline_ambiguity"),
])
def test_ambiguity_conflicts_and_out_of_scope_values_stay_blocked(tmp_path, monkeypatch, model, reason):
    report = preview(Config(tmp_path), monkeypatch, model)
    assert report["reason"] == "upstream_blocked" and report["detail"]["upstream_reason"] == reason, report
    assert report["plan"] is None and report["execution_authorized"] is False
    assert not list(tmp_path.iterdir())
    if model.corrupt == "foreign":
        assert report["detail"]["stage"] == "extraction:train_classifier"
        assert report["detail"]["validation_reason"] == "Ungrounded entity: seed"
    if reason == "baseline_evidence_changed":
        assert report["detail"]["argument_differences"] == {"train_classifier": ["target"]}
    if reason == "unresolved_task":
        assert report["detail"]["question_count"] == 1
        assert report["detail"]["task_id"] in ("task_1", "task_2")
    assert "leads.csv" not in json.dumps(report) and "Which version" not in json.dumps(report)


@pytest.mark.parametrize("text,names", [
    (LEFT + " and " + RIGHT, NAMES),
    (LEFT + " and then " + RIGHT + " then list datasets", NAMES),
    (LEFT + " and then " + RIGHT, NAMES[:1]),
    (LEFT + " and then " + RIGHT, [NAMES[0], "list_datasets"]),
    (LEFT + " and then never " + RIGHT, NAMES),
    (LEFT + " and then " + RIGHT + " without executing code", NAMES),
    (LEFT + " and then " + LEFT, [NAMES[0], NAMES[0]]),
    ('Check Python syntax of print("a and then train a classifier")', NAMES),
    ("Clean dataset a.csv and save as b.csv then " + LEFT, ["clean_dataset", NAMES[0]]),
    ("Clean dataset a.csv then " + RIGHT, ["clean_dataset", NAMES[1]]),
    ("Train a classifier if ready then " + RIGHT, NAMES),
    (LEFT + " or stop then " + RIGHT, NAMES),
])
def test_outside_proven_case_uses_existing_path(tmp_path, text, names):
    registry = build_registry(Config(tmp_path))
    register_software_probe(registry)
    assert ordered_reads(text, registry.discover(), names) == ()


def test_future_domains_and_reversed_selection_order():
    registry = CapabilityRegistry()
    parts = ["Scan a document draft", "count tokens 43"]
    names = ["scan_document", "count_tokens"]
    args = [{"title": "draft"}, {"count": "43"}]
    for name, domain, field in zip(names, ["editorial", "research"], ["title", "count"]):
        registry.register(Capability(name, domain, name.replace("_", " "),
                          {field: Argument("string" if field == "title" else "integer", True)}),
                          lambda _: pytest.fail("preview invoked a tool"))

    class OtherModel:
        def generate(self, prompt, schema):
            body, data = prompt.rsplit("\nREQUEST JSON:\n", 1)
            text = json.loads(data)
            if "names" in schema["properties"]:
                return json.dumps({"names": [n for n, p in zip(names, parts) if p in text][::-1]})
            index = parts.index(text)
            opts = schema["properties"]["arguments"]["properties"]
            assert ("43" in json.dumps(opts)) == bool(index)
            return json.dumps({"arguments": args[index], "questions": [], "constraints": []})

    model = OtherModel()
    objective = " then ".join(parts)
    engine = DecompositionEngine(registry, StagedTaskInterpreter(registry, model), model)
    plan = DependencyEngine(engine, registry=registry).preview(objective)
    report = PlanValidator(registry).validate(plan, objective=objective)
    assert report["status"] == "review_required", report
    assert [s["arguments"] for s in plan["steps"]] == [{"title": "draft"}, {"count": 43}]


def test_block_diagnostics_reject_free_text_and_unregistered_fields(tmp_path):
    validator = PlanValidator(build_registry(Config(tmp_path)))
    report = validator.validate({"status": "blocked", "reason": "unresolved_task",
            "execution_authorized": False, "detail": {"stage": "extraction:private",
            "validation_reason": "secret raw response", "task_id": "private",
            "questions": ["secret request"], "argument_differences": {
                "train_classifier": ["seed", "secret"], "private": ["secret"]}}},
            objective="Inspect a sample")
    assert report["detail"] == {"upstream_reason": "unresolved_task", "question_count": 1,
                                "argument_differences": {"train_classifier": ["seed"]}}
    assert report["plan"] is None
