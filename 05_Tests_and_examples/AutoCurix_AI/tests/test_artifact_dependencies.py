import pytest
from phoenix.capabilities import Capability, Argument
from phoenix.planning import _fingerprint
from phoenix.dependencies import infer_dependencies

def fixture(marker="and", value="artifact.txt"):
    contracts = {n: Capability(n,d,n,{"path":Argument("string",True)}).schema()
                 for n,d in [("produce","research"),("consume","software")]}
    roles={"produce":(("produce","path","document"),),"consume":(("consume","path","document"),)}
    steps=[{"id":i,"task_id":i,"capability":n,"domain":contracts[n]["domain"],
            "contract_version":1,"contract_hash":_fingerprint(contracts[n]),
            "arguments":{"path":v},"depends_on":[],"approval_required":True}
           for i,n,v in [("a","produce","artifact.txt"),("b","consume",value)]]
    p={"status":"planned","execution_authorized":False,"steps":steps,
       "tasks":[{"id":"a","source":"create artifact.txt"},{"id":"b","source":marker+" inspect "+value}]}
    return p,contracts,roles

def run(p,c,r):
    return infer_dependencies(p,catalog=c,roles=r)

def test_cross_domain_artifact():
    p,c,r=fixture()
    out=run(p,c,r)
    assert out["steps"][1]["depends_on"]==["a"]
    assert out["dependency_evidence"][0]["kind"]=="artifact_identity"
    assert out["unresolved_dependency_boundaries"]==[]
    assert out["steps"][0]["approval_required"]
    assert not out["execution_authorized"]
    assert p["steps"][1]["depends_on"]==[]

@pytest.mark.parametrize("value",["other.txt","Artifact.txt"])
def test_no_guess(value):
    p,c,r=fixture(value=value)
    assert run(p,c,r)["steps"][1]["depends_on"]==[]

def test_namespace():
    p,c,r=fixture()
    r["consume"]=(("consume","path","different"),)
    assert run(p,c,r)["steps"][1]["depends_on"]==[]

def test_conflicting_order():
    p,c,r=fixture("after")
    assert run(p,c,r)["status"]=="blocked"

def test_stale_contract():
    p,c,r=fixture()
    p["steps"][0]["contract_hash"]="wrong"
    assert run(p,c,r)["status"]=="blocked"

def test_multiple_producers():
    import copy
    p,c,r=fixture()
    extra=copy.deepcopy(p["steps"][0]); extra.update(id="c",task_id="c")
    p["steps"].append(extra); p["tasks"].append({"id":"c","source":"and create artifact.txt"})
    out=run(p,c,r)
    assert out["ambiguous_artifact_dependencies"][0]["candidates"]==["a","c"]
    assert out["steps"][1]["depends_on"]==[]
    assert out["dependency_review_required"]

def test_reverse_order():
    p,c,r=fixture()
    p["steps"].reverse(); p["tasks"].reverse()
    p["tasks"][0]["source"]="inspect artifact.txt"
    p["tasks"][1]["source"]="and create artifact.txt"
    assert [s["id"] for s in run(p,c,r)["steps"]]==["a","b"]
