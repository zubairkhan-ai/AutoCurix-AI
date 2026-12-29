"""The v1 dependency preview is untrusted. No handler may run during validation."""
from copy import deepcopy
import json

import pytest

from phoenix.capabilities import Argument, Capability, CapabilityRegistry
from phoenix.config import Config
from phoenix.dependencies import infer_dependencies
from phoenix.domain_adapters import build_registry, artifact_dependency_roles, register_software_probe
from phoenix.planning import PlanningEngine
from phoenix.plan_validation import PlanValidator
from phoenix.validation_adapters import data_science_policy
from phoenix import validation_demo


@pytest.fixture
def registry():
    r = CapabilityRegistry()

    def forbidden(_):
        pytest.fail("a planning preview called a capability")

    for name, domain, permission, args in [
        ("measure", "research", "read", {"count": Argument("integer", True, minimum=1, maximum=20),
                                         "unit": Argument("string", choices=("ms", "s"))}),
        ("publish", "business", "write", {"title": Argument("string", True)}),
        ("send", "business", "network", {"topic": Argument("string", True)}),
        ("compile", "software", "execute", {"source": Argument("string", True)}),
        ("inspect", "research", "read", {"values": Argument("array"), "active": Argument("boolean"),
                                         "meta": Argument("object"), "score": Argument("number")}),
        ("create", "research", "write", {"dest": Argument("string", True)}),
        ("read", "software", "read", {"src": Argument("string", True)}),
    ]:
        r.register(Capability(name, domain, name, args, permission), forbidden)
    return r


ROLES = {"create": (("produce", "dest", "documents"),),
         "read": (("consume", "src", "documents"),)}


def make(registry, *parts, roles=None, constraints=()):
    """Use production contract typing, fingerprints and dependency inference."""
    tasks, steps = [], []
    catalog = {c["name"]: c for c in registry.discover()}
    for n, (name, source, entities) in enumerate(parts, 1):
        tid = f"task_{n}"
        c = catalog[name]
        item = {"name": name, "entities": entities, "permission": c["permission"],
                "domain": c["domain"], "missing_arguments": []}
        plan = PlanningEngine(registry).plan({"status": "understood", "objective": source,
            "constraints": [], "questions": [], "domains": [c["domain"]], "capabilities": [item]})
        assert plan["status"] == "planned", plan
        steps.append({**plan["steps"][0], "task_id": tid, "id": tid + ":" + name})
        tasks.append({"id": tid, "source": source, "status": "planned"})
    return infer_dependencies({"schema_version": 1, "status": "planned", "execution_authorized": False,
        "objective": " ".join(t["source"] for t in tasks), "tasks": tasks, "steps": steps,
        "constraints": list(constraints), "constraint_review_required": bool(constraints)},
        catalog=catalog, roles=roles)


MEASURE = ("measure", "Measure 17 ms", {"count": "17", "unit": "ms"})
PUBLISH = ("publish", "and then publish summary", {"title": "summary"})


def check(registry, plan, reason=None, **options):
    saved = deepcopy(plan)
    report = PlanValidator(registry, **options).validate(plan, objective=plan["objective"])
    assert report["execution_authorized"] is False
    assert plan == saved
    if reason:
        assert report["status"] == "blocked" and report["plan"] is None, report
        assert report["reason"] == reason, report
    else:
        assert report["plan"] == plan, report
    return report


def test_read_only_snapshot_and_revalidation(registry):
    p = make(registry, MEASURE)
    r = check(registry, p)
    assert r["status"] == "valid" and r["reviews"] == []
    reordered = dict(reversed(list(p.items())))
    assert check(registry, reordered)["plan_sha256"] == r["plan_sha256"]
    p["steps"][0]["arguments"].pop("unit")
    assert r["plan"]["steps"][0]["arguments"]["unit"] == "ms"
    changed = PlanValidator(registry).validate(p, objective=p["objective"], expected_sha256=r["plan_sha256"])
    assert changed["reason"] == "plan_changed"
    assert PlanValidator(registry).validate(p, objective="Another request")["reason"] == "objective_mismatch"


