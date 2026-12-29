"""Compare current recovery alternatives using temporary local inputs and explicit fixture reviews."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, DOC, TIE, SCOPE, MODULE, TICKET, DATA, FIX
from PhoenixAI_7C_Demo import begin, check, fixtures, review
from PhoenixAI_8C_Demo import enroll
from phoenix.alternatives_cli import outputs, reserve, write
from phoenix.config import Config
from phoenix.recovery_alternatives import AlternativeFlow


def exercise(root):
    cfg = fixtures(root / "isolated")
    guide = cfg.workspace / "documents/guide.md"
    original = guide.read_bytes()
    rows = []

    def start(tasks, limit=1):
        return begin(cfg, tasks, flow_type=AlternativeFlow, limit=limit)

    def record(title, result, status, calls, routes):
        r = result["alternatives"]
        panels = r["comparisons"]
        check(r["workflow_status"] == status and r["calls"] == calls and not r["execution_authorized"]
              and [p["route"] for p in panels] == routes, title)
        if status == "verified":
            check(r["workflow_verified"] and result["audit"]["status"] == "passed"
                  and all(p["outcome"] == "verified_local_effect" for p in panels), title)
        rows.append(dict(title=title, report=r))
        print(f"{title:38} {status:10} calls={calls}  {', '.join(routes)}")

    for sample in CASES[:4]:
        title = sample.name.replace("_", " ").title()
        if sample.name == "research_assistant":
            guide.write_text("The return  window is 15 days.", encoding="utf-8")
        flow, pending = start(sample.actions)
        check(pending["calls"] == 1 and len(pending["local_options"]) == 1, title)
        record(title, review(flow, pending, sample.changes[0]), "verified", 2, ["inspect"])

    guide.write_bytes(original)
    flow, pending = start([DOC])
    panel = pending["alternatives"]["comparisons"][0]
    check(panel["frontier"] == [1, 2] and panel["pairs"][0]["shared"] == 0, "citation identity")
    record("Different lines / declined", flow.decline(), "declined", 1, ["clarify"])

    _, tied = start([TIE])
    check(tied["reason"] == "ambiguous_ranking" and len(tied["local_options"]) == 2, "tie")
    record("Tied phrases / no approval", tied, "stopped", 1, ["clarify"])
    _, missing = start([SCOPE])
    record("Missing evidence", missing, "stopped", 1, ["collect_evidence"])

    guide.write_text("return   window and return  window\nreturn  window\n", encoding="utf-8")
    flow, pending = start([DOC])
    panel = pending["alternatives"]["comparisons"][0]
    check(panel["frontier"] == [2] and panel["pairs"][0]["shared"] == 1, "coverage")
    record("Same lines plus one", review(flow, pending, FIX[0]), "verified", 2, ["inspect"])

    guide.write_text("return  window\nreturn   window\nreturn   window\n", encoding="utf-8")
    flow, pending = start([DOC])
    check(len(pending["alternatives"]["comparisons"][0]["frontier"]) == 2, "tradeoff")
    record("More hits on different lines", flow.decline(), "declined", 1, ["clarify"])

    guide.write_text("The return  window is 15 days.", encoding="utf-8")
    flow, pending = start([MODULE, DOC, TICKET, DATA], 3)
    for change in FIX:
        pending = review(flow, pending, change)
    check(pending["audit"]["reused"] == 3, "reuse")
    record("Four domains / separate reviews", pending, "verified", 7, ["inspect"] * 3)

    enroll(cfg, CASES[3])
    flow, pending = start([TICKET])
    check(pending["alternatives"]["comparisons"][0]["prior"]["matching_verified"] >= 1, "match")
    record("History supports review", flow.decline(), "declined", 1, ["supported_review"])

    flow, pending = start([TICKET])
    policy = cfg.workspace / "business/routing.json"
    policy.write_bytes(policy.read_bytes() + b"\n")
    stopped = review(flow, pending, FIX[1])
    check(stopped["reason"] == "artifact_changed", "changed policy")
    record("Changed input after comparison", stopped, "stopped", 1, ["supported_review"])

    (cfg.workspace / "datasets/customers.csv").write_text(
        "score,purchased\n1,1\n2,1\n3,1\n4,1\n", encoding="utf-8")
    flow, pending = start([DATA])
    check(not pending["local_options"], "single class")
    record("Existing target / one class", flow.decline(), "declined", 1, ["no_viable_option"])

    module = cfg.workspace / "sources/intake.py"
    module.write_text("value = [1, 2", encoding="utf-8")
    _, failed = start([MODULE])
    check(module.read_text(encoding="utf-8") == "value = [1, 2", "no file edit")
    record("Broken module / manual review", failed, "stopped", 1, ["manual_source_review"])
    return dict(schema_version=1, kind="alternative_experiment", fixture_approvals=True, ollama=False,
                execution_authorized=False, examples=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    outputs(parser)
    args = parser.parse_args()
    with ExitStack() as stack:
        try:
            streams = reserve(stack, args, Config.from_env())
        except (OSError, ValueError, RuntimeError):
            parser.error("Use fresh .json and .html paths outside the workspace")
        print("AutoCurix AI 8D | Real local tools, temporary history and fixture approvals")
        with TemporaryDirectory() as folder:
            data = exercise(Path(folder).resolve())
        write(streams, data)
    print(f"PASS | {len(data['examples'])} cases across four domains. No tool dispatch by the comparison layer.")


if __name__ == "__main__":
    main()
