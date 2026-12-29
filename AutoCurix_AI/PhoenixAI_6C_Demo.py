"""Inspect competing explanations for the isolated Phase 6B workflow."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6B_Demo import exercise, require
from phoenix.config import Config
from phoenix.domains import build_coordinator
from phoenix.evidence import open_report
from phoenix.hypotheses import HypothesisEngine


def run(root):
    evidence = exercise(root).snapshot()
    catalog = build_coordinator(Config(root)).executor.validator.registry
    report = HypothesisEngine(catalog).generate(evidence)
    cases = report["incidents"]
    require(len(cases) == 4 and len({c["domain"] for c in cases}) == 4, "domain coverage")
    require(not report["execution_authorized"] and not report["diagnosis_confirmed"], "advisory scope")
    require(cases[-1]["follow_up"] == "verified_correction"
            and cases[-1]["downstream_skips"] == ["task_4:train_classifier"], "linked correction")
    for number, case in enumerate(cases, 1):
        require(len(case["candidates"]) >= 2, "alternatives")
        print(f"\n{number}. {case['domain']} | {case['code']} | {case['evidence_refs'][0]}")
        print("   Observed", case["facts"])
        if case["follow_up"] == "verified_correction":
            print("   The corrected step passed. Its original failure had blocked training.")
        for option in case["candidates"]:
            print("   Possible cause |", option["possibility"])
            print("   Check          |", option["check"])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    print("AutoCurix AI 6C | Offline workflow with temporary data and fixture approvals")
    with TemporaryDirectory() as temp:
        report = run(Path(temp).resolve())
    if args.report:
        try:
            with open_report(args.report, Config.from_env().workspace) as out:
                json.dump(report, out, allow_nan=False, indent=2)
                out.write("\n")
        except (OSError, ValueError, RuntimeError):
            parser.error("Choose a new JSON file outside the workspace")
        print("\nSaved", args.report.resolve())
    print("PASS | Four domains. Hypotheses remain unconfirmed. Analysis performed no repairs.")


if __name__ == "__main__":
    main()
