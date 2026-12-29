"""Paired local checks on real supervised recoveries in a temporary workspace."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, DOC, FIX, MODULE, SCOPE, TICKET, TIE
from PhoenixAI_7C_Demo import begin, fixtures, review
from phoenix.causal_cli import outputs, reserve, write
from phoenix.causal_evidence import CausalFlow, CausalHistory
from phoenix.config import Config


def check(value, label):
    if not value:
        raise RuntimeError("Unexpected outcome during " + label)


def exercise(root):
    cfg = fixtures(root / "experiment")
    examples = []

    def capture(title, report, expected):
        rows = report["incidents"]
        check(report["status"] == "checked" and not report["execution_authorized"], title)
        check([r["verdict"] for r in rows] == expected, title)
        examples.append(dict(title=title, report=report))
        label = rows[0]["reason"]
        if rows[0]["contrast"]:
            label = rows[0]["contrast"]["condition"] + "  fail -> pass"
        print(f"{title:27} {expected[0]:17} {label}")

    names = ("Data Science", "Software Engineering", "Research Assistant", "Business Automation",
             "Four-domain sequence")
    for sample, title in zip(CASES[:5], names, strict=True):
        flow, current = begin(cfg, sample.actions, limit=3, flow_type=CausalFlow)
        for change in sample.changes:
            check(current["causal_evidence"]["counts"]["local_effect"] == 0, "pending review")
            current = review(flow, current, change)
        check(current["verified"] and current["audit"]["status"] == "passed", title)
        report = current["causal_evidence"]
        capture(title, report, ["local_effect"] * len(sample.changes))
    check(current["calls"] == 7 and len(report["incidents"]) == 3, "combined workflow")
    impacts = report["incidents"][0]["impact"]
    check([item["relation"] for item in impacts] == ["direct", "transitive"], "dependency trace")
    earlier = CausalHistory(cfg).explain(report["incidents"][0]["id"])
    capture("Reopened graph", earlier, ["association_only"])

    for faults in (1, 2):
        _, result = begin(cfg, [MODULE], faults=faults, flow_type=CausalFlow)
        check(result["verified"] is (faults == 1), "busy file")
        if faults == 1:
            capture("Verified retry", result["causal_evidence"], ["association_only"])
        else:
            capture("Retry budget exhausted", result["causal_evidence"], ["withheld", "withheld"])
    for label, action in (("Missing evidence", SCOPE), ("Tied alternatives", TIE)):
        _, stopped = begin(cfg, [action], flow_type=CausalFlow)
        capture(label, stopped["causal_evidence"], ["withheld"])
    flow, pending = begin(cfg, [DOC, TICKET], flow_type=CausalFlow)
    incomplete = review(flow, pending, FIX[0])
    check(incomplete["reason"] == "replan_limit", "partial correction")
    capture("Incomplete workflow", incomplete["causal_evidence"], ["withheld", "withheld"])

    flow, pending = begin(cfg, [TICKET], flow_type=CausalFlow)
    declined = flow.decline()
    check(declined["calls"] == 1 and declined["status"] == "declined", "decline")
    capture("Operator declined", declined["causal_evidence"], ["withheld"])
    flow, pending = begin(cfg, [TICKET], flow_type=CausalFlow)
    policy = cfg.workspace / "business/routing.json"
    policy.write_text(policy.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    changed = review(flow, pending, FIX[1])
    check(changed["reason"] == "artifact_changed" and changed["calls"] == 1, "policy edit")
    capture("Policy changed", changed["causal_evidence"], ["withheld"])
    return dict(schema_version=1, kind="causal_experiment", execution_authorized=False,
                fixture_approvals=True, simulated_busy_reads=True, ollama=False, examples=examples)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    outputs(parser)
    args = parser.parse_args()
    with ExitStack() as files:
        try:
            streams = reserve(files, args, Config.from_env())
        except (OSError, RuntimeError, ValueError):
            parser.error("Choose new .json and .html files outside the workspace")
        print("AutoCurix AI 8A | Isolated local tools, fixture approvals and simulated busy reads")
        with TemporaryDirectory() as folder:
            report = exercise(Path(folder).resolve())
        write(streams, report)
    print(f'PASS | {len(report["examples"])} checks across four domains. No changes to the active workspace.')


if __name__ == "__main__":
    main()
