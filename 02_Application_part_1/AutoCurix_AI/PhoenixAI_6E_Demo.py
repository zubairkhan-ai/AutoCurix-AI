"""Demonstrate generated options with isolated data and separate fixture approvals."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from phoenix.config import Config
from phoenix.domains import preview_tasks, repair_session
from phoenix.evidence import open_report
from phoenix.execution import ExecutionApproval
from phoenix.recovery_strategies import StrategySession


EXAMPLES = Path(__file__).resolve().parent / "examples"


def require(condition, label):
    if not condition:
        raise RuntimeError(f"Unexpected demo result for {label}")


def exercise(root):
    config = Config(root)
    config.initialize()
    for folder in ("sources", "documents", "business"):
        (root / folder).mkdir()
    for source, dest in (("customers.csv", "datasets"), ("intake.py", "sources")):
        shutil.copyfile(EXAMPLES / source, root / dest / source)
    (root / "documents/guide.md").write_text(
        "The return   window is 15 days.\nReview the return  window before approval.", encoding="utf-8")
    (root / "business/routing.json").write_text(
        '{"item_return":{"queue":"Care","response_hours":6}}', encoding="utf-8")
    cases = []

    def run(actions, expected, *, keep=0):
        session = StrategySession(config)
        tasks = [dict(source=("and then " if n else "") + text, capability=name, arguments=args)
                 for n, (text, name, args) in enumerate(actions)]
        objective = " ".join(t["source"] for t in tasks)
        preview = preview_tasks(session.service, objective, tasks)
        require(preview["status"] in ("valid", "review_required"), "planning")
        workflow = repair_session(session.service)
        approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
        failed = workflow.start(preview["plan"], objective=objective, approval=approval)
        require(failed["status"] == "failed", "controlled failure")
        session.record("execution", failed, preview["plan"])
        report = session.strategies()
        case, = session.strategies(include_values=True)["incidents"]
        values = [item["proposed_value"] for item in case["options"]]
        require(values == expected and report["execution_authorized"] is False, "grounded options")
        print(f"{case['domain']:<21} {case['code']:<26} {values or 'withheld'}")
        row = {"suggestions": report, "reviewed_fixture_verified": False}
        cases.append(row)
        if not expected:
            require(case["status"] == "withheld", "inconclusive stop")
            return
        # The fixture operator independently selects an expected value. The
        # generator never calls propose or resume and cannot sign a revision.
        revised = workflow.propose(values[0])
        require(revised["status"] == "review_required" and not revised["execution_authorized"]
                and len(revised["reused"]) == keep, "separate review")
        rejected = workflow.resume(reviewed_sha256=preview["plan_sha256"])
        require(rejected["reason"] == "repair_approval_required", "old approval rejected")
        session.record("repair_preview", revised)
        done = workflow.resume(reviewed_sha256=revised["repair_sha256"])
        require(done.get("verified") is True, "verified correction")
        session.record("continuation", done, revised["remaining_plan"])
        require(session.strategies()["summary"]["options"] == 0, "withdraw stale suggestions")
        if keep:
            require(done["steps"][0]["outcome"]["result"]["dispatched"] is False
                    and done["steps"][1]["capability"] == "train_classifier"
                    and len(done["steps"]) == 2, "remaining operations")
        row.update(reviewed_fixture_verified=True, prior_proofs_reused=keep,
                   verified_reads=len(done["steps"]))

    run([("Train a classifier on customers.csv with target Purchased", "train_classifier",
          {"file_name": "customers.csv", "target": "Purchased"})], ["purchased"])
    run([("Check Python syntax of total = sum([2, 4", "check_python_syntax",
          {"source": "total = sum([2, 4"})], ["total = sum([2, 4])"])
    run([("Search document guide.md for return window", "search_document",
          {"document": "guide.md", "query": "return window"})], ["return   window", "return  window"])
    run([("Inspect module intake.py", "inspect_module", {"module": "intake.py"}),
         ("Search document guide.md for approval", "search_document",
          {"document": "guide.md", "query": "approval"}),
         ("Route ticket Q-8 with category item-return", "route_ticket",
          {"ticket": "Q-8", "category": "item-return"}),
         ("Train a classifier on customers.csv with target purchased", "train_classifier",
          {"file_name": "customers.csv", "target": "purchased"})], ["item_return"], keep=2)
    run([("Search document guide.md for insurance", "search_document",
          {"document": "guide.md", "query": "insurance"})], [])
    return {"kind": "strategy_demo", "schema_version": 1, "execution_authorized": False,
            "fixture_approvals": True, "scenarios": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 6E | Offline fixtures with separate approvals in temporary storage")
    with TemporaryDirectory() as tmp:
        report = exercise(Path(tmp).resolve())
    if args.report:
        try:
            with open_report(args.report, Config.from_env().workspace) as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
                stream.write("\n")
        except (OSError, ValueError, RuntimeError):
            parser.error("Use a new JSON file outside the workspace")
        print("Redacted demo report saved to", args.report.resolve())
    print("PASS | Five options, four separately reviewed corrections verified, one safe stop.")
    print("The four-domain workflow reused two proofs. No ticket was sent.")


if __name__ == "__main__":
    main()
