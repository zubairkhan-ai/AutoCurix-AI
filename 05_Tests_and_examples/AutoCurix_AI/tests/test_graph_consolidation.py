"""Phase 7C. Actual supervised workflows plus controlled graph faults in isolated workspaces."""
from contextlib import closing
from dataclasses import replace
import json
import re
import sqlite3

import pytest

from PhoenixAI_6F_6I_Demo import CASES, CODE, DATA, DOC, FIX, MODULE, SCOPE, TICKET, TIE, fixtures
from PhoenixAI_7C_Demo import begin, exercise, review
from phoenix import graph_maintenance as maintenance
from phoenix.config import Config
from phoenix.consolidation_view import save_view
from phoenix.domains import build_coordinator
from phoenix.failure_ontology import identifier, observe
from phoenix.graph_consolidation import ConsolidatedFlow, GraphConsolidator, main
from phoenix.graph_maintenance import rebuild_copy, snapshot
from phoenix.graph_reasoning import GraphReasoner, ReasoningFlow
from phoenix.graph_store import FailureGraph
from phoenix.planning import _fingerprint


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    conf = fixtures(tmp_path / "original")
    monkeypatch.setenv("PHOENIX_WORKSPACE", str(conf.workspace))
    return conf


def seed(cfg, example=CASES[3]):
    flow, pending = begin(cfg, example.actions)
    result = review(flow, pending, example.changes[0])
    assert result["verified"] and result["audit"]["status"] == "passed"
    case, = observe(flow._flow, result)
    return case


def record(cfg, case, num, **changes):
    changed = replace(case, workflow=identifier("isolated", num), **changes)
    assert FailureGraph(cfg)._record((changed,)) == "recorded"
    return changed


def varied(cfg):
    case = seed(cfg)
    for i in range(3):
        record(cfg, case, i, facts=(("category_count", i+1), ("requested_present", False)))
    return case


def sql(cfg, statement):
    with closing(sqlite3.connect(FailureGraph(cfg).path)) as db, db:
        db.execute(statement)


def test_empty_audit_is_read_only(tmp_path):
    cfg = Config(tmp_path / "absent")
    report = GraphConsolidator(cfg).audit()
    assert report["status"] == "empty" and not report["groups"] and not report["execution_authorized"]
    assert not any(report["counts"].values()) and not cfg.workspace.exists()
    with pytest.raises(ValueError):
        rebuild_copy(cfg, tmp_path / "dest", expected_sha256=report["snapshot_sha256"])
    assert not (tmp_path / "dest").exists()


@pytest.mark.parametrize("window", [0, -1, 1025, 1.5, True, False, None, "12"])
def test_strict_window(cfg, window):
    with pytest.raises(ValueError):
        GraphConsolidator(cfg).audit(window=window)
    with pytest.raises(ValueError):
        ConsolidatedFlow(cfg, window=window)


@pytest.mark.parametrize("example", CASES[:4], ids=lambda e: e.name)
def test_redacted_recurrence_does_not_change_7b(cfg, example):
    for _ in range(4):
        seed(cfg, example)
    graph = FailureGraph(cfg)
    original = graph.path.read_bytes()
    legacy, result = begin(cfg, example.actions, flow_type=ReasoningFlow)
    assert result["graph"]["reasoning"]["assessment"]["status"] == "supported"
    assert "consolidation" not in result["graph"]
    flow, current = begin(cfg, example.actions, flow_type=ConsolidatedFlow)
    q = current["graph"]["consolidation"]
    assert q["quality"] == "withheld" and q["reasons"] == ["limited_context_diversity"]
    assert not q["execution_authorized"] and current["calls"] == 1
    assert current["review"]["change"]["new"] == result["review"]["change"]["new"]
    report = GraphConsolidator(cfg).audit()
    g, = report["groups"]
    assert g["context"]["domain"] == example.name
    assert g["current"]["counts"]["verified"] == 4
    assert g["patterns"][0]["workflows"] == 4
    assert report["counts"]["repeated_observations"] == 3
    assert report["counts"]["within_workflow_repeats"] == 0
    assert graph.path.read_bytes() == original
    assert legacy.decline()["status"] == "declined"
    assert flow.decline()["status"] == "declined"


