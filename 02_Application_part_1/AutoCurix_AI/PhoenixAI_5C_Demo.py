"""Offline comparison with a real classifier, simulated busy reads and a virtual clock."""
import argparse
import errno
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.coordination_demo import build_coordinator
from phoenix.dependencies import infer_dependencies
from phoenix.execution import ExecutionApproval
from phoenix.planning import PlanningEngine


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def preview(service, target):
    registry = service.executor.validator.registry
    catalog = {item["name"]: item for item in registry.discover()}
    text = f"Train a classifier on survey.csv with target {target}"
    local = PlanningEngine(registry).plan({
        "status": "understood", "objective": text, "domains": ["data_science"],
        "constraints": [], "questions": [], "capabilities": [{
            "domain": "data_science", "name": "train_classifier", "permission": "read",
            "entities": {"file_name": "survey.csv", "target": target}, "missing_arguments": []}]})
    step, = local["steps"]
    plan = infer_dependencies({
        **local, "tasks": [{"id": "task_1", "source": text, "status": "planned"}],
        "steps": [{**step, "id": "task_1:train_classifier", "task_id": "task_1"}]},
        catalog=catalog, roles=service.executor.validator.roles)
    report = service.executor.validator.validate(plan, objective=text)
    check(report["status"] == "valid" and not report["execution_authorized"], "Preview rejected")
    reviewed, = report["plan"]["steps"]
    check(reviewed["capability"] == "train_classifier" and reviewed["permission"] == "read"
          and reviewed["arguments"] == {"file_name": "survey.csv", "target": target},
          "Unexpected demo step")
    return plan, report["plan_sha256"]


def attempt(config, label, *, memory=True, busy_ms=350, target="purchased", resolves=None, limit=2):
    # Rebuild every service. Only the SQLite file persists learning between calls.
    service = build_coordinator(config, use_memory=memory)
    plan, digest = preview(service, target)
    waits = []
    service.clock = lambda: sum(waits) / 1000
    service.sleeper = lambda delay: waits.append(round(delay * 1000))
    policy = RecoveryPolicy((plan["steps"][0]["id"],), limit) if limit else None
    approval = ExecutionApproval(digest, recovery=policy)
    source = config.workspace / "datasets" / "survey.csv"
    original_read = Path.read_bytes

    def read(path):
        if path == source and sum(waits) < busy_ms:
            raise OSError(errno.EBUSY, "Controlled test condition")
        return original_read(path)

    with patch.object(Path, "read_bytes", read):
        result = service.execute(plan, objective=plan["objective"], approval=approval, resolves=resolves)
    check(result.get("execution_authorized") is True, "Unexpected execution block")
    step, = result["steps"]
    if result["verified"]:
        check(step["verification"] == {"status": "passed", "code": "classification_holdout"},
              "Classifier verification missing")
    info = result.get("memory", {})
    timing = info.get("timing", {})
    print(f"{label:<19} prior={timing.get('prior_runs', '-')}  waits_ms={str(waits):<11} "
          f"retries={result['budget']['retries_used']}  verified={result['verified']}  "
          f"route={result['route']}  {timing.get('reason', info.get('observation', ''))}")
    return {"case": label, "run_id": result["run_id"], "waits_ms": waits,
            "verified": result["verified"], "memory": info, "route": result["route"],
            "retries": result["budget"]["retries_used"], "verification": step.get("verification")}


def demonstrate(folder):
    config = Config(Path(folder).resolve())
    config.initialize()
    source = Path(__file__).resolve().parent / "examples" / "customers.csv"
    (config.workspace / "datasets" / "survey.csv").write_bytes(source.read_bytes())
    print("AutoCurix AI 5C | Real training and verification, simulated 350 ms busy file and virtual time")
    print("Fresh coordinator per run. All data and history stay in a temporary workspace.\n")
    baseline = attempt(config, "Memory OFF", memory=False)
    warmup = [attempt(config, f"Learning {i}") for i in range(1, 4)]
    learned = attempt(config, "Memory ON")
    for index, row in enumerate([baseline, *warmup]):
        check(row["verified"] and row["waits_ms"] == [200, 400] and row["retries"] == 2,
              "Baseline did not match the controlled fault")
        if index:
            check(row["memory"]["timing"]["prior_runs"] == index - 1, "History mismatch")
    check(learned["verified"] and learned["waits_ms"] == [400] and learned["retries"] == 1
          and learned["memory"]["timing"]["late_recoveries"] == 3, "Learning check failed")
    print("Same simulated fault and retry limit. Two retries became one.\n")
    limit = attempt(config, "Still busy", busy_ms=3000, limit=1)
    check(not limit["verified"] and limit["retries"] == 1 and limit["route"] == "review_budget"
          and limit["memory"]["observation"] == "exhausted", "Retry limit was lost")
    denied = attempt(config, "No retry approval", limit=0)
    check(not denied["verified"] and denied["retries"] == 0 and not denied["waits_ms"],
          "Unexpected retry")
    print("\nReal missing target, separately reviewed correction and recurrence")
    failure = attempt(config, "Wrong target", busy_ms=0, target="absent")
    fixed = attempt(config, "Corrected target", busy_ms=0, resolves=failure["run_id"])
    again = attempt(config, "New wrong target", busy_ms=0, target="unknown")
    hint = again["memory"]["input"]
    check(failure["route"] == again["route"] == "request_target_correction"
          and fixed["verified"] and fixed["memory"]["resolution"] == "linked"
          and hint["verified_corrections"] == 1 and hint["suggestion"]["field"] == "target"
          and again["retries"] == 0 and not again["verified"], "Correction check failed")
    print("Prior verified fix found. Review the target field. No value was substituted.")
    return [baseline, *warmup, learned, limit, denied, failure, fixed, again]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Optional new JSON evidence file")
    args = parser.parse_args()
    if args.report and (args.report.suffix.lower() != ".json" or args.report.exists()
                        or not args.report.parent.is_dir()):
        parser.error("Choose a new .json file in an existing folder")
    with TemporaryDirectory(prefix="phoenix_5c_") as folder:
        cases = demonstrate(folder)
    if args.report:
        with args.report.open("x", encoding="utf-8") as out:
            json.dump({"mode": "offline", "simulated": ["busy reads", "time"],
                       "cases": cases}, out, indent=2)
        print(f"Saved {args.report.resolve()}")
    print(f"PASS | {len(cases)} controlled runs matched expectations, including safe stops.")


if __name__ == "__main__":
    main()
