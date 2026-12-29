import pytest
from phoenix.dependencies import infer_dependencies, DependencyEngine

def plan(marker="then", existing=None):
    return {"status":"planned","execution_authorized":False,"constraints":["keep"],
            "tasks":[{"id":"a","source":"measure 17"},{"id":"b","source":marker+" publish report"}],
            "steps":[{"id":"a:x","task_id":"a","arguments":{"value":17},"depends_on":existing or []},
                     {"id":"b:y","task_id":"b","approval_required":True,"depends_on":[]}]}

@pytest.mark.parametrize("marker,order", [("then",["a:x","b:y"]),("and then",["a:x","b:y"]),("before",["a:x","b:y"]),("after",["b:y","a:x"])])
def test_order(marker,order):
    original=plan(marker)
    result=infer_dependencies(original)
    assert [s["id"] for s in result["steps"]]==order
    assert result["steps"][1]["depends_on"]==[order[0]]
    assert original["steps"][1]["depends_on"]==[]
    assert result["constraints"]==["keep"]
    assert not result["execution_authorized"]
    assert result["dependency_review_required"]

@pytest.mark.parametrize("marker",["and","and inspect then","and check code containing before"])
def test_unresolved(marker):
    result=infer_dependencies(plan(marker))
    assert result["unresolved_dependency_boundaries"]==[["a","b"]]
    assert all(not s["depends_on"] for s in result["steps"])

def test_cycle():
    assert infer_dependencies(plan("then",["b:y"]))["status"]=="blocked"

def test_unknown_parent():
    assert infer_dependencies(plan("then",["unknown"]))["status"]=="blocked"

def test_blocked_preserved():
    p={"status":"blocked","reason":"unsupported","steps":[]}
    assert infer_dependencies(p)==p

def test_wrapper():
    class D:
        def preview(self, objective): return plan()
    assert DependencyEngine(D()).preview("test")["dependency_evidence"]

def test_single():
    p=plan()
    p["tasks"].pop()
    p["steps"].pop()
    assert not infer_dependencies(p)["dependency_review_required"]

def test_approval_preserved():
    assert infer_dependencies(plan())["steps"][1]["approval_required"] is True