def test_review_identical_after_declined_or_invalid_token(cfg):
    varied(cfg)
    flow, result = begin(cfg, [TICKET], flow_type=ConsolidatedFlow)
    quality = result["graph"]["consolidation"]
    assert quality["quality"] == "corroborated" and not quality["execution_authorized"]
    assert result["status"] == "review_required" and not result["execution_authorized"]
    assert flow.resume(reviewed_sha256=quality["snapshot_sha256"])["status"] == "blocked"
    assert flow.decline()["calls"] == 1
    assert flow.resume(reviewed_sha256=result["review_sha256"])["status"] == "blocked"
    g, = GraphConsolidator(cfg).audit()["groups"]
    assert g["current"]["counts"]["declined"] == 1 and g["current"]["resolved_attempts"] == 4


def test_review_existing_hash_and_new_approval(cfg):
    varied(cfg)
    flow, result = begin(cfg, [TICKET], flow_type=ConsolidatedFlow, window=3)
    q = result["graph"]["consolidation"]
    assert q["quality"] == "withheld" and q["current_workflows"] == 3
    assert q["reasons"] == ["insufficient_history"]
    final = review(flow, result, FIX[1])
    assert final["verified"] and final["calls"] == 2 and final["audit"]["status"] == "passed"
    assert final["graph"]["status"] == "recorded"


def test_same_workflow_repeated_positions_are_not_more_votes(cfg):
    case = seed(cfg)
    graph = FailureGraph(cfg)
    wid = identifier("run")
    copies = tuple(replace(case, workflow=wid, position=i, step=f"task_{i+1}:route_ticket",
                           references=(f"#/records/0/events/{i}",)) for i in range(5))
    assert graph._record(copies) == "recorded"
    assert graph._record(copies) == "already_recorded"
    report = GraphConsolidator(cfg).audit()
    g, = report["groups"]
    assert len(g["patterns"]) == 1 and g["patterns"][0]["workflows"] == 2
    assert g["current"]["counts"]["verified"] == 2 and g["current"]["incidents"] == 6
    assert report["counts"]["within_workflow_repeats"] == 4
    assert report["counts"]["repeated_observations"] == 5


def test_context_uses_facts_not_order_or_refs(cfg):
    case = seed(cfg)
    record(cfg, case, 1, facts=tuple(reversed(case.facts)), references=("#/records/0/events/3",))
    record(cfg, case, 2, facts=(("category_count", 5), ("requested_present", False)))
    record(cfg, case, 3, outcome="declined", attempted=False, verification=None)
    g, = GraphConsolidator(cfg).audit()["groups"]
    assert len(g["patterns"]) == 3 and g["verified_contexts"] == 2
    assert g["quality"] == "withheld" and g["current"]["resolved_attempts"] == 3


def test_multiple_variants_in_one_workflow_do_not_unlock_support(cfg):
    case = seed(cfg)
    for n in range(2):
        record(cfg, case, n)
    first = replace(case, workflow=identifier("multi"))
    second = replace(first, position=1, facts=(("category_count", 3), ("requested_present", False)))
    FailureGraph(cfg)._record((first, second))
    group, = GraphConsolidator(cfg).audit()["groups"]
    assert group["current"]["counts"]["verified"] == 4
    assert group["quality"] == "withheld" and group["verified_contexts"] == 1


def test_conflict_inside_one_workflow(cfg):
    case = varied(cfg)
    first = replace(case, workflow=identifier("mixed"))
    second = replace(first, position=1, outcome="unverified", verification=None)
    FailureGraph(cfg)._record((first, second))
    g, = GraphConsolidator(cfg).audit()["groups"]
    assert g["current"]["counts"]["conflict"] == 1 and g["quality"] == "withheld"
    assert "mixed_outcomes" in g["reasons"]