@pytest.mark.parametrize("name,key", [("publish", "title"), ("compile", "source"), ("send", "topic")])
def test_sensitive_actions_require_review(registry, name, key):
    p = make(registry, (name, name + " memo", {key: "memo"}))
    result = check(registry, p)
    assert result["status"] == "review_required"
    assert result["reviews"] == [{"code": "approval_required", "step_id": "task_1:" + name,
                                  "permission": p["steps"][0]["permission"]}]
    p["steps"][0]["approval_required"] = False
    check(registry, p, "approval_mismatch")


@pytest.mark.parametrize("key,value,reason", [
    ("schema_version", True, "invalid_schema_version"),
    ("schema_version", 2, "invalid_schema_version"),
    ("execution_authorized", 0, "authorization_violation"),
    ("execution_authorized", True, "authorization_violation"),
    ("constraints", ["unrequested"], "invalid_constraints"),
    ("constraint_review_required", 0, "invalid_review_flags"),
    ("dependency_review_required", False, "invalid_review_flags"),
    ("tasks", [], "invalid_tasks"), ("steps", [], "invalid_steps"),
    ("status", "understood", "invalid_status"), ("override", True, "invalid_plan_fields"),
    ("dependency_evidence", [], "evidence_mismatch"),
    ("unresolved_dependency_boundaries", [["task_1", "task_2"]], "evidence_mismatch"),
    ("clarification_evidence", {"kind": "skip"}, "invalid_clarification_evidence"),
])
def test_plan_tampering(registry, key, value, reason):
    p = make(registry, MEASURE, PUBLISH)
    p[key] = value
    check(registry, p, reason)


@pytest.mark.parametrize("key,value,reason", [
    ("id", "forged", "invalid_step_id"), ("capability", "guess", "unknown_capability"),
    ("task_id", "task_99", "unknown_task"), ("domain", "business", "metadata_mismatch"),
    ("permission", "network", "metadata_mismatch"), ("approval_required", 0, "approval_mismatch"),
    ("contract_hash", "0"*64, "contract_changed"), ("contract_version", True, "contract_changed"),
    ("contract_version", 2, "contract_changed"), ("handler", "fake", "invalid_step_fields"),
    ("arguments", [], "invalid_arguments"), ("arguments", {}, "missing_argument"),
    ("arguments", {"count": 17, "other": True}, "unknown_argument"),
    ("arguments", {"count": "17"}, "invalid_argument"),
    ("arguments", {"count": True}, "invalid_argument"),
    ("arguments", {"count": 23}, "invalid_argument"),
    ("arguments", {"count": 17, "unit": "kg"}, "invalid_argument"),
    ("arguments", {"count": 7}, "ungrounded_argument"),
    ("depends_on", ["task_3:ghost"], "unknown_dependency"),
    ("depends_on", ["task_1:measure"], "self_dependency"),
    ("depends_on", ["task_2:publish"] * 2, "invalid_dependencies"),
    ("depends_on", ["task_2:publish"], "dependency_cycle"),
])
def test_step_tampering(registry, key, value, reason):
    p = make(registry, MEASURE, PUBLISH)
    p["steps"][0][key] = value
    check(registry, p, reason)


def test_reordered_tasks_and_missing_coverage(registry):
    p = make(registry, MEASURE, PUBLISH)
    p["tasks"][0]["source"] = "Measure 17"
    check(registry, p, "source_mismatch")
    p = make(registry, MEASURE, PUBLISH)
    p["tasks"][-1]["source"] = "and then publish"
    check(registry, p, "incomplete_objective")
    p = make(registry, MEASURE, PUBLISH)
    p["steps"].pop()
    p["dependency_review_required"] = False
    check(registry, p, "invalid_task_coverage")


