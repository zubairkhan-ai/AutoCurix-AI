"""Exercise real four-domain tools, private fixture approvals and a temporary graph."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, DOC, FIX, MODULE, SCOPE, TICKET, TIE, fixtures, inject_busy, plan_for
from PhoenixAI_7C_Demo import begin, check, review
from phoenix.causal_cli import outputs, reserve
from phoenix.config import Config
from phoenix.execution import ExecutionApproval
from phoenix.strategy_selection_cli import write
from phoenix.strategy_selection import StrategyFlow


def exercise(root):
    cfg = fixtures(root / "isolated")
    entries = []

    def begin_case(actions, **kwargs):
        return begin(cfg, actions, flow_type=StrategyFlow, **kwargs)

    def capture(title, result, expected, *, verified=False, calls=None):
        report = result["strategy_selection"]
        routes = [r["route"] for r in report["reviews"]]
        check(result["verified"] is verified and not report["execution_authorized"], title)
        check(routes == expected and report["advice"]["recommendation"] is None, title)
        if calls is not None:
            check(report["calls"] == calls, title)
        entries.append(dict(title=title, report=report))
        route = " / ".join(routes) if routes else report["advice"]["route"]
        print(f"{title:35} {route}  |  {result['status']}")

    domains = ("Data Science", "Software Engineering", "Research Assistant", "Business Automation")
    for name, sample in zip(domains, CASES[:4], strict=True):
        change, = sample.changes
        # The fifth run includes a dependent static read. Varying
        # the evidence does not transfer successes between tools or contracts.
        for n in range(4):
            flow, pending = begin_case(sample.actions)
            decision = pending["strategy_selection"]["advice"]
            check(decision["history"]["current_verified"] == n, "pre-decision count")
            check(decision["recommendation"] is None, "early recommendation")
            final = review(flow, pending, change)
            check(final["verified"] and final["causal_evidence"]["counts"]["local_effect"] == 1, name)
            if n == 0:
                capture(name + " / first case", final, ["inspect_candidate"], verified=True, calls=2)
        flow, pending = begin_case(sample.actions + (MODULE,))
        decision = pending["strategy_selection"]["advice"]
        check(decision["reason"] == "limited_context_diversity", "one context only")
        final = review(flow, pending, change)
        check(final["verified"], "second context")
        if name == domains[0]:
            capture("Four repeats / one context", final, ["inspect_candidate"], verified=True, calls=3)
        flow, pending = begin_case(sample.actions)
        decision = pending["strategy_selection"]["advice"]
        check(decision["history"]["verified_contexts"] == 2 and
              decision["recommendation"]["option"] == pending["review"]["option"], "supported review")
        final = review(flow, pending, change)
        capture(name + " / supported", final, ["review_correction"], verified=True, calls=2)

    flow, current = begin_case(CASES[4].actions, limit=3)
    for change in FIX:
        current = review(flow, current, change)
    check(current["causal_evidence"]["counts"]["local_effect"] == 3, "verified chain")
    capture("Four-domain sequence", current, ["check_context", "check_context", "review_correction"],
            verified=True, calls=7)
    flow, pending = begin_case([TICKET])
    capture("Operator declined", flow.decline(), ["review_correction"], calls=1)
    for action, title, route in ((TIE, "Equally ranked phrases", "clarify_choice"),
                                 (SCOPE, "Missing evidence", "collect_evidence")):
        _, final = begin_case([action])
        check(final["strategy_selection"]["advice"]["route"] == route, title)
        capture(title, final, [], calls=1)

    document = cfg.workspace / "documents/guide.md"
    document.write_text("return  window\nreturn   window\nreturn   window\n", encoding="utf-8")
    flow, pending = begin_case([DOC])
    local = pending["strategy_selection"]["advice"]
    check(local["reason"] == "option_tradeoff" and local["history"]["quality"] == "corroborated",
          "tradeoff overrides good history")
    capture("Edit size vs citation count", flow.decline(), ["clarify_choice"], calls=1)
    document.write_text("return  window\n", encoding="utf-8")
    flow, pending = begin_case([DOC, TICKET])
    partial = review(flow, pending, FIX[0])
    check(partial["reason"] == "replan_limit", "incomplete workflow")
    flow, pending = begin_case([DOC])
    capture("Earlier incomplete workflow", flow.decline(), ["investigate_history"], calls=1)

    flow, pending = begin_case([TICKET])
    policy = cfg.workspace / "business/routing.json"
    policy.write_bytes(policy.read_bytes() + b"\n")
    final = review(flow, pending, FIX[1])
    check(final["reason"] == "artifact_changed", "policy change")
    capture("Changed policy after advice", final, ["review_correction"], calls=1)
    for faults in (1, 2):
        _, final = begin_case([MODULE], faults=faults)
        check(final["verified"] is (faults == 1), "controlled busy read")
    flow = StrategyFlow(cfg)
    inject_busy(flow.service, 1)
    preview = plan_for(flow.service, [MODULE])
    final = flow.start(preview["plan"], objective=preview["plan"]["objective"],
                       approval=ExecutionApproval(preview["plan_sha256"]))
    check(final["strategy_selection"]["advice"]["route"] == "investigate_history"
          and final["retries"] == 0, "no retry approval")
    capture("Conflicting retry evidence", final, [], calls=1)
    (cfg.workspace / "sources/intake.py").write_text("value = [1, 2", encoding="utf-8")
    _, final = begin_case([MODULE])
    check(final["reason"] == "manual_source_review", "manual inspection")
    capture("Manual module review", final, [], calls=1)
    return dict(schema_version=1, kind="strategy_experiment", execution_authorized=False,
                fixture_approvals=True, simulated_busy_reads=True, ollama=False, examples=entries,
                recorded_workflows=flow.graph.summary()["workflows"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    outputs(parser)
    args = parser.parse_args()
    with ExitStack() as stack:
        try:
            streams = reserve(stack, args, Config.from_env())
        except (ValueError, OSError, RuntimeError):
            parser.error("Choose new .json and .html paths outside the active workspace")
        print("AutoCurix AI 8B | Isolated history, local tools, fixture approvals and simulated busy reads")
        with TemporaryDirectory() as temp:
            data = exercise(Path(temp).resolve())
        write(streams, data)
    print(f"PASS | {len(data['examples'])} examples across four domains, "
          f"{data['recorded_workflows']} recorded workflows. Active workspace unchanged.")


if __name__ == "__main__":
    main()