@pytest.mark.parametrize("diagnosis", ["confounded", "conflicting_evidence", "other_cause"])
def test_incompatible_diagnoses_veto_current_scores(cfg, diagnosis):
    case = varied(cfg)
    args = dict(diagnosis=diagnosis, cause=None, mechanism=None)
    if diagnosis == "other_cause":
        args = dict(cause="another_explanation")
    record(cfg, case, "different", strategy=None, outcome="stopped", verification=None,
           attempted=False, **args)
    g = next(g for g in GraphConsolidator(cfg).audit()["groups"] if g["context"]["strategy"])
    assert g["quality"] == "withheld" and "incompatible_diagnoses" in g["reasons"]


def test_older_inconclusive_attempt_remains_visible(cfg):
    case = seed(cfg)
    record(cfg, case, "early", outcome="unverified", verification=None)
    for i in range(4):
        record(cfg, case, i, facts=(("category_count", i+1), ("requested_present", False)))
    group, = GraphConsolidator(cfg).audit(window=4)["groups"]
    assert group["retained"]["counts"]["inconclusive"] == 1
    assert not group["current"]["counts"]["inconclusive"]
    assert group["reasons"] == ["incomplete_verification"]


def test_budget_failure_witness_survives_window(cfg):
    _, failed = begin(cfg, [MODULE], faults=2)
    _, passed = begin(cfg, [MODULE], faults=1)
    assert not failed["verified"] and passed["verified"]
    report = GraphConsolidator(cfg).audit(window=1)
    group = next(g for g in report["groups"] if g["context"]["origin"] == "tool")
    assert group["retained"]["examples"]["failed"][0]["witness"] == failed["graph"]["incident_ids"][1]
    assert group["current"]["counts"]["failed"] == 0 and "mixed_outcomes" in group["reasons"]
    assert report["counts"]["excluded_observations"] == 2
    assert report["counts"]["outside_window_workflows"] == 1


@pytest.mark.parametrize("action", [SCOPE, TIE], ids=["missing", "tied"])
def test_unresolved_options_do_not_create_support(cfg, action):
    _, failure = begin(cfg, [action])
    assert failure["status"] == "stopped"
    g, = GraphConsolidator(cfg).audit()["groups"]
    assert g["quality"] == "withheld" and g["current"]["counts"]["not_attempted"] == 1
    assert not g["current"]["resolved_attempts"]


def test_pending_has_no_future_or_self_vote(cfg):
    flow, result = begin(cfg, [MODULE, DOC, TICKET, DATA], limit=3, flow_type=ConsolidatedFlow)
    for expected in FIX:
        assert not flow.graph.path.exists()
        assert result["graph"]["consolidation"]["reasons"] == ["no_matching_history"]
        result = review(flow, result, expected)
    report = GraphConsolidator(cfg).audit(window=1)
    assert result["verified"] and result["calls"] == 7
    assert report["counts"]["workflows"] == 1 and report["counts"]["cases"] == 3
    assert report["counts"]["excluded_observations"] == 0
    assert all(GraphReasoner(cfg).explain(uid)["window"]["workflows"] == 0
               for uid in result["graph"]["incident_ids"])


def test_analogies_do_not_pool_support(cfg):
    varied(cfg)
    assert not GraphConsolidator(cfg).audit()["related_patterns"]
    seed(cfg, CASES[0])
    audit = GraphConsolidator(cfg).audit()
    pattern, = audit["related_patterns"]
    assert not pattern["transfer_allowed"] and "support_score" not in pattern
    assert set(pattern["domains"]) == {"data_science", "business_automation"}
    groups = {g["context"]["domain"]: g for g in audit["groups"]}
    assert groups["data_science"]["quality"] == "withheld"
    assert groups["business_automation"]["quality"] == "corroborated"
    assert not GraphConsolidator(cfg).audit(window=1)["related_patterns"]


