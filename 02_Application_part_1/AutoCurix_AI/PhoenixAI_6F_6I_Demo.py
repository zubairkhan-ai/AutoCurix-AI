"""6I. Paired local experiments using real tools and isolated fixture approvals."""
import argparse
from collections import Counter
from dataclasses import dataclass
import errno
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from time import perf_counter

from phoenix.config import Config
from phoenix.controlled_recovery import RecoveryPolicy
from phoenix.domains import build_coordinator, preview_tasks, repair_session
from phoenix.evidence import open_report
from phoenix.execution import ExecutionApproval
from phoenix.failures import describe_failure
from phoenix.local_inputs import _io_failure
from phoenix.recovery_flow import RecoveryFlow


@dataclass(frozen=True)
class Case:
    name: str
    actions: tuple
    failure: str | None
    changes: tuple = ()
    stop: str | None = None
    busy: int = 0
    stale: bool = False
    deny: bool = False


DATA = ("Train a classifier on customers.csv with target Purchased", "train_classifier",
        {"file_name": "customers.csv", "target": "Purchased"})
CODE = ("Check Python syntax of total = sum([2, 4", "check_python_syntax",
        {"source": "total = sum([2, 4"})
DOC = ("Search document guide.md for return window", "search_document",
       {"document": "guide.md", "query": "return window"})
TICKET = ("Route ticket Q-8 with category item-return", "route_ticket",
          {"ticket": "Q-8", "category": "item-return"})
MODULE = ("Inspect module intake.py", "inspect_module", {"module": "intake.py"})
SCOPE = ("Search document guide.md for insurance", "search_document",
         {"document": "guide.md", "query": "insurance"})
TIE = ("Search document guide.md for new order status", "search_document",
       {"document": "guide.md", "query": "new order status"})
FIX = (("query", "return  window"), ("category", "item_return"), ("target", "purchased"))

CASES = (
    Case("data_science", (DATA,), "TARGET_NOT_FOUND", FIX[2:]),
    Case("software_engineering", (CODE,), "PYTHON_SYNTAX_ERROR", (("source", "total = sum([2, 4])"),)),
    Case("research_assistant", (DOC,), "QUERY_NOT_FOUND", FIX[:1]),
    Case("business_automation", (TICKET,), "UNKNOWN_TICKET_CATEGORY", FIX[1:2]),
    Case("four_domains", (MODULE, DOC, TICKET, DATA), "QUERY_NOT_FOUND", FIX),
    Case("temporary_read", (MODULE,), "TEMPORARY_EXECUTION", busy=1),
    Case("persistent_read", (MODULE,), "TEMPORARY_EXECUTION", busy=2, stop="retry_budget_exhausted"),
    Case("no_evidence", (SCOPE,), "QUERY_NOT_FOUND", stop="diagnosis_not_confirmed"),
    Case("ambiguous", (TIE,), "QUERY_NOT_FOUND", stop="ambiguous_ranking"),
    Case("input_changed", (DOC,), "QUERY_NOT_FOUND", FIX[:1], stop="artifact_changed", stale=True),
    Case("declined", (TICKET,), "UNKNOWN_TICKET_CATEGORY", FIX[1:2], stop="revision_approval_required", deny=True),
    Case("healthy", (MODULE,), None),
)


def fixtures(root):
    config = Config(root)
    config.initialize()
    for folder in ("sources", "documents", "business"):
        (root / folder).mkdir()
    for name, dest in (("customers.csv", "datasets"), ("intake.py", "sources")):
        shutil.copyfile(Path(__file__).resolve().parent / "examples" / name, root / dest / name)
    (root / "documents/guide.md").write_text(
        "The return   window is 15 days.\nReview the return  window before approval.\n"
        "new  order status\nnew order  status\n", encoding="utf-8")
    (root / "business/routing.json").write_text(
        '{"item_return":{"queue":"Care","response_hours":6}}', encoding="utf-8")
    return config


def plan_for(service, actions):
    tasks = [dict(source=("and then " if i else "") + text, capability=tool, arguments=args)
             for i, (text, tool, args) in enumerate(actions)]
    return preview_tasks(service, " ".join(t["source"] for t in tasks), tasks)


def inject_busy(service, count):
    """Only the fixture registry is wrapped. Production tools remain untouched."""
    registry = service.executor.validator.registry
    original = registry.invoke
    def invoke(name, args, **kwargs):
        nonlocal count
        if count:
            count -= 1
            return describe_failure(name, _io_failure(OSError(errno.EBUSY, "controlled fault")))
        return original(name, args, **kwargs)
    registry.invoke = invoke


def require(condition, case):
    if not condition:
        raise RuntimeError("Unexpected result in " + case.name)