def test_argument_must_come_from_own_task(registry):
    p = make(registry, MEASURE, PUBLISH)
    p["steps"][1]["arguments"]["title"] = "ms"
    check(registry, p, "ungrounded_argument")


def test_unsupported_action(registry):
    p = make(registry, ("measure", "Publish 17", {"count": "17"}))
    check(registry, p, "unsupported_action")


def test_explicit_sequence_and_reverse_marker(registry):
    p = make(registry, MEASURE, PUBLISH)
    result = check(registry, p)
    assert [r["code"] for r in result["reviews"]] == ["approval_required", "dependency_review"]
    p["steps"].reverse()
    check(registry, p, "dependency_order")
    p = make(registry, MEASURE, ("publish", "after publish note", {"title": "note"}))
    assert p["steps"][0]["task_id"] == "task_2"
    check(registry, p)


def test_removed_and_fabricated_edges(registry):
    p = make(registry, MEASURE, PUBLISH)
    p["steps"][1]["depends_on"] = []
    p["dependency_evidence"] = []
    check(registry, p, "dependency_mismatch")
    p = make(registry, MEASURE, ("publish", "and publish note", {"title": "note"}))
    assert {"code": "unresolved_order"} in check(registry, p)["reviews"]
    p["steps"][1]["depends_on"] = ["task_1:measure"]
    check(registry, p, "dependency_mismatch")


def test_implicit_constraints_still_require_review(registry):
    part = ("measure", "Measure 17 without publishing", {"count": "17"})
    for constraints in (["without publishing"], []):
        p = make(registry, part, constraints=constraints)
        assert check(registry, p)["reviews"] == [{"code": "constraint_review"}]


def test_structured_values_and_scientific_notation(registry):
    p = make(registry, ("inspect", 'Inspect [1, 2] {"x": true} false 1e-3',
                        {"values": "[1, 2]", "meta": '{"x": true}', "active": "false", "score": "1e-3"}))
    assert check(registry, p)["status"] == "valid"
    p["steps"][0]["arguments"]["meta"]["x"] = 1
    check(registry, p, "ungrounded_argument")


@pytest.mark.parametrize("invalid", [None, [], {"bad": float("inf")}, {"bad": float("nan")},
                                      {1: "not string"}, {"x": (1, 2)}, {"x": "x" * 2_000_001}])
def test_malformed_data_fails_closed(registry, invalid):
    result = PlanValidator(registry).validate(invalid, objective="test")
    assert result["status"] == "blocked" and not result["execution_authorized"]
    json.dumps(result, allow_nan=False)


def test_recursive_object_rejected(registry):
    obj = {}
    obj["cycle"] = obj
    assert PlanValidator(registry).validate(obj, objective="test")["status"] == "blocked"


def test_distinct_adapter_and_forged_resource_evidence(registry):
    create = ("create", "Create doc.txt", {"dest": "doc.txt"})
    consume = ("read", "and read doc.txt", {"src": "doc.txt"})
    p = make(registry, create, consume, roles=ROLES)
    assert check(registry, p, roles=ROLES)["status"] == "review_required"
    p["dependency_evidence"][0]["identifier"] = "other.txt"
    check(registry, p, "evidence_mismatch", roles=ROLES)
    p = make(registry, create, create, consume, roles=ROLES)
    check(registry, p, "ambiguous_artifact", roles=ROLES)
    p = make(registry, create, create, roles=ROLES)
    check(registry, p, "duplicate_output", roles=ROLES)


@pytest.fixture
def ds(tmp_path):
    return build_registry(Config(tmp_path))


@pytest.mark.parametrize("filename", ["../x.csv", "D:\\x.csv", "unsafe.exe", "COM1.csv"])
def test_unsafe_filenames(ds, filename):
    p = make(ds, ("profile_dataset", "Profile dataset " + filename, {"file_name": filename}))
    check(ds, p, "invalid_input_filename", policies={"data_science": data_science_policy})


