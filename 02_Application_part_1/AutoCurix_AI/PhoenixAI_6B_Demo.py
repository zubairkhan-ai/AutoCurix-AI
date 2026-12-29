"""Run isolated failures in four domains and a separately reviewed correction."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from phoenix.config import Config
from phoenix.domains import build_coordinator, preview_tasks, repair_session
from phoenix.evidence import EvidenceRecorder, open_report, write_report
from phoenix.execution import ExecutionApproval


EXAMPLES = Path(__file__).resolve().parent / "examples"


def require(condition, label):
    if not condition:
        raise RuntimeError(f"Unexpected demo outcome for {label}")


def exercise(root):
    config = Config(root)
    config.initialize()
    for folder, name in (("datasets", "customers.csv"), ("sources", "intake.py"),
                         ("documents", "handbook.md"), ("business", "routing.json")):
        (root / folder).mkdir(exist_ok=True)
        shutil.copyfile(EXAMPLES / name, root / folder / name)
    service = build_coordinator(config, use_memory=True)
    history = EvidenceRecorder(service.executor.validator.registry)

    def run(tasks, expected):
        request = " ".join(t["source"] for t in tasks)
        preview = preview_tasks(service, request, tasks)
        require(preview["status"] in ("valid", "review_required"), "fixture planning")
        history.record("preview", preview)
        session = repair_session(service)
        approval = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
        result = session.start(preview["plan"], objective=request, approval=approval)
        history.record("execution", result, preview["plan"])
        record = history.snapshot()["records"][-1]
        require(record["status"] == "failed" and len(record["events"]) == 1, expected)
        event, = record["events"]
        require(event["code"] == expected and event["category"] != "unknown", expected)
        print(f"{event['step_id']:<26} {event['category']:<9} {event['code']}  {event['facts']}")
        return session, record

    run([{"source": "Train a classifier on customers.csv with target absent",
          "capability": "train_classifier", "arguments": {"file_name": "customers.csv", "target": "absent"}}],
        "TARGET_NOT_FOUND")
    run([{"source": "Check Python syntax of total =", "capability": "check_python_syntax",
          "arguments": {"source": "total ="}}], "PYTHON_SYNTAX_ERROR")
    run([{"source": "Search document handbook.md for bicycles", "capability": "search_document",
          "arguments": {"document": "handbook.md", "query": "bicycles"}}], "QUERY_NOT_FOUND")

    tasks = json.loads((EXAMPLES / "domain_tasks.json").read_text(encoding="utf-8"))
    tasks.append({"source": "and then train a classifier on customers.csv with target purchased",
                  "capability": "train_classifier", "arguments": {"file_name": "customers.csv", "target": "purchased"}})
    session, first = run(tasks, "UNKNOWN_TICKET_CATEGORY")
    require(first["steps"][-1].get("impact") == "downstream", "dependency impact")
    print("Training skipped after a failed prerequisite. Reviewing a fixture correction.")
    revision = session.propose("returns")
    history.record("repair_preview", revision)
    require(revision["status"] == "review_required" and len(revision["reused"]) == 2, "repair review")
    final = session.resume(reviewed_sha256=revision["repair_sha256"])
    history.record("continuation", final, revision["remaining_plan"])
    corrected = history.snapshot()["records"][-1]
    require(corrected.get("resolution") == "verified_correction"
            and corrected["original_run_id"] == first["run_id"]
            and [s["capability"] for s in corrected["steps"]] == ["route_ticket", "train_classifier"]
            and final["steps"][0]["outcome"]["result"]["dispatched"] is False, "verified continuation")
    print("Two proofs reused. Local routing and classifier training verified. Nothing sent.")
    return history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 6B | Offline, real local failures and fixture approvals in temporary storage")
    with TemporaryDirectory() as temp:
        history = exercise(Path(temp).resolve())
    if args.report:
        try:
            with open_report(args.report, Config.from_env().workspace) as stream:
                write_report(stream, history)
        except (OSError, ValueError, RuntimeError):
            parser.error("Choose a new .json file outside the AutoCurix AI workspace")
        print("Report saved to", args.report.resolve())
    print("PASS | Four domain failures, dependency impact and verified correction.")


if __name__ == "__main__":
    main()