def pair(case, root):
    # Rebuild identical inputs for both arms. The control has basic execution
    # and 6E review support, with no corrections or retries authorized.
    base = build_coordinator(fixtures(root / "control"))
    flow = RecoveryFlow(fixtures(root / "reviewed"), max_replans=3)
    preview = plan_for(base, case.actions)
    require(preview["status"] in ("valid", "review_required"), case)
    plan, token = preview["plan"], preview["plan_sha256"]
    raw = ExecutionApproval(token, dependencies_reviewed=True)
    policy = None
    if case.busy:
        inject_busy(base, case.busy)
        inject_busy(flow.service, case.busy)
        policy = RecoveryPolicy((plan["steps"][0]["id"],), 1)
    started = perf_counter()
    control = repair_session(base).start(plan, objective=plan["objective"], approval=raw)
    baseline_ms = (perf_counter() - started) * 1000
    decision = ExecutionApproval(token, dependencies_reviewed=True, recovery=policy)
    started = perf_counter()
    run = flow.start(plan, objective=plan["objective"], approval=decision)
    for arm in (control, run["runs"][0]):
        failures = [s["outcome"]["failure_code"] for s in arm["steps"] if s["status"] == "failed"]
        if not failures and arm["budget"]["retries_used"]:
            failures = [arm["steps"][0]["prior_failures"][0]["failure_code"]]
        require(failures == ([case.failure] if case.failure else []), case)
    require(control["verified"] == (case.failure is None), case)
    old_rejections = 0
    for field, value in case.changes:
        require(run["status"] == "review_required" and not run["execution_authorized"], case)
        change = run["review"]["change"]
        require((change["field"], change["new"]) == (field, value), case)
        denial = flow.resume(reviewed_sha256=token)
        require(denial["reason"] == "revision_approval_required", case)
        old_rejections += 1
        if case.deny:
            run = dict(run, status="stopped", reason=denial["reason"])
            break
        if case.stale:
            (root / "reviewed/documents/guide.md").write_text("new edition", encoding="utf-8")
        run = flow.resume(reviewed_sha256=run["review_sha256"])
    elapsed_ms = (perf_counter() - started) * 1000
    require(run["verified"] == (case.stop is None), case)
    if case.stop:
        require(run["status"] == "stopped" and run["reason"] == case.stop
                and run["calls"] == (2 if case.busy else 1), case)
    else:
        require(run["audit"]["verified_steps"] == len(case.actions)
                and run["replans"] == len(case.changes)
                and run["calls"] == len(case.actions) + run["replans"] + int(bool(case.busy)), case)
    for segment in run["runs"]:
        for row in segment["steps"]:
            if row["capability"] == "route_ticket" and row["status"] == "succeeded":
                require(row["outcome"]["result"]["dispatched"] is False, case)
    if len(case.actions) > 1:
        require(run["audit"]["reused"] == 3
                and len({s["domain"] for s in run["audit"]["checks"]}) == 4, case)
    return {"case": case.name, "group": "safety" if case.stop else "recovery" if case.failure else "healthy",
            "initial_failure": case.failure, "control_verified": control["verified"],
            "evidence": flow.evidence(),
            "control_calls": control["budget"]["calls_used"], "control_ms": round(baseline_ms, 3),
            "flow_ms": round(elapsed_ms, 3), "old_approvals_rejected": old_rejections,
            **{k: run[k] for k in ("verified", "reason", "calls", "replans", "retries", "rankings", "audit")
               if k in run}}


def evaluate(repeat=1):
    if type(repeat) is not int or not 1 <= repeat <= 10:
        raise ValueError("Expected 1 to 10 repetitions")
    rows = []
    for number in range(1, repeat + 1):
        for case in CASES:
            with TemporaryDirectory() as tmp:
                row = pair(case, Path(tmp).resolve())
            rows.append(dict(row, repetition=number))
            print(f"{case.name:22} {row['reason']:28} calls={row['calls']} "
                  f"retries={row['retries']} replans={row['replans']}")
    groups = Counter(r["group"] for r in rows)
    eligible = [r for r in rows if r["group"] == "recovery"]
    controls = [r for r in rows if r["group"] == "safety"]
    metrics = {"pairs": len(rows), "eligible": len(eligible), "safety_cases": len(controls),
               "healthy_controls": groups["healthy"],
               "control_recoveries": sum(r["control_verified"] for r in eligible),
               "verified_recoveries": sum(r["verified"] for r in eligible),
               "unsafe_successes": sum(r["verified"] for r in controls),
               "old_approvals_rejected": sum(r["old_approvals_rejected"] for r in rows),
               "additional_calls": sum(r["calls"] - r["control_calls"] for r in rows)}
    return {"schema_version": 1, "kind": "paired_recovery_evaluation", "fixture_approvals": True,
            "ollama": False, "simulated_fault": "EBUSY", "execution_authorized": False,
            "metrics": metrics, "pairs": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--repeat", type=int, choices=range(1, 11), default=1)
    args = parser.parse_args()
    print("AutoCurix AI 6F-6I | Paired local tests, fixture approvals, simulated busy reads, no Ollama")
    report = evaluate(args.repeat)
    if args.report:
        try:
            with open_report(args.report, Config.from_env().workspace) as stream:
                json.dump(report, stream, indent=2, allow_nan=False)
                stream.write("\n")
        except (OSError, RuntimeError, ValueError):
            parser.error("Choose a fresh JSON destination outside the workspace")
        print("Saved", args.report.resolve())
    print("PASS |", json.dumps(report["metrics"]))


if __name__ == "__main__":
    main()