def test_own_output_and_swapped_binding(ds):
    def cleaning(a, b):
        return make(ds, ("clean_dataset", f"Clean dataset {a} and save as {b}",
                         {"file_name": a, "output_name": b}), roles=artifact_dependency_roles())
    p = cleaning("raw.csv", "raw.csv")
    check(ds, p, "input_output_collision", roles=artifact_dependency_roles())
    p = cleaning("raw.csv", "out.csv")
    p["steps"][0]["arguments"] = {"file_name": "out.csv", "output_name": "raw.csv"}
    check(ds, p, "output_binding_mismatch", roles=artifact_dependency_roles(), policies={"data_science": data_science_policy})


def test_explicit_labels_and_invalid_optional_choice(ds):
    p = make(ds, ("train_classifier", "Train a classifier on raw.csv with target churn and seed 17.",
                  {"file_name": "raw.csv", "target": "churn", "seed": "17"}))
    check(ds, p)
    args = p["steps"][0]["arguments"]
    args["model"] = "classifier"
    check(ds, p, "unsupported_option")
    del args["model"], args["seed"]
    check(ds, p, "explicit_argument_mismatch")


def test_live_path_with_simulated_responses_and_no_handler(monkeypatch, tmp_path, capsys):
    responses = iter([{"names": ["list_datasets"]},
                      {"arguments": {}, "constraints": [], "questions": []},
                      {"tasks": ["List available dataset files."]}])
    monkeypatch.setattr(validation_demo.OllamaClient, "generate", lambda *a: json.dumps(next(responses)))
    monkeypatch.setattr(CapabilityRegistry, "invoke", lambda *a: pytest.fail("executed"))
    assert validation_demo.main(["List available dataset files."]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "valid" and result["execution_authorized"] is False


def test_no_live_client_on_file_path(ds, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(validation_demo, "OllamaClient", lambda *a: pytest.fail("model called"))
    register_software_probe(ds)
    p = make(ds, ("check_python_syntax", "Check Python syntax of z = 6", {"source": "z = 6"}),
             roles=artifact_dependency_roles())
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(p), encoding="utf-8-sig")
    assert validation_demo.main([p["objective"], "--plan-file", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "valid"
    path.write_text('{"status":"planned", "status":"blocked"}')
    assert validation_demo.main(["test", "--plan-file", str(path)]) == 1
    assert json.loads(capsys.readouterr().out)["reason"] == "invalid_plan_json"


def test_blocked_input_never_becomes_a_plan(registry):
    report = PlanValidator(registry).validate({"execution_authorized": False, "status": "blocked",
        "reason": "baseline_blocked", "steps": []}, objective="unavailable")
    assert report["reason"] == "upstream_blocked"
    assert report["detail"]["upstream_reason"] == "baseline_blocked"
    assert report["plan"] is None


def test_deny_directly_negated_operation(registry):
    p = make(registry, ("publish", "Do not publish draft", {"title": "draft"}))
    check(registry, p, "negated_action")


def test_same_verb_wrong_capability(ds):
    p = make(ds, ("train_regressor", "Train a classifier on raw.csv with target churn",
                  {"file_name": "raw.csv", "target": "churn"}))
    check(ds, p, "action_mismatch")


def test_duplicate_step_ids(registry):
    p = make(registry, MEASURE, PUBLISH)
    p["steps"].append(deepcopy(p["steps"][0]))
    check(registry, p, "invalid_step_id")


def test_omitted_artifact_metadata(registry):
    p = make(registry, MEASURE, roles=ROLES)
    del p["ambiguous_artifact_dependencies"]
    check(registry, p, "artifact_metadata_mismatch", roles=ROLES)


def test_unavailable_policy_never_passes(registry):
    def bad_policy(name, args, text):
        args.clear()
        raise RuntimeError("private data")

    r = check(registry, make(registry, MEASURE), "policy_error", policies={"research": bad_policy})
    assert "private data" not in json.dumps(r)


def test_shared_artifact_with_optional_model_recovery(tmp_path, monkeypatch):
    # Real staged interpretation, planner, input repair and dependency inference.
    # The only simulated boundary is the JSON returned by the model.
    parts = ["Clean dataset raw.csv and save as output.csv",
             "and train a classifier on output.csv with target retained."]
    names = ["clean_dataset", "train_classifier"]
    clean = {"file_name": "raw.csv", "output_name": "output.csv"}
    train = {"file_name": "output.csv", "target": "retained"}
    def extract(args):
        return {"arguments": args, "questions": [], "constraints": []}
    replies = iter([{"names": names}, {"names": names}, extract(clean),
                    extract({**train, "model": "classifier"}), {"tasks": parts},
                    {"names": names[:1]}, extract(clean), {"names": names[1:]}, extract(train)])
    monkeypatch.setattr(validation_demo.OllamaClient, "generate", lambda *a: json.dumps(next(replies)))
    monkeypatch.setattr(CapabilityRegistry, "invoke", lambda *a: pytest.fail("executed"))
    result = validation_demo.validate_request(" ".join(parts), config=Config(tmp_path))
    assert result["status"] == "review_required", result
    assert not list(tmp_path.iterdir())
    assert {r["code"] for r in result["reviews"]} == {"approval_required", "dependency_review"}
    plan = result["plan"]
    assert plan["clarification_evidence"]["kind"] == "unrequested_optional_selector"
    assert plan["steps"][1]["arguments"] == train
    assert plan["steps"][1]["depends_on"] == [plan["steps"][0]["id"]]
    plan["clarification_evidence"]["corrected_fields"]["train_classifier"] = ["target"]
    check(build_registry(Config(tmp_path)), plan, "invalid_clarification_evidence",
          roles=artifact_dependency_roles())


def test_unsupported_request_preserves_upstream_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(validation_demo.OllamaClient, "generate", lambda *a: '{"names":[]}')
    result = validation_demo.validate_request("Reserve a cabin.", config=Config(tmp_path))
    assert result["status"] == "blocked" and result["detail"]["upstream_status"] == "unsupported"


def test_irrelevant_code_remains_literal(tmp_path):
    registry = build_registry(Config(tmp_path))
    register_software_probe(registry)
    source = "print('do not execute')"
    p = make(registry, ("check_python_syntax", "Check Python syntax of " + source, {"source": source}))
    assert check(registry, p)["status"] == "review_required"


def test_example_field_mutations(ds):
    """Change one field at a time in the shipped preview, including nested metadata."""
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "examples" / "validation_preview.json"
    original = json.loads(path.read_text(encoding="utf-8"))
    validator = PlanValidator(ds, roles=artifact_dependency_roles(),
                              policies={"data_science": data_science_policy})
    objective = original["objective"]
    assert validator.validate(original, objective=objective)["status"] == "review_required"

    def paths(obj, prefix=()):
        if isinstance(obj, (dict, list)):
            for key, value in (obj.items() if isinstance(obj, dict) else enumerate(obj)):
                yield prefix + (key,)
                yield from paths(value, prefix + (key,))

    for keys in paths(original):
        for replacement in (None, False, True, 0, 1, 1.0, [], {}, "", "forged", ["x"], {"x": "bad"}):
            modified = deepcopy(original)
            node = modified
            for key in keys[:-1]:
                node = node[key]
            if json.dumps(node[keys[-1]]) == json.dumps(replacement):
                continue
            node[keys[-1]] = replacement
            result = validator.validate(modified, objective=objective)
            assert result["status"] == "blocked", (keys, replacement)
            assert result["plan"] is None and result["execution_authorized"] is False
