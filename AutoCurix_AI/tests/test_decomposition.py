import json
import pytest
from phoenix.capabilities import CapabilityRegistry, Capability, Argument
from phoenix.decomposition import DecompositionEngine
from phoenix.llm import LLMError

class Model:
    def __init__(self, spans): self.spans=spans
    def generate(self, prompt, schema):
        if self.spans is None: raise LLMError("offline")
        return json.dumps({"tasks":self.spans})

class Interpreter:
    def understand(self, text):
        items=[]
        for name,domain,value in [("measure","research","17"),("publish","business","report")]:
            if name in text:
                items.append({"name":name,"domain":domain,"permission":"read" if name=="measure" else "write",
                              "entities":{"value":value},"missing_arguments":[]})
        return {"status":"understood" if items else "unsupported","objective":text,
                "questions":[],"constraints":[],"domains":sorted({x["domain"] for x in items}),"capabilities":items}

def engine(spans):
    r=CapabilityRegistry()
    def forbidden(args): raise AssertionError("must not execute")
    r.register(Capability("measure","research","Measure",{"value":Argument("integer",True)}),forbidden)
    r.register(Capability("publish","business","Publish",{"value":Argument("string",True)},"write"),forbidden)
    return DecompositionEngine(r,Interpreter(),Model(spans))

OBJECTIVE="measure 17 and publish report"

def test_cross_domain():
    result=engine(["measure 17","and publish report"]).preview(OBJECTIVE)
    assert result["status"]=="planned"
    assert [s["id"] for s in result["steps"]]==["task_1:measure","task_2:publish"]
    assert result["steps"][0]["arguments"]=={"value":17}
    assert result["steps"][1]["approval_required"]
    assert result["dependency_review_required"] and not result["execution_authorized"]

def test_single_span():
    assert engine([OBJECTIVE]).preview(OBJECTIVE)["status"]=="planned"

@pytest.mark.parametrize("spans",[None,[],["measure 17"],["publish report","measure 17"],["measure 18 and publish report"],["measure 17","and","publish report"],["measure","17 and publish report"]])
def test_invalid_or_unresolved(spans):
    result=engine(spans).preview(OBJECTIVE)
    assert result["status"]=="blocked" and result["steps"]==[]
    assert not result["execution_authorized"]

def test_unsupported_baseline():
    assert engine(["unknown"]).preview("unknown")["reason"]=="baseline_blocked"

def test_repeated_capability_ids():
    result=engine(["measure 17","and measure 17"]).preview("measure 17 and measure 17")
    assert result["status"]=="planned"
    assert len({s["id"] for s in result["steps"]})==2

def test_omitted_connector_restored():
    result=engine(["measure 17","publish report"]).preview(OBJECTIVE)
    assert result["status"]=="planned"
    assert result["tasks"][1]["source"]=="and publish report"
    assert not result["execution_authorized"]

@pytest.mark.parametrize("question,expected",[
    ("Provide value for publish.","planned"),
    ("Which report should be published?","blocked"),
])
def test_split_recovers_only_canonical_missing_field(question,expected):
    e=engine(["measure 17","publish report"])
    base=e.interpreter.understand
    def understand(text):
        result=base(text)
        if text==OBJECTIVE:
            result["status"]="clarification_required"
            result["questions"]=[question]
            result["capabilities"][1]["entities"]={}
            result["capabilities"][1]["missing_arguments"]=["value"]
        return result
    e.interpreter.understand=understand
    result=e.preview(OBJECTIVE)
    assert result["status"]==expected
    assert not result["execution_authorized"]
    if expected=="planned":
        assert result["steps"][1]["approval_required"]
    else:
        assert result["steps"]==[]

def test_missing_nonconnector_still_rejected():
    assert engine(["measure 17","publish report"]).preview("measure 17 and never publish report")["status"]=="blocked"

def test_live_style_capitalization_and_period():
    result=engine(["measure 17","Publish report"]).preview(OBJECTIVE+".")
    assert result["status"]=="planned"
    assert result["tasks"][1]["source"]=="and publish report."
    assert not result["execution_authorized"]

