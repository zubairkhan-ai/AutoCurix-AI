"""Four real local failures plus an inconclusive control in temporary storage."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from phoenix.config import Config
from phoenix.diagnostic_session import DiagnosticSession
from phoenix.domains import preview_tasks, repair_session
from phoenix.evidence import open_report
from phoenix.execution import ExecutionApproval
from phoenix.root_cause import RootCauseEngine


def require(condition, label):
    if not condition:
        raise RuntimeError(f"Unexpected demo result for {label}")


def exercise(root):
    config = Config(root)
    config.initialize()
    for directory in ("business", "documents"):
        (root / directory).mkdir()
    (root / "datasets/sales.csv").write_text(
        "units,Region,Renewed\n1,north,1\n2,south,0\n", encoding="utf-8")
    (root / "documents/terms.md").write_text("The delivery   window is five days.", encoding="utf-8")
    (root / "business/routing.json").write_text(json.dumps({
        "late_delivery": {"queue": "Support", "response_hours": 8}}), encoding="utf-8")
    diagnostic = DiagnosticSession(config)
    service = diagnostic.service

    def run(objective, capability, **arguments):
        task = {"source": objective, "capability": capability, "arguments": arguments}
        preview = preview_tasks(service, objective, [task])
        require(preview["status"] == "valid", capability + " planning")
        plan = preview["plan"]
        session = repair_session(service)
        result = session.start(plan, objective=objective, approval=ExecutionApproval(preview["plan_sha256"]))
        require(result["status"] == "failed", capability + " fixture")
        diagnostic.record("execution", result, plan)
        return session

    run("Train a classifier on sales.csv with target renewed", "train_classifier",
        file_name="sales.csv", target="renewed")
    run("Check Python syntax of total = (8 + 3", "check_python_syntax", source="total = (8 + 3")
    run("Search document terms.md for delivery window", "search_document",
        document="terms.md", query="delivery window")
    repair = run("Route ticket P-18 with category late-delivery", "route_ticket",
                 ticket="P-18", category="late-delivery")
    # Fixture approval only. Diagnosis never proposes, authorizes or resumes work.
    revision = repair.propose("late_delivery")
    require(revision["status"] == "review_required", "separate approval")
    diagnostic.record("repair_preview", revision)
    done = repair.resume(reviewed_sha256=revision["repair_sha256"])
    require(done["verified"] and done["steps"][0]["outcome"]["result"]["dispatched"] is False,
            "verified local routing")
    diagnostic.record("continuation", done, revision["remaining_plan"])
    run("Search document terms.md for return policy", "search_document",
        document="terms.md", query="return policy")
    saved = RootCauseEngine(service.executor.validator.registry).diagnose(diagnostic.snapshot())
    require(saved["summary"]["confirmed"] == 0, "redacted-only comparison")
    report = diagnostic.diagnose()
    expected = ["target_label_difference", "incomplete_expression", "phrase_difference",
                "category_label_difference", None]
    require([c["cause"] and c["cause"]["key"] for c in report["incidents"]] == expected,
            "failure mechanisms")
    require(report["summary"]["insufficient_evidence"] == 1 and not report["execution_authorized"],
            "abstention")
    require(any(a["key"] == "concurrent_revision" and a["verdict"] == "contradicted"
                for a in report["incidents"][3]["assessments"]), "unchanged policy")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 6D | Offline local fixtures, isolated workspace, no external actions")
    with TemporaryDirectory() as folder:
        report = exercise(Path(folder).resolve())
    descriptions = {
        "target_label_difference": "One header matched only after case or spacing comparison.",
        "incomplete_expression": "Parser and tokenizer located an open delimiter.",
        "phrase_difference": "Only the spacing-normalized search matched.",
        "category_label_difference": "One policy key differed by a hyphen or underscore.",
    }
    for case in report["incidents"]:
        explanation = (descriptions[case["cause"]["key"]] if case["cause"]
                       else "No match. Wording and document scope remain possible.")
        print(f"{case['domain']:<22} {case['status']:<23} {explanation}")
    print("Reviewed routing correction used identical policy bytes. No ticket sent.")
    if args.report:
        try:
            with open_report(args.report, Config.from_env().workspace) as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
                stream.write("\n")
        except (OSError, ValueError, RuntimeError):
            parser.error("Use a new .json file outside the workspace")
        print("Report saved to", args.report.resolve())
    print("PASS | Four checked mechanisms, one abstention. Redacted evidence alone confirmed none.")


if __name__ == "__main__":
    main()
