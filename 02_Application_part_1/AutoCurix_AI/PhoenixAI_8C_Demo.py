"""Controlled autonomy with real local tools and fixture approvals in a temporary workspace."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, DOC, MODULE, TICKET, TIE, fixtures, plan_for
from PhoenixAI_7C_Demo import begin, check, review
from phoenix.autonomy_cli import outputs, reserve, write
from phoenix.causal_evidence import CausalFlow
from phoenix.config import Config
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.execution import ExecutionApproval


def prepare(flow, actions):
    preview = plan_for(flow.service, actions)
    check(preview["status"] == "valid", "fixture plan")
    plan = preview["plan"]
    return dict(plan=plan, objective=plan["objective"], approval=ExecutionApproval(preview["plan_sha256"]))


def enroll(config, example):
    """Four human-reviewed fixture workflows. A dependent module creates context two."""
    for n in range(4):
        actions = example.actions + ((MODULE,) if n == 3 else ())
        flow, result = begin(config, actions, flow_type=CausalFlow)
        final = review(flow, result, example.changes[0])
        check(final["verified"] and final["audit"]["status"] == "passed", example.name)


def _fixture_approval(flow, args, change):
    preview = flow.preview_grant(**args)
    check(preview["status"] == "preapproval_required" and not preview["execution_authorized"], "preview")
    actual = preview["scope"]["change"]
    check((actual["field"], actual["new"]) == change, "exact fixture scope")
    return preview["grant_sha256"]


def exercise(root):
    config = fixtures(root / "isolated")
    guide = config.workspace / "documents/guide.md"
    guide.write_text("Review the return  window before approval.\nnew  order status\nnew order  status\n",
                     encoding="utf-8")
    rows = []

    def capture(title, result, mode, status, calls):
        r = result["autonomy"]
        check((r["mode"], result["status"], r["calls"]) == (mode, status, calls)
              and not r["execution_authorized"] and result["verified"] is (status == "verified")
              and r["automatic_calls"] == int(mode in ("automatic", "escalated")), title)
        print(f"{title:38} {mode:10} {status:10} calls={calls}  automatic={r['automatic_calls']}")
        rows.append(dict(title=title, report=r))

    # The first decision in each domain has no local support, even after other domains learned.
    for example in CASES[:4]:
        label = example.name.replace("_", " ").title()
        change = example.changes[0]
        flow = AutonomyFlow(config)
        args = prepare(flow, example.actions)
        digest = _fixture_approval(flow, args, change)
        pending = flow.start(**args, grant_sha256=digest)
        check(pending["status"] == "review_required" and pending["autonomy"]["prior_verified"] == 0,
              "no cross-domain authority")
        capture(label + " / first review", flow.decline(), "manual", "declined", 1)
        enroll(config, example)
        flow = AutonomyFlow(config)
        args = prepare(flow, example.actions)
        digest = _fixture_approval(flow, args, change)
        final = flow.start(**args, grant_sha256=digest)
        check(final["autonomy"]["contexts"] == 2 and final["autonomy"]["prior_verified"] == 4
              and final["autonomy"]["matches"] == 3 and final["audit"]["status"] == "passed", label)
        capture(label + " / approved", final, "automatic", "verified", 2)

    flow = AutonomyFlow(config)
    args = prepare(flow, [TICKET])
    pending = flow.start(**args)
    check(pending["autonomy"]["recommendation"] == "review_correction", "supported without grant")
    capture("History without approval", flow.decline(), "manual", "declined", 1)

    other = AutonomyFlow(config)
    capture("Grant replay in a new session", other.start(**args, grant_sha256=digest), "blocked", "blocked", 0)

    flow = AutonomyFlow(config)
    args = prepare(flow, [TICKET])
    digest = _fixture_approval(flow, args, CASES[3].changes[0])
    path = config.workspace / "business/routing.json"
    path.write_bytes(path.read_bytes() + b"\n")
    changed = flow.start(**args, grant_sha256=digest)
    check(changed["reason"] == "input_changed", "input identity")
    capture("Policy changed after approval", changed, "blocked", "blocked", 0)

    flow = AutonomyFlow(config)
    args = prepare(flow, [TIE])
    check(flow.preview_grant(**args)["reason"] == "no_unique_edit", "tie")
    tied = flow.start(**args)
    check(tied["reason"] == "ambiguous_ranking", "ranking")
    capture("Two equally ranked phrases", tied, "stopped", "stopped", 1)

    chain = CASES[4]
    flow, current = begin(config, chain.actions, flow_type=AutonomyFlow, limit=3)
    for change in chain.changes:
        check(current["autonomy"]["mode"] == "manual", "separate review")
        current = review(flow, current, change)
    check(current["audit"]["reused"] == 3 and current["replans"] == 3, "protected prefix")
    capture("Four domains / three reviews", current, "manual", "verified", 7)

    # Fail the second tool invocation only. There is no third attempt.
    flow = AutonomyFlow(config)
    args = prepare(flow, [DOC])
    digest = _fixture_approval(flow, args, CASES[2].changes[0])
    registry = flow.service.executor.validator.registry
    invoke = registry.invoke

    def fault(name, arguments, **kwargs):
        if arguments.get("query") == CASES[2].changes[0][1]:
            raise OSError("isolated second-call fault")
        return invoke(name, arguments, **kwargs)

    registry.invoke = fault
    failed = flow.start(**args, grant_sha256=digest)
    check(failed["retries"] == 0 and failed["replans"] == 1, "bounded failure")
    capture("Correction failed / no retry", failed, "escalated", "stopped", 2)

    flow = AutonomyFlow(config)
    args = prepare(flow, [DOC])
    digest = _fixture_approval(flow, args, CASES[2].changes[0])
    pending = flow.start(**args, grant_sha256=digest)
    check(pending["autonomy"]["recommendation"] == "investigate_history", "negative feedback")
    capture("Prior failure vetoes automation", flow.decline(), "manual", "declined", 1)
    return dict(schema_version=1, kind="autonomy_experiment", execution_authorized=False,
                fixture_approvals=True, simulated_second_call_failure=True, ollama=False,
                recorded_workflows=flow.graph.summary()["workflows"], examples=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    outputs(parser)
    args = parser.parse_args()
    with ExitStack() as stack:
        try:
            streams = reserve(stack, args, Config.from_env())
        except (OSError, ValueError, RuntimeError):
            parser.error("Choose new .json and .html paths outside the active workspace")
        print("AutoCurix AI 8C | Local tools, temporary history, fixture approvals and one simulated call failure")
        with TemporaryDirectory() as temp:
            data = exercise(Path(temp).resolve())
        write(streams, data)
    print(f"PASS | {len(data['examples'])} cases, 4 verified automatic corrections, "
          f"{data['recorded_workflows']} recorded workflows. Active workspace unchanged.")


if __name__ == "__main__":
    main()
