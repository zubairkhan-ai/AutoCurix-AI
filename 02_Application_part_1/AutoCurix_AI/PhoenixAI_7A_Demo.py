"""Run isolated AFKG experiments. Save a redacted report or an offline graph view."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import (CODE, DATA, DOC, MODULE, SCOPE, TICKET, TIE, fixtures,
                                 inject_busy, plan_for)
from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.evidence import open_report
from phoenix.execution import ExecutionApproval
from phoenix.failure_graph import FailureGraph, GraphRecoveryFlow
from phoenix.failure_ontology import RELATIONS
from phoenix.graph_view import save_view


def check(condition, label):
    if not condition:
        raise RuntimeError("Unexpected demo result for " + label)


def exercise(root):
    config = fixtures(root)
    traces = []

    def run(label, actions, expected, *, deny=False, busy=0):
        flow = GraphRecoveryFlow(config, max_replans=3)
        preview = plan_for(flow.service, actions)
        check(preview["status"] in ("valid", "review_required"), label)
        retry = None
        if busy:
            inject_busy(flow.service, busy)
            retry = RecoveryPolicy((preview["plan"]["steps"][0]["id"],), 1)
        grant = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True, recovery=retry)
        result = flow.start(preview["plan"], objective=preview["plan"]["objective"], approval=grant)
        matches = []
        for field, value in expected:
            check(result["status"] == "review_required" and not result["execution_authorized"], label)
            change = result["review"]["change"]
            check((change["field"], change["new"]) == (field, value), label)
            matches.extend(result["graph"]["matches"])
            if deny:
                result = flow.decline()
                break
            result = flow.resume(reviewed_sha256=result["review_sha256"])
        graph = result["graph"]
        check(graph["status"] == "recorded", label)
        # Reopen on every read. No reference to the original session is required.
        reopened = FailureGraph(config)
        trace = reopened.trace(graph["incident_ids"][0])
        check([x["id"] for x in trace["incidents"]] == graph["incident_ids"], label)
        trace.update(label=label, prior_matches=matches, calls=result["calls"], status=result["status"])
        traces.append(trace)
        print(f"{label:24} {result['status']:10} prior matches={len(matches)}  "
              f"incidents={len(trace['incidents'])}  calls={result['calls']}")
        return trace

    target = ("target", "purchased")
    category = ("category", "item_return")
    phrase = ("query", "return  window")
    data = run("Data Science", (DATA,), [target])
    run("Software Engineering", (CODE,), [("source", "total = sum([2, 4])")])
    run("Research Assistant", (DOC,), [phrase])
    business = run("Business Automation", (TICKET,), [category])
    check(all(t["incidents"][0]["outcome"] == "verified_revision" for t in traces), "domains")
    analogy, = business["prior_matches"]
    check(analogy["cross_domain"] and analogy["matched_on"] == ["mechanism"]
          and analogy["id"] == data["focus"] and not analogy["execution_authorized"], "analogy")
    combined = run("Four-domain sequence", (MODULE, DOC, TICKET, DATA), [phrase, category, target])
    check(combined["status"] == "verified" and combined["calls"] == 7
          and [c["step"].split(":")[0] for c in combined["incidents"]] == ["task_2", "task_3", "task_4"]
          and all(c["verification"] for c in combined["incidents"])
          and len(combined["incidents"][0]["blocked"]) == 2, "revised step identities")
    declined = run("Prior solution declined", (TICKET,), [category], deny=True)
    check(declined["prior_matches"][0]["verified_strategy"] == "use_observed_policy_key"
          and not declined["incidents"][0]["attempted"] and declined["calls"] == 1, "no auto approval")
    for label, task in (("Insufficient evidence", SCOPE), ("Tied candidates", TIE)):
        case, = run(label, (task,), [])["incidents"]
        check(case["outcome"] == "stopped" and case["verification"] is None, label)
        if task == SCOPE:
            check(case["cause"] is None, label)
    transient = run("Temporary busy read", (MODULE,), [], busy=1)
    check(transient["incidents"][0]["outcome"] == "verified_retry", "bounded retry")
    exhausted = run("Persistent busy read", (MODULE,), [], busy=2)
    check([c["code"] for c in exhausted["incidents"]] ==
          ["TEMPORARY_EXECUTION", "retry_budget_exhausted"]
          and all(c["verification"] is None for c in exhausted["incidents"]), "budget")
    reopened = FailureGraph(config)
    for trace in traces:
        for event in trace["incidents"]:
            event["similar"] = reopened.similar(event["id"])
    counts = reopened.summary()
    check(len(counts["domains"]) == 4 and counts["cases"] == 13 and counts["workflows"] == 10,
          "persistent counts")
    check(sum(row["verified_recoveries"] for row in counts["domains"]) == 8, "verified outcomes")
    return dict(schema_version=1, kind="failure_graph_demo", fixture_approvals=True, ollama=False,
                simulated_busy_reads=True, execution_authorized=False, summary=counts,
                relations=RELATIONS, workflows=traces)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--html", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 7A | Local failure knowledge graph, fixture approvals, simulated busy reads")
    with TemporaryDirectory() as folder:
        report = exercise(Path(folder).resolve())
    workspace = Config.from_env().workspace
    try:
        if args.report:
            with open_report(args.report, workspace) as stream:
                json.dump(report, stream, allow_nan=False, indent=2)
                stream.write("\n")
            print("Saved", args.report.resolve())
        if args.html:
            save_view(args.html, workspace, report)
            print("Saved", args.html.resolve())
    except (OSError, ValueError, RuntimeError):
        parser.error("Choose new .json and .html destinations outside the workspace")
    counts = report["summary"]
    print(f"PASS | {counts['workflows']} workflows, {counts['cases']} incidents, "
          f"{counts['nodes']} nodes, {counts['edges']} edges, 8 verified recoveries.")
    print("Demo history was isolated. No changes to your active graph.")


if __name__ == "__main__":
    main()
