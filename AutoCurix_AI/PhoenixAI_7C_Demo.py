"""Local four-domain knowledge audit. Fixture decisions never touch the active workspace."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, DATA, DOC, TICKET, MODULE, FIX, fixtures, inject_busy, plan_for
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import GraphRecoveryFlow
from phoenix.graph_consolidation import ConsolidatedFlow, GraphConsolidator, save_reports
from phoenix.graph_maintenance import rebuild_copy
from phoenix.graph_reasoning import GraphReasoner


def check(condition, description):
    if not condition:
        raise RuntimeError("Unexpected result in " + description)


def begin(config, actions, *, faults=0, limit=1, flow_type=GraphRecoveryFlow, **kwargs):
    flow = flow_type(config, max_replans=limit, **kwargs)
    preview = plan_for(flow.service, actions)
    check(preview["status"] in ("valid", "review_required"), "fixture plan")
    policy = None
    if faults:
        inject_busy(flow.service, faults)
        policy = RecoveryPolicy((preview["plan"]["steps"][0]["id"],))
    approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True, recovery=policy)
    result = flow.start(preview["plan"], objective=preview["plan"]["objective"], approval=approval)
    return flow, result


def review(flow, pending, expected):
    check(pending["status"] == "review_required" and not pending["execution_authorized"], "review")
    change = pending["review"]["change"]
    check((change["field"], change["new"]) == expected, "fixture correction")
    return flow.resume(reviewed_sha256=pending["review_sha256"])


def exercise(root):
    config = fixtures(root / "isolated")
    reader = GraphConsolidator(config)
    check(reader.audit()["status"] == "empty" and not reader.graph.path.exists(), "empty workspace")
    first = None
    for example in CASES[:4]:
        for _ in range(4):
            flow, pending = begin(config, example.actions)
            result = review(flow, pending, example.changes[0])
            check(result["verified"] and result["audit"]["status"] == "passed", example.name)
            first = first or result["graph"]["incident_ids"][0]
        flow, pending = begin(config, example.actions, flow_type=ConsolidatedFlow)
        quality = pending["graph"]["consolidation"]
        check(quality["current_workflows"] == 4 and quality["quality"] == "withheld"
              and quality["reasons"] == ["limited_context_diversity"], example.name)
        check(flow.decline()["calls"] == 1, "decline")
        print(f"{example.name:23} 4 verified runs, one observed evidence context. Support withheld.")

    # Change one observable fact, the number of available categories, in the fixture only.
    policy = config.workspace / "business/routing.json"
    rules = json.loads(policy.read_text(encoding="utf-8"))
    rules["billing"] = {"queue": "Finance", "response_hours": 12}
    policy.write_text(json.dumps(rules), encoding="utf-8")
    flow, pending = begin(config, [TICKET])
    check(review(flow, pending, FIX[1])["verified"], "second policy observation")
    flow, pending = begin(config, [TICKET], flow_type=ConsolidatedFlow)
    quality = pending["graph"]["consolidation"]
    check(quality["quality"] == "corroborated" and quality["verified_contexts"] == 2
          and pending["calls"] == 1 and not quality["execution_authorized"], "current group")
    check(flow.decline()["status"] == "declined", "review remains separate")
    print("Business Automation     Two evidence contexts. Corroborated. Separate review declined.")

    flow, result = begin(config, [MODULE, DOC, TICKET, DATA], limit=3, flow_type=ConsolidatedFlow)
    for change in FIX:
        check(not result["graph"]["consolidation"]["execution_authorized"], "multi-domain review")
        result = review(flow, result, change)
    check(result["verified"] and result["calls"] == 7, "four-domain recovery")
    flow, pending = begin(config, [DOC, TICKET])
    check(review(flow, pending, FIX[0])["reason"] == "replan_limit", "partial verification")
    for faults in (2, 1):
        _, result = begin(config, [MODULE], faults=faults)
        check(result["verified"] == (faults == 1), "controlled busy read")
    print("Four-domain plan verified. Partial correction and mixed retry evidence retained.")

    before = sha256(reader.graph.path.read_bytes()).digest()
    report = reader.audit()
    check(len(report["related_patterns"]) == 1 and not report["related_patterns"][0]["transfer_allowed"],
          "shared mechanism")
    check(report["counts"]["corroborated_groups"] == 1, "quality")
    check(any("mixed_outcomes" in g["reasons"] for g in report["groups"]), "mixed results")
    check(any("incomplete_verification" in g["reasons"] for g in report["groups"]), "unverified")
    narrow = reader.audit(window=1)
    check(narrow["counts"]["corroborated_groups"] == 0 and any(
        "mixed_outcomes" in g["reasons"] for g in narrow["groups"]), "old counterexample")
    destination = root / "checked-copy"
    receipt = rebuild_copy(config, destination, expected_sha256=report["snapshot_sha256"])
    check(GraphConsolidator(Config(destination)).audit() == report, "new graph")
    check(GraphReasoner(Config(destination)).explain(first)["window"]["workflows"] == 0,
          "retrospective order")
    check(sha256(reader.graph.path.read_bytes()).digest() == before, "source unchanged")
    print("Narrow window kept the older failure veto. Verified copy preserves incident order.")
    report["experiment"] = dict(fixture_approvals=True, simulated_busy_reads=True, ollama=False,
                                copy=receipt, narrow_window=narrow["counts"], source_unchanged=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 7C | Isolated tools, fixture approvals and simulated busy reads")
    with TemporaryDirectory() as folder:
        report = exercise(Path(folder).resolve())
    try:
        save_reports(report, Config.from_env().workspace, args.report, args.html)
    except (OSError, ValueError):
        parser.error("Choose new .json and .html paths outside the active workspace")
    c = report["counts"]
    print(f'PASS | {c["workflows"]} workflows, {c["cases"]} incidents, {c["patterns"]} patterns, '
          f'{c["repeated_observations"]} repeated observations. Active workspace unchanged.')


if __name__ == "__main__":
    main()