class Registry:
    def __init__(self, items):
        self.items = items

    def discover(self):
        return list(self.items)


@pytest.mark.parametrize("edit", ["removed", "version", "hash", "domain"])
def test_current_contract_required(cfg, edit):
    varied(cfg)
    catalog = build_coordinator(cfg).executor.validator.registry.discover()
    contract, = [c for c in catalog if c["name"] == "route_ticket"]
    if edit == "removed":
        catalog.remove(contract)
    else:
        contract.update({"version": dict(version=2), "hash": dict(description="changed"),
                         "domain": dict(domain="different")}[edit])
    report = GraphConsolidator(cfg, registry=Registry(catalog)).audit()
    group, = report["groups"]
    issue = "unregistered_capability" if edit in ("domain", "removed") else "changed_contract"
    assert group["exclusions"] == {issue: 4}
    assert group["quality"] == "withheld" and not group["current"]["incidents"]
    assert report["counts"]["excluded_observations"] == 4
    assert GraphConsolidator(cfg).audit()["counts"]["corroborated_groups"] == 1


def test_dependency_version_and_exclusions_are_not_double_counted(cfg):
    case = seed(cfg)
    record(cfg, case, 1, blocked=(("new_domain", "check", 1, identifier("old")),))
    record(cfg, case, 2)
    report = GraphConsolidator(cfg).audit(window=1)
    group, = report["groups"]
    assert group["exclusions"] == {"outdated_dependency": 1, "outside_window": 2}
    assert report["counts"]["excluded_observations"] == 2
    assert group["current"]["workflows"] == 1 and len(group["patterns"]) == 2


def test_custom_domain_adapter_requires_no_new_dispatch_rule(cfg):
    case = seed(cfg)
    custom = dict(domain="new_domain", name="inspect_bundle", version=2, permission="read")
    record(cfg, case, "custom", domain=custom["domain"], capability=custom["name"], version=2,
           contract=_fingerprint(custom), step="task_1:inspect_bundle", code="BUNDLE_ABSENT",
           facts=(), cause=None, mechanism=None, diagnosis="insufficient_evidence",
           outcome="stopped", attempted=False, strategy=None, verification=None)
    report = GraphConsolidator(cfg, registry=Registry([custom])).audit()
    adapter, = [g for g in report["groups"] if g["context"]["domain"] == "new_domain"]
    assert not adapter["exclusions"] and adapter["current"]["counts"]["not_attempted"] == 1
    assert adapter["quality"] == "withheld" and not report["related_patterns"]
    with pytest.raises(ValueError):
        GraphConsolidator(cfg, registry=Registry([custom, custom])).audit()


@pytest.mark.parametrize("fault", [
    "UPDATE nodes SET label='corrupt' WHERE kind='verification'",
    "DELETE FROM edges WHERE relation='verified_by'",
    "UPDATE cases SET domain='other'",
    "UPDATE cases SET body='{}'",
    "UPDATE cases SET digest='broken'",
    "UPDATE workflows SET digest='broken'",
    "UPDATE workflows SET seq=-1",
    "INSERT INTO nodes VALUES ('invalid','unused','unused')",
    "DELETE FROM workflows",
    "DELETE FROM cases",
    "INSERT INTO workflows(workflow,digest) VALUES('empty','none')",
    "INSERT INTO edges SELECT 'missing',source,relation,target FROM edges LIMIT 1",
    "CREATE TABLE unexpected(x INTEGER)",
    "PRAGMA user_version=77",
])
def test_integrity_failures_prevent_partial_reports_and_copies(cfg, tmp_path, fault):
    seed(cfg)
    reader = GraphConsolidator(cfg)
    checksum = reader.audit()["snapshot_sha256"]
    sql(cfg, fault)
    original = reader.graph.path.read_bytes()
    with pytest.raises((ValueError, sqlite3.Error)):
        reader.audit()
    dest = tmp_path / "copy"
    with pytest.raises((ValueError, sqlite3.Error)):
        rebuild_copy(cfg, dest, expected_sha256=checksum)
    assert not dest.exists() and reader.graph.path.read_bytes() == original