@pytest.mark.parametrize("spans",[
    ["measure 17","Publish Report"],
    ["measure 17","Publish report!"],
    ["measure 17","Publish report"],
])
def test_normalization_does_not_hide_changed_content(spans):
    assert engine(spans).preview(OBJECTIVE+" extra.")["status"]=="blocked"

def test_case_sensitive_argument_not_normalized():
    assert engine(["measure 17","publish Report"]).preview(OBJECTIVE)["status"]=="blocked"


@pytest.mark.parametrize("question,expected", [
    ("What documents are available?", "planned"),
    ("What reports are available?", "blocked"),
    ("Which documents should be listed?", "blocked"),
])
def test_argument_free_output_question(question, expected):
    objective = "List available documents and measure 17."
    e = engine(["List available documents", "measure 17"])
    e.planner.registry.register(Capability("list_documents","research","List documents",{}),
                                lambda args: pytest.fail("must not execute"))
    base = e.interpreter.understand
    def understand(text):
        result = base(text)
        if "List available documents" in text:
            result["capabilities"].insert(0, {"name":"list_documents","domain":"research",
                "permission":"read","entities":{},"missing_arguments":[]})
            result["domains"] = ["research"]
            result["status"] = "understood"
        if text == objective:
            result["status"] = "clarification_required"
            result["questions"] = [question]
        return result
    e.interpreter.understand = understand
    result = e.preview(objective)
    assert result["status"] == expected, result
    assert not result["execution_authorized"]
    if expected == "planned":
        assert len(result["steps"]) == 2
    else:
        assert result["steps"] == []


@pytest.mark.parametrize("second", ["publish report", "Publish report", "then publish report", "and then publish report"])
def test_compound_ordering_connector(second):
    from phoenix.dependencies import DependencyEngine
    result = DependencyEngine(engine(["measure 17", second])).preview("measure 17 and then publish report")
    assert result["status"] == "planned", result
    assert result["tasks"][1]["source"] == "and then publish report"
    assert result["steps"][1]["depends_on"] == ["task_1:measure"]
    assert not result["execution_authorized"]

@pytest.mark.parametrize("objective", ["measure 17 and then never publish report", "measure 17 and then publish Report"])
def test_compound_connector_cannot_hide_changes(objective):
    assert engine(["measure 17", "publish report"]).preview(objective)["status"] == "blocked"


@pytest.mark.parametrize("failure", ["invalid_llm_response", "llm_unavailable"])
@pytest.mark.parametrize("where", ["baseline", "task"])
def test_transient_interpretation_retry(failure, where):
    e=engine(["measure 17","and publish report"])
    base=e.interpreter.understand
    calls=[]
    target=OBJECTIVE if where=="baseline" else "and publish report"
    def understand(text):
        calls.append(text)
        if text==target and calls.count(text)==1:
            return {"status":failure}
        return base(text)
    e.interpreter.understand=understand
    result=e.preview(OBJECTIVE)
    assert result["status"]=="planned", result
    assert calls.count(target)==2
    assert result["steps"][1]["approval_required"]
    assert not result["execution_authorized"]

def test_persistent_invalid_response_bounded():
    e=engine([OBJECTIVE])
    calls=[]
    def understand(text):
        calls.append(text)
        return {"status":"invalid_llm_response"}
    e.interpreter.understand=understand
    result=e.preview(OBJECTIVE)
    assert result["status"]=="blocked" and result["steps"]==[]
    assert calls==[OBJECTIVE,OBJECTIVE]

def test_subtask_false_negative_retry():
    e=engine(["measure 17","and publish report"])
    base=e.interpreter.understand
    calls=[]
    def understand(text):
        calls.append(text)
        if text=="and publish report" and calls.count(text)==1:
            return {"status":"unsupported"}
        return base(text)
    e.interpreter.understand=understand
    assert e.preview(OBJECTIVE)["status"]=="planned"
    assert calls.count("and publish report")==2

