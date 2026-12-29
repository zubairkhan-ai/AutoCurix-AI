"""Offline demonstration. The approval decisions below belong only to the isolated fixtures."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from phoenix.config import Config
from phoenix.domains import build_coordinator, preview_tasks, repair_session
from phoenix.execution import ExecutionApproval


EXAMPLES = Path(__file__).resolve().parent / "examples"


def check(condition, detail):
    if not condition:
        raise RuntimeError(f"Unexpected demo result: {detail}")


def exercise(root):
    config = Config(root)
    for folder, filename in (("sources", "intake.py"), ("documents", "handbook.md"),
                             ("business", "routing.json")):
        (root / folder).mkdir()
        shutil.copyfile(EXAMPLES / filename, root / folder / filename)
    tasks = json.loads((EXAMPLES / "domain_tasks.json").read_text(encoding="utf-8"))
    request = " ".join(task["source"] for task in tasks)

    def begin():
        service = build_coordinator(config, use_memory=True)
        preview = preview_tasks(service, request, tasks)
        check(preview["status"] == "review_required", preview)
        session = repair_session(service)
        decision = ExecutionApproval(preview["plan_sha256"], dependencies_reviewed=True)
        initial = session.start(preview["plan"], objective=request, approval=decision)
        check(initial.get("route") == "request_ticket_category", initial)
        check(initial.get("repair", {}).get("choices") == ["delivery", "returns"], initial)
        return session, initial

    session, first = begin()
    code, research, ticket = first["steps"]
    check([r["status"] for r in first["steps"]] == ["succeeded", "succeeded", "failed"], first)
    symbols = code["outcome"]["result"]["symbols"]
    citation, = research["outcome"]["result"]["citations"]
    check([s["name"] for s in symbols] == ["SupportRequest", "make_ticket"], symbols)
    check(citation["line"] == 3 and "returns" in citation["quote"], citation)
    print("1. Software Engineering |", ", ".join(s["name"] for s in symbols), "| static inspection")
    print("2. Research Assistant   | handbook.md line", citation["line"], "|", citation["quote"])
    print("3. Business Automation  |", ticket["outcome"]["failure_code"], "| stopped for review")

    revised = session.propose("returns")
    check(len(revised.get("reused", [])) == 2 and len(revised["remaining_plan"]["steps"]) == 1, revised)
    denied = session.resume(reviewed_sha256=first["plan_sha256"])
    check(denied["reason"] == "repair_approval_required", denied)
    print("4. Approval check       | original approval rejected for the revision")
    final = session.resume(reviewed_sha256=revised["repair_sha256"])
    check(final.get("verified") and final["memory"]["resolution"] == "linked", final)
    check(final["repair"]["total_calls"] == 4 and len(final["steps"]) == 1, final)
    result = final["steps"][0]["outcome"]["result"]
    check(result["queue"] == "CustomerCare" and result["response_hours"] == 8
          and result["dispatched"] is False, result)
    print("5. Reviewed correction  | returns ->", result["queue"], "|", result["response_hours"],
          "hours | 2 proofs reused, 1 step repeated, nothing sent")

    fresh, repeat = begin()
    advice = repeat["memory"]["input"]
    check(advice.get("suggestion") == {"action": "review_field", "field": "category"}
          and repeat["repair"]["current"] == "retuns" and not repeat["verified"], repeat)
    print("6. Fresh coordinator    | previous verified fix found | review category, no substitution")
    pending = fresh.propose("returns")
    (root / "documents" / "handbook.md").write_text("New local guidance.\n", encoding="utf-8")
    stop = fresh.resume(reviewed_sha256=pending["repair_sha256"])
    check(stop.get("reason") == "artifact_changed", stop)
    print("7. Document changed     | old evidence rejected, execution stopped")
    return {"initial": first, "review": revised, "old_approval": denied, "corrected": final,
            "recurrence": repeat, "changed_input": stop}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI | Offline multi-domain workflow with fixture approvals and temporary history")
    with TemporaryDirectory() as temp:
        report = exercise(Path(temp).resolve())
    if args.report is not None:
        if args.report.suffix.lower() != ".json":
            parser.error("Use a new .json file")
        try:
            with args.report.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
        except OSError as exc:
            parser.error(str(exc))
        print("Saved", args.report.resolve())
    print("PASS | All 7 stages matched expectations.")


if __name__ == "__main__":
    main()