def test_old_damage_is_not_hidden_by_window(cfg):
    seed(cfg, CASES[1])
    seed(cfg)
    sql(cfg, "UPDATE cases SET digest='damaged' WHERE capability='check_python_syntax'")
    with pytest.raises(ValueError):
        GraphConsolidator(cfg).audit(window=1)


def test_read_failure_never_redispatches_or_reveals_details(cfg, monkeypatch):
    def broken(*args):
        raise sqlite3.OperationalError("sensitive storage detail")

    monkeypatch.setattr("phoenix.graph_consolidation.snapshot", broken)
    flow, pending = begin(cfg, [TICKET], flow_type=ConsolidatedFlow)
    assert pending["calls"] == 1 and pending["status"] == "review_required"
    quality = pending["graph"]["consolidation"]
    assert quality["reasons"] == ["history_unavailable"] and "sensitive" not in json.dumps(quality)
    result = review(flow, pending, FIX[1])
    assert result["calls"] == 2 and result["verified"]


def test_corrupt_graph_never_retried_by_observer(cfg):
    seed(cfg)
    sql(cfg, "PRAGMA user_version=97")
    flow, result = begin(cfg, [TICKET], flow_type=ConsolidatedFlow)
    assert result["graph"]["consolidation"]["quality"] == "withheld"
    assert flow.decline()["calls"] == 1


def test_never_hides_truncation(cfg, monkeypatch):
    varied(cfg)
    monkeypatch.setattr("phoenix.graph_reasoning._MAX_INCIDENTS", 3)
    with pytest.raises(ValueError):
        GraphConsolidator(cfg).audit(window=1)


def test_maintains_order_and_separate_graph(cfg, tmp_path):
    first = seed(cfg)
    seed(cfg, CASES[2])
    sql(cfg, "UPDATE workflows SET seq=800 WHERE seq=2")
    graph = FailureGraph(cfg)
    original = graph.path.read_bytes()
    dest = tmp_path / "new workspace"
    checksum = GraphConsolidator(cfg).audit()["snapshot_sha256"]
    receipt = rebuild_copy(cfg, dest, expected_sha256=checksum)
    assert receipt["status"] == "verified" and not receipt["execution_authorized"]
    copy = FailureGraph(Config(dest))
    assert copy.path.stat().st_nlink == graph.path.stat().st_nlink == 1
    assert not copy.path.samefile(graph.path)
    assert snapshot(copy) == snapshot(graph)
    assert GraphReasoner(Config(dest)).explain(first.id)["window"]["workflows"] == 0
    assert GraphReasoner(Config(dest)).latest() == GraphReasoner(cfg).latest()
    assert [p for p in dest.rglob("*") if p.is_file()] == [copy.path]
    sql(Config(dest), "UPDATE cases SET digest='broken'")
    assert graph.path.read_bytes() == original
    assert GraphConsolidator(cfg).audit()["snapshot_sha256"] == checksum


@pytest.mark.parametrize("kind", ["existing", "inside", "missing_parent", "file", "same"])
def test_rebuild_never_overwrites(cfg, tmp_path, kind):
    seed(cfg)
    audit = GraphConsolidator(cfg).audit()
    marker = tmp_path / "occupied"
    marker.write_text("keep", encoding="utf-8")
    destination = {"existing": tmp_path, "inside": cfg.workspace / "extra",
                   "missing_parent": tmp_path / "absent/copy", "file": marker,
                   "same": cfg.workspace}[kind]
    with pytest.raises(ValueError):
        rebuild_copy(cfg, destination, expected_sha256=audit["snapshot_sha256"])
    assert marker.read_text(encoding="utf-8") == "keep"
    assert GraphConsolidator(cfg).audit() == audit