def test_genuine_subtask_clarification_not_retried():
    e=engine(["measure 17","and publish report"])
    base=e.interpreter.understand
    calls=[]
    def understand(text):
        calls.append(text)
        if text=="and publish report":
            return {"status":"clarification_required","questions":["Which report?"]}
        return base(text)
    e.interpreter.understand=understand
    result=e.preview(OBJECTIVE)
    assert result["reason"]=="unresolved_task"
    assert result["detail"]["interpretation_status"]=="clarification_required"
    assert calls.count("and publish report")==1
    assert result["steps"]==[]

def test_retry_cannot_add_capability():
    e=engine(["measure 17","and publish report"])
    base=e.interpreter.understand
    calls=[]
    def understand(text):
        calls.append(text)
        if text==OBJECTIVE:
            return base("measure 17")
        if text=="and publish report" and calls.count(text)==1:
            return {"status":"unsupported"}
        return base(text)
    e.interpreter.understand=understand
    result=e.preview(OBJECTIVE)
    assert result["reason"]=="capability_coverage_changed"
    assert result["steps"]==[]


@pytest.mark.parametrize("question,expected", [
    ("Provide value for publish.", "planned"),
    ("Which report?", "blocked"),
])
def test_connector_recovery_requires_canonical_question(question, expected):
    e=engine(["measure 17","and then publish report"])
    base=e.interpreter.understand
    calls=[]
    def understand(text):
        result=base(text)
        if text=="and then publish report":
            result["status"]="clarification_required"
            result["questions"]=[question]
            result["capabilities"][0]["entities"]={}
            result["capabilities"][0]["missing_arguments"]=["value"]
        return result
    def recover(text):
        calls.append(text)
        return base(text)
    e.interpreter.understand=understand
    e.interpreter.recover=recover
    result=e.preview("measure 17 and then publish report")
    assert result["status"]==expected
    assert calls==(["publish report"] if expected=="planned" else [])
    assert not result["execution_authorized"]

def test_alternate_recovery_preserves_baseline_validation():
    e=engine(["measure 17","and publish report"])
    base=e.interpreter.understand
    e.interpreter.understand=lambda text: {"status":"invalid_llm_response"} if text==OBJECTIVE else base(text)
    e.interpreter.recover=base
    assert e.preview(OBJECTIVE)["status"]=="planned"


def test_connector_recovery_rejects_changed_baseline_argument():
    e=engine(["measure 17","and then publish report draft"])
    base=e.interpreter.understand
    def understand(text):
        result=base(text)
        if text.startswith("and then"):
            result.update(status="clarification_required",questions=["Provide value for publish."])
            result["capabilities"][0].update(entities={},missing_arguments=["value"])
        return result
    def recover(text):
        result=base(text)
        result["capabilities"][0]["entities"]["value"]="draft"
        return result
    e.interpreter.understand=understand
    e.interpreter.recover=recover
    result=e.preview("measure 17 and then publish report draft")
    assert result["status"]=="blocked" and result["steps"]==[]

def test_baseline_diagnostics_preserved():
    e=engine([OBJECTIVE])
    e.interpreter.understand=lambda text: {"status":"invalid_llm_response","stage":"selection","validation_reason":"Unknown capability"}
    result=e.preview(OBJECTIVE)
    assert result["detail"]["stage"]=="selection"
    assert result["detail"]["validation_reason"]=="Unknown capability"
    assert not result["execution_authorized"]


@pytest.mark.parametrize("question,changed,expected", [
    ("Is there any enum provided for this CAPABILITY?", False, "planned"),
    ("Is there any enum provided for this CAPABILITY?", True, "blocked"),
    ("Which report?", False, "blocked"),
])
def test_schema_only_question_uses_validated_baseline(question, changed, expected):
    objective="measure 17 and then publish report draft"
    e=engine(["measure 17","and then publish report draft"])
    base=e.interpreter.understand
    def understand(text):
        result=base(text)
        if text.startswith("and then"):
            result.update(status="clarification_required",questions=[question])
            if changed:
                result["capabilities"][0]["entities"]["value"]="draft"
        return result
    e.interpreter.understand=understand
    result=e.preview(objective)
    assert result["status"]==expected, result
    assert not result["execution_authorized"]
