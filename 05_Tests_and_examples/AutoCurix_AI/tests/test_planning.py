import pytest
from phoenix.capabilities import CapabilityRegistry, Capability, Argument
from phoenix.planning import PlanningEngine

@pytest.fixture
def setup():
    r=CapabilityRegistry()
    def forbidden(args): raise AssertionError("Planning must not execute")
    r.register(Capability("measure","research","Measure",{"count":Argument("integer",True,minimum=1)}),forbidden)
    r.register(Capability("publish","business","Publish",{"title":Argument("string",True)},"write"),forbidden)
    data={"status":"understood","objective":"measure 17 and publish report","questions":[],"constraints":[],
          "domains":["business","research"],"capabilities":[
          {"name":"publish","domain":"business","permission":"write","entities":{"title":"report"},"missing_arguments":[]},
          {"name":"measure","domain":"research","permission":"read","entities":{"count":"17"},"missing_arguments":[]}]}
    return PlanningEngine(r),data

def test_cross_domain_order_and_permission(setup):
    engine,data=setup
    plan=engine.plan(data,dependencies={"publish":["measure"]})
    assert plan["status"]=="planned"
    assert [s["id"] for s in plan["steps"]]==["measure","publish"]
    assert plan["steps"][0]["arguments"]=={"count":17}
    assert plan["steps"][1]["approval_required"]
    assert not plan["execution_authorized"]

@pytest.mark.parametrize("status",["unsupported","clarification_required","llm_unavailable"])
def test_blocked(setup,status):
    engine,data=setup
    data["status"]=status
    assert engine.plan(data)["steps"]==[]
    assert engine.plan(data)["status"]=="blocked"

@pytest.mark.parametrize("deps",[{"publish":["measure"],"measure":["publish"]},{"publish":["unknown"]},{"publish":["publish"]}])
def test_invalid_dependencies(setup,deps):
    engine,data=setup
    assert engine.plan(data,dependencies=deps)["status"]=="invalid_plan"

@pytest.mark.parametrize("field,value",[("permission","read"),("domain","research"),("name","unknown"),("missing_arguments",["title"]),("entities",{"title":"invented"}),("entities",{})])
def test_invalid_contract(setup,field,value):
    engine,data=setup
    data["capabilities"][0][field]=value
    assert engine.plan(data)["status"]=="invalid_plan"

def test_constraints_not_silently_enforced(setup):
    engine,data=setup
    data["constraints"]=["publish report"]
    plan=engine.plan(data)
    assert plan["constraint_review_required"]
    assert not plan["execution_authorized"]

def test_invalid_numeric(setup):
    engine,data=setup
    data["objective"]="measure 0 and publish report"
    data["capabilities"][1]["entities"]["count"]="0"
    assert engine.plan(data)["status"]=="invalid_plan"