@pytest.mark.parametrize("wrong", [None, 7, "", "Z"*64, "0"*64, "stale"])
def test_rebuild_digest_precondition(cfg, tmp_path, wrong):
    seed(cfg)
    if wrong == "stale":
        wrong = GraphConsolidator(cfg).audit()["snapshot_sha256"]
        seed(cfg)
    dest = tmp_path / "archive"
    with pytest.raises(ValueError):
        rebuild_copy(cfg, dest, expected_sha256=wrong)
    assert not dest.exists()


def test_failed_candidate_verification_is_never_published(cfg, tmp_path, monkeypatch):
    seed(cfg)
    source = GraphConsolidator(cfg).audit()
    monkeypatch.setattr(maintenance, "_populate", lambda *args: None)
    with pytest.raises(ValueError):
        rebuild_copy(cfg, tmp_path / "dest", expected_sha256=source["snapshot_sha256"])
    assert list(tmp_path.iterdir()) == [cfg.workspace] and GraphConsolidator(cfg).audit() == source


def test_publication_fault_preserves_original(cfg, tmp_path, monkeypatch):
    seed(cfg)
    source = GraphConsolidator(cfg).audit()

    def failure(*args):
        raise OSError("controlled failure")

    with monkeypatch.context() as patch:
        if maintenance.os.name == "nt":
            patch.setattr(maintenance.Path, "rename", failure)
        else:
            patch.setattr(maintenance.os, "link", failure)
        with pytest.raises(OSError):
            rebuild_copy(cfg, tmp_path / "new", expected_sha256=source["snapshot_sha256"])
    assert list(tmp_path.iterdir()) == [cfg.workspace] and GraphConsolidator(cfg).audit() == source


@pytest.mark.parametrize("name", ["report.json", "report.html"])
def test_no_workspace_or_overwrite_for_reports(cfg, tmp_path, name):
    flag = "--output" if name.endswith(".json") else "--html"
    inside = cfg.workspace / name
    with pytest.raises(SystemExit) as exc:
        main(["audit", flag, str(inside)])
    assert exc.value.code == 2 and not inside.exists()
    outside = tmp_path / name
    outside.write_bytes(b"original")
    with pytest.raises(SystemExit):
        main(["audit", flag, str(outside)])
    assert outside.read_bytes() == b"original"


@pytest.mark.parametrize("flag,path", [("--html", "bad.json"), ("--output", "bad.html"),
                                        ("--html", "bad.py"), ("--output", "bad.db")])
def test_output_extension(cfg, tmp_path, flag, path):
    with pytest.raises(SystemExit):
        main(["audit", flag, str(tmp_path / path)])
    assert not (tmp_path / path).exists()


