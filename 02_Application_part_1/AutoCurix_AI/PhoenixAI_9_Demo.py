"""Phase 9 controlled comparison. Independent histories, real local tools, fixture approvals."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, MODULE, TIE
from PhoenixAI_7C_Demo import begin, check, review
from PhoenixAI_8EF_Demo import approved, setup, single_class
from PhoenixAI_8C_Demo import prepare
from phoenix.adaptive_recovery import AdaptiveFlow
from phoenix.causal_cli import outputs, reserve
from phoenix.config import Config
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.execution import ExecutionApproval
from phoenix.experience import ExperienceSession
from phoenix.graph_maintenance import snapshot
from phoenix.reasoning_view import _PAGE, _text


def teach(cfg, case, *, dependent=False):
    actions = case.actions + ((MODULE,) if dependent else ())
    flow, current = begin(cfg, actions, flow_type=AdaptiveFlow)
    final = review(flow, current, case.changes[0])
    check(final["verified"] and final["adaptive"]["verified_effects"] == 1, "training evidence")


def probe(cfg, case):
    session = ExperienceSession(cfg)
    return session, session.preview(**prepare(session, case.actions))


def accept(session, pending, expected):
    scope = pending["review"]
    change = scope["change"]
    check((change["field"], change["new"]) == expected and not pending["execution_authorized"],
          "exact fixture review")
    return session.accept(reviewed_sha256=pending["review_sha256"],
                          approval=ExecutionApproval(scope["revised_plan_sha256"]))


def exercise(root):
    before, after = setup(root / "reactive"), setup(root / "preventive")
    rows = []
    for case in CASES[:4]:
        # Both histories see the same supervised learning examples. The held-out
        # workflow is never part of the history used to recommend its own edit.
        stages = []
        for n in range(5):
            session, current = probe(after, case)
            stats = current["experience"]
            check(stats["verified"] == n, "distinct history")
            stages.append(dict(prior=n, reason=current["reason"], contexts=stats["contexts"]))
            if n < 4:
                check(current["status"] == "withheld", "premature recommendation")
                for cfg in (before, after):
                    teach(cfg, case, dependent=n == 3)
        check(current["status"] == "review_required" and stats["matched"] == 3, "qualified lesson")
        base, pending = begin(before, case.actions, flow_type=AdaptiveFlow)
        baseline = review(base, pending, case.changes[0])
        graph = AdaptiveFlow(after).graph
        original = snapshot(graph).digest
        final = accept(session, current, case.changes[0])
        check(original == snapshot(graph).digest, "preventive success cannot teach itself")
        check(baseline["verified"] and final["status"] == "verified" and baseline["calls"] == 2
              and final["calls"] == 1, "paired checks")
        a, = baseline["audit"]["checks"]
        b, = final["workflow"]["audit"]["checks"]
        check(a["proof"] == b["proof"] == current["review"]["expected_proof"], "proof type")
        rows.append(dict(domain=case.name, history=stats, stages=stages, proof=a["proof"],
                         reactive=baseline["calls"], preventive=final["calls"]))
        print(f"{case.name:24} prior 0-3 withheld | 4 verified across 2 contexts | 2 -> 1 calls")
    checks = []

    def record(title, result, reason):
        check(result["reason"] == reason and not result["execution_authorized"], title)
        checks.append(dict(title=title, reason=reason))
        print(f"{title:34} {reason}")

    session, current = probe(after, CASES[1])
    record("Declined proposal", session.decline(), "operator_declined")
    record("Consumed review", accept(session, current, CASES[1].changes[0]), "no_pending_review")
    session, current = probe(after, CASES[3])
    path = after.workspace / "business/routing.json"
    path.write_bytes(path.read_bytes() + b"\n")
    record("Policy updated after review", accept(session, current, CASES[3].changes[0]), "stale_review")
    session = ExperienceSession(after)
    record("Ambiguous search", session.preview(**prepare(session, [TIE])), "no_unique_edit")
    path = after.workspace / "datasets/customers.csv"
    saved = path.read_bytes()
    single_class(after)
    record("One-class target", probe(after, CASES[0])[1], "insufficient_classes")
    # Exercise the earlier policy only in temporary storage to supply a real failed attempt.
    _, failed = approved(AutonomyFlow, after, CASES[0])
    check(not failed["verified"] and failed["calls"] == 2, "observed negative outcome")
    path.write_bytes(saved)
    record("Prior failed correction", probe(after, CASES[0])[1], "counterexample")
    check(probe(after, CASES[1])[1]["status"] == "review_required", "isolated negative feedback")
    chain = CASES[4]
    flow, current = begin(setup(root / "chain"), chain.actions, flow_type=AdaptiveFlow, limit=3)
    for change in chain.changes:
        current = review(flow, current, change)
    check(current["verified"] and current["audit"]["reused"] == 3 and current["calls"] == 7, "chain")
    return dict(schema_version=1, execution_authorized=False, pairs=rows, safeguards=checks,
                reactive_calls=sum(r["reactive"] for r in rows),
                preventive_calls=sum(r["preventive"] for r in rows), reused=current["audit"]["reused"])


def render(data):
    parts = [_PAGE.replace("Recovery evidence", "Experience learning"),
             '<main><small>AutoCurix AI / 09</small><h1>What did earlier failures teach us?</h1>',
             '<p>Matched local fixtures · Separate histories · Explicit fixture approvals</p>',
             '<div class="finding">']
    for label, value in (("Paired domains", len(data["pairs"])), ("Reactive calls", data["reactive_calls"]),
                         ("Preventive calls", data["preventive_calls"]), ("Safety checks", len(data["safeguards"]))):
        parts.append(f'<div><small>{label}</small><strong>{value}</strong></div>')
    parts.append('</div><aside><b>How to read these results</b><p>Each pair repeats a known failure. '
                 'Both paths verify the same proof type. The preventive path checks the current input '
                 'and requires separate approval before running a revised plan. Counts exclude learning, '
                 'static checks and review time. They do not measure latency or production accuracy.</p></aside>')
    for row in data["pairs"]:
        stats = row["history"]
        parts.append(f'<article><div class="heading"><h2>{_text(row["domain"]).title()}</h2>'
                     f'<b class="badge ok">Verified · {row["reactive"]} → {row["preventive"]} calls</b></div>'
                     f'<p>{_text(stats["strategy"])} · {_text(row["proof"])}</p><div class="finding">')
        for stage in row["stages"]:
            parts.append(f'<div><small>{stage["prior"]} prior</small><p>{_text(stage["reason"])}</p></div>')
        parts.append(f'</div><p>{stats["matched"]} matching workflows across a history with '
                     f'{stats["contexts"]} contexts. A successful preventive run adds no recovery credit.</p></article>')
    parts.append('<article><h2>When the system stopped</h2>')
    for test in data["safeguards"]:
        parts.append(f'<p><b>{_text(test["title"])}</b> · {_text(test["reason"])}</p>')
    parts.append(f'</article><aside>Existing four-domain workflow verified with {data["reused"]} '
                 'reused proofs and separate reviews.</aside></main></body></html>')
    return "".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    outputs(parser)
    args = parser.parse_args()
    with ExitStack() as stack:
        raw, page = reserve(stack, args, Config.from_env())
        with TemporaryDirectory() as td:
            data = exercise(Path(td))
        if raw:
            json.dump(data, raw, indent=2, allow_nan=False)
        if page:
            page.write(render(data))
    print("PASS | 4 paired domains, 6 safeguards and a supervised four-domain chain.")


if __name__ == "__main__":
    main()
