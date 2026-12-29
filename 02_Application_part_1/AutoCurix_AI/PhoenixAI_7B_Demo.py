"""Four-domain, supervised reasoning experiment. Existing user data stays untouched."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import DATA, CODE, DOC, TICKET, MODULE, SCOPE, TIE, fixtures, inject_busy, plan_for
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.evidence import open_report
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import GraphRecoveryFlow
from phoenix.graph_reasoning import GraphReasoner, ReasoningFlow
from phoenix.reasoning_view import save_view


def check(condition, label):
    if not condition:
        raise RuntimeError("Failed reasoning experiment at " + label)


def exercise(root):
    config = fixtures(root)
    reader = GraphReasoner(config)
    cases = []

    def begin(*actions, legacy=False, faults=0, limit=1):
        flow = (GraphRecoveryFlow if legacy else ReasoningFlow)(config, max_replans=limit)
        preview = plan_for(flow.service, actions)
        check(preview["status"] in ("valid", "review_required"), "validation")
        policy = None
        if faults:
            inject_busy(flow.service, faults)
            policy = RecoveryPolicy((preview["plan"]["steps"][0]["id"],))
        grant = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True, recovery=policy)
        result = flow.start(preview["plan"], objective=preview["plan"]["objective"], approval=grant)
        return flow, result

    def capture(title, report):
        assessment = report["assessment"]
        stats = report["comparable"]
        check(not report["execution_authorized"] and not assessment["execution_authorized"], title)
        cases.append((title, report))
        ratio = f'{stats["counts"]["verified"]}/{stats["resolved_attempts"]}'
        print(f'{title:28} {assessment["status"]:10} '
              f'prior verified/resolved={ratio if stats["resolved_attempts"] else "-"}')

    def review(flow, pending, expected):
        check(pending["status"] == "review_required" and not pending["execution_authorized"], "review")
        change = pending["review"]["change"]
        check((change["field"], change["new"]) == expected, "fixture approval")
        return flow.resume(reviewed_sha256=pending["review_sha256"])

    # Historical examples come through the previous release, including real audited results.
    samples = [(DATA, ("target", "purchased")), (CODE, ("source", "total = sum([2, 4])")),
               (DOC, ("query", "return  window")), (TICKET, ("category", "item_return"))]
    original = None
    for action, expected in samples:
        for i in range(4):
            flow, pending = begin(action, legacy=i != 0)
            if i == 0 and action == TICKET:
                report = pending["graph"]["reasoning"]
                capture("Cross-domain evidence only", report)
                check(report["comparable"]["workflows"] == 0 and
                      report["related"][0]["counts"]["verified"] == 4 and
                      not report["assessment"]["advisory_strategy"], "no transfer")
            result = review(flow, pending, expected)
            check(result["verified"] and result["audit"]["status"] == "passed", "seed")
            if original is None:
                original = result["graph"]["incident_ids"][0]
        flow, pending = begin(action)
        report = pending["graph"]["reasoning"]
        capture(report["subject"]["domain"].replace("_", " ").title(), report)
        check(report["comparable"]["counts"]["verified"] == 4
              and report["assessment"]["advisory_strategy"] == report["subject"]["strategy"],
              "comparable prior workflows")
        declined = flow.decline()
        check(declined["status"] == "declined" and declined["calls"] == 1, "approval still required")

    early = reader.explain(original)
    check(early["window"]["workflows"] == 0 and early["assessment"]["status"] == "withheld",
          "no later evidence in earlier decisions")
    capture("First run replayed", early)

    flow, result = begin(MODULE, DOC, TICKET, DATA, limit=3)
    for i in (2, 3, 0):
        pending_report = result["graph"]["reasoning"]
        check(pending_report["comparable"]["counts"]["declined"] == 1
              and pending_report["comparable"]["resolved_attempts"] == 4,
              "no credit or penalty for decline")
        result = review(flow, result, samples[i][1])
    check(result["verified"] and result["calls"] == 7, "combined audited workflow")
    chain = reader.explain(result["graph"]["incident_ids"][0])
    check(len(chain["paths"]["downstream"]) == 2, "downstream evidence")
    capture("Four-domain sequence", chain)

    # Include a real partial run. A second failure stops the run after the first revision.
    flow, pending = begin(DOC, TICKET, limit=1)
    partial = review(flow, pending, samples[2][1])
    check(partial["reason"] == "replan_limit", "safe stop")
    flow, pending = begin(DOC)
    report = pending["graph"]["reasoning"]
    check("incomplete_verification" in report["assessment"]["reasons"]
          and report["comparable"]["counts"]["inconclusive"] == 1, "partial workflow")
    capture("Incomplete verification", report)
    flow.decline()

    for title, action in (("Missing evidence", SCOPE), ("Tied options", TIE)):
        flow, stopped = begin(action)
        check(stopped["status"] == "stopped", title)
        report = reader.explain(stopped["graph"]["incident_ids"][0])
        check(report["assessment"]["status"] == "withheld", title)
        capture(title, report)

    # Budget exhaustion has its own corroborating supervisor incident. Keep it
    # separate from the original tool failure and from incomplete revisions.
    for faults in (2, 1, 1, 1, 1, 1, 1):
        flow, result = begin(MODULE, faults=faults)
        check(result["verified"] == (faults == 1), "busy fixture")
    mixed = reader.explain(result["graph"]["incident_ids"][0])
    counts = mixed["comparable"]["counts"]
    check(counts["verified"] == 5 and counts["failed"] == 1 and
          "mixed_outcomes" in mixed["assessment"]["reasons"], "include older negative evidence")
    capture("Conflicting retry results", mixed)
    return dict(schema_version=1, kind="reasoning_experiment", ollama=False,
                fixture_approvals=True, simulated_busy_reads=True, execution_authorized=False,
                summary=reader.graph.summary(), examples=[dict(title=t, report=r) for t, r in cases])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 7B | Isolated tools, fixture approvals and simulated busy reads")
    with TemporaryDirectory() as folder:
        report = exercise(Path(folder).resolve())
    workspace = Config.from_env().workspace
    try:
        if args.report:
            with open_report(args.report, workspace) as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
                stream.write("\n")
        if args.html:
            save_view(args.html, workspace,
                      [(e["title"], e["report"]) for e in report["examples"]], demo=True)
    except (OSError, RuntimeError, ValueError):
        parser.error("Use new report paths outside the workspace")
    summary = report["summary"]
    print(f'PASS | {len(report["examples"])} checks, {summary["workflows"]} workflows, '
          f'{summary["cases"]} incidents. Active workspace unchanged.')


if __name__ == "__main__":
    main()