def test_audit_and_copy_cli(cfg, tmp_path, capsys):
    seed(cfg)
    dest, path, html = tmp_path / "new", tmp_path / "report.json", tmp_path / "report.html"
    assert main(["audit", "--output", str(path), "--html", str(html), "--window", "1024"]) == 0
    report = json.loads(path.read_text(encoding="utf-8"))
    assert json.loads(capsys.readouterr().out) == report and report["policy"]["window"] == 1024
    assert report["snapshot_sha256"] in html.read_text(encoding="utf-8")
    assert main(["rebuild", "--destination", str(dest), "--expected-sha256", report["snapshot_sha256"]]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "verified"
    assert GraphConsolidator(Config(dest)).audit(window=1024) == report


def test_untrusted_label_is_escaped_in_view(cfg, tmp_path):
    seed(cfg)
    report = GraphConsolidator(cfg).audit()
    report["groups"][0]["context"]["cause"] = "<script>alert(1)</script>"
    dest = tmp_path / "report.html"
    save_view(dest, cfg.workspace, report)
    raw = dest.read_text(encoding="utf-8")
    assert "<script>" not in raw and "&lt;script&gt;" in raw and "default-src 'none'" in raw


def test_cli_failure_redacts_database_and_has_no_files(cfg, tmp_path, capsys):
    seed(cfg)
    sql(cfg, "UPDATE nodes SET label='private_customer_name'")
    out = tmp_path / "out.json"
    with pytest.raises(SystemExit):
        main(["audit", "--output", str(out)])
    output = capsys.readouterr()
    assert not output.out and not out.exists() and "private_customer_name" not in output.err


def test_demo_complete_and_report_private(cfg, tmp_path):
    report = exercise(tmp_path / "demo")
    html = tmp_path / "demo.html"
    save_view(html, cfg.workspace, report)
    doc = html.read_text(encoding="utf-8")
    assert report["experiment"]["source_unchanged"]
    assert report["counts"]["corroborated_groups"] == 1
    assert len(report["domain_incidents"]) == 4
    assert report["counts"]["cases"] == report["counts"]["patterns"] + report["counts"]["repeated_observations"]
    assert report["counts"]["workflows"] == 26 and not FailureGraph(cfg).path.exists()
    assert doc.count("<article ") == len(report["groups"])
    assert set(re.findall('href="#([^"]+)"', doc)) <= set(re.findall('id="([^"]+)"', doc))
    for value in ("customers.csv", "purchased", "intake.py", "guide.md", "item_return", "Q-8",
                  "total = sum", "return  window", str(tmp_path), "routing.json", "Finance", "review_sha256"):
        assert value not in doc and value not in json.dumps(report)


@pytest.mark.parametrize("busy", ["html", "json"])
def test_report_pair_is_checked_before_either_write(cfg, tmp_path, busy):
    held = tmp_path / ("evidence." + busy)
    held.write_bytes(b"keep")
    with pytest.raises(SystemExit):
        main(["audit", "--output", str(tmp_path / "evidence.json"), "--html", str(tmp_path / "evidence.html")])
    assert held.read_bytes() == b"keep"
    assert set(tmp_path.iterdir()) == {held, cfg.workspace}


def test_research_diversity_uses_verified_downstream_context(cfg):
    # QUERY_NOT_FOUND has a constant redacted match count. Different blocked
    # contracts still distinguish a standalone search from a supervised sequence.
    for _ in range(3):
        seed(cfg, CASES[2])
    flow, result = begin(cfg, [DOC, TICKET], limit=2)
    for correction in FIX[:2]:
        result = review(flow, result, correction)
    assert result["verified"]
    g, = [g for g in GraphConsolidator(cfg).audit()["groups"] if g["context"]["capability"] == "search_document"]
    assert g["quality"] == "corroborated" and g["verified_contexts"] == 2
    assert all(p["facts"] == {"matches": 0} for p in g["patterns"])
    assert sorted(len(p["downstream"]) for p in g["patterns"]) == [0, 1]


def test_software_diversity_with_actual_delimiter_proofs(cfg):
    for _ in range(3):
        seed(cfg, CASES[1])
    flow, result = begin(cfg, [CODE, MODULE], limit=1)
    final = review(flow, result, CASES[1].changes[0])
    assert final["verified"]
    group, = GraphConsolidator(cfg).audit()["groups"]
    assert group["quality"] == "corroborated" and group["verified_contexts"] == 2


def test_training_diversity_with_actual_holdout_proofs(cfg):
    for _ in range(3):
        seed(cfg, CASES[0])
    data = cfg.workspace / "datasets/customers.csv"
    lines = data.read_text(encoding="utf-8").splitlines()
    data.write_text("batch," + lines[0] + "\n" + "".join("1," + line + "\n" for line in lines[1:]),
                    encoding="utf-8")
    seed(cfg, CASES[0])
    group, = GraphConsolidator(cfg).audit()["groups"]
    assert group["quality"] == "corroborated" and group["verified_contexts"] == 2
    assert {p["facts"]["column_count"] for p in group["patterns"]} == {3, 4}
