"""Reproduce a real missing target and verify a single reviewed read-only continuation."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from phoenix.config import Config
from phoenix.coordination import RunBudget
from phoenix.execution import ExecutionApproval
from phoenix.repair_demo import build_session
from phoenix.validation_demo import validate_request


EXAMPLES = Path(__file__).resolve().parent / "examples"
WRITE = "task_1:clean_dataset"
READ = "task_2:train_classifier"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run_case(folder, case, *, interactive=False):
    config = Config(folder)
    config.initialize()
    data = folder / "datasets"
    (data / "invoices.csv").write_bytes((EXAMPLES / "customers.csv").read_bytes())
    output = data / "tidy.csv"
    file = EXAMPLES / "validation_preview.json"
    request = json.loads(file.read_bytes())["objective"]
    preview = validate_request(request, config=config, plan_file=file)
    require(preview["status"] == "review_required", "Unexpected initial review")
    plan = preview["plan"]
    require([(s["id"], s["arguments"], s["permission"]) for s in plan["steps"]] == [
        (WRITE, {"file_name": "invoices.csv", "output_name": "tidy.csv"}, "write"),
        (READ, {"file_name": "tidy.csv", "target": "paid"}, "read")], "Unrecognized demo plan")
    session = build_session(config, use_memory=True, budget=RunBudget(2 if case == "budget" else 3))
    first = session.start(plan, objective=request,
                          approval=ExecutionApproval(preview["plan_sha256"], (WRITE,), True))
    require(first["route"] == "request_target_correction" and not first["verified"],
            "Expected a genuine missing target")
    proof = first["steps"][0]["verification"]
    require(proof["status"] == "passed", "Cleaning did not pass independent verification")
    original = output.read_bytes()
    offer = first["repair"]
    expected = {"changed": "artifact_changed", "approval": "repair_approval_required",
                "budget": "call_budget_exceeded", "unknown": "unknown_correction_choice"}
    if case == "budget":
        result = offer
    else:
        require(offer["field"] == "target" and "purchased" in offer["choices"], "No valid field offer")
        # Only the scripted fixture supplies a correction automatically.
        if interactive:
            print("The classifier requested", repr(offer["current"]), "which was absent.")
            print("Available columns:", json.dumps(offer["choices"]))
            print("The intended target for this exercise is purchased.")
            replacement = input("Enter the corrected target or press Enter to cancel: ")
            if not replacement:
                raise SystemExit("Cancelled. No further call was made.")
            if replacement != "purchased":
                raise SystemExit("This exercise verifies the purchased target. No further call was made.")
        else:
            replacement = "nonexistent" if case == "unknown" else "purchased"
        review = session.propose(replacement)
        if case == "unknown":
            result = review
        else:
            require(review["status"] == "review_required" and not review["execution_authorized"],
                    "Expected a separate review")
            remaining, = review["remaining_plan"]["steps"]
            require(remaining["permission"] == "read" and remaining["capability"] == "train_classifier"
                    and remaining["arguments"] == {"file_name": "tidy.csv", "target": "purchased"},
                    "Unexpected remaining work")
            if case == "changed":
                output.write_bytes(original + b"\n")
            grant = None if case == "approval" else review["repair_sha256"]
            if interactive:
                print(json.dumps(review, indent=2))
                grant = input("Review the remaining read. Paste repair_sha256 to approve: ").strip()
            result = session.resume(reviewed_sha256=grant)
            if interactive and not result["verified"]:
                raise SystemExit("Stopped. " + result.get("reason", "Verification failed"))
    journal = [json.loads(line) for path in (folder / "logs").glob("execution_*.jsonl")
               for line in path.read_bytes().splitlines()]
    calls = [e["capability"] for e in journal if e["event"] == "step_started"]
    require(calls.count("clean_dataset") == 1, "Repeated write")
    if case == "corrected":
        require(result["verified"] and result["repair"]["total_calls"] == 3
                and result["steps"][0]["verification"]["code"] == "classification_holdout"
                and result["memory"]["resolution"] == "linked"
                and result["repair"]["reused"][0]["sha256"] == proof["sha256"]
                and calls.count("train_classifier") == 2 and output.read_bytes() == original,
                "Expected a verified correction without replay")
    else:
        require(result["status"] == "blocked" and result["reason"] == expected[case]
                and not result["execution_authorized"] and len(calls) == 2, "Unexpected continuation")
    return {"scenario": case, "initial_run": first["run_id"], "initial_failure": offer.get(
                "failure_code", first["steps"][1]["outcome"]["failure_code"]),
            "write_count": calls.count("clean_dataset"), "total_calls": len(calls),
            "corrected_run": result.get("run_id"), "verified": result["verified"],
            "outcome": result.get("reason", result.get("repair", {}).get("status")),
            "verification": result["steps"][0]["verification"] if result["verified"] else None,
            "memory": result.get("memory"), "artifact_unchanged": original == output.read_bytes()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interactive", action="store_true", help="Choose and approve the sample correction")
    parser.add_argument("--report", type=Path, help="New JSON evidence file")
    args = parser.parse_args()
    if args.report and (args.report.suffix.lower() != ".json" or args.report.exists()
                        or not args.report.parent.is_dir()):
        parser.error("Choose a new .json file in an existing directory")
    print("AutoCurix AI 6A | Real cleaning, failed training and corrected training")
    if args.interactive:
        print("Isolated sample. The demo approves the initial sample plan. You review the correction.")
    else:
        print("Isolated sample. The demonstration supplies the reviewed correction and approval.")
    print("Original target 'paid' is absent. Corrected target 'purchased' exists.\n")
    results = []
    for case in ("corrected", "approval", "unknown", "changed", "budget"):
        with TemporaryDirectory(prefix="phoenix_6a_") as folder:
            info = run_case(Path(folder).resolve(), case, interactive=args.interactive and case == "corrected")
        results.append(info)
        print(f"PASS  {case:<10} writes={info['write_count']}  calls={info['total_calls']}  "
              f"verified={info['verified']}  {info['outcome']}")
    print("\n5/5 expected outcomes. One verified correction and four safe stops.")
    if args.report:
        with args.report.open("x", encoding="utf-8") as out:
            json.dump({"mode": "offline", "approval": "interactive_correction" if args.interactive else "fixture",
                       "cases": results}, out, indent=2)
        print(f"Saved {args.report.resolve()}")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Demo cancelled.")
