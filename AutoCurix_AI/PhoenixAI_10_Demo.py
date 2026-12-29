"""Phase 10 • Local goals, isolated history, explicit fixture decisions and real proofs."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, MODULE, TIE, plan_for
from PhoenixAI_7C_Demo import check
from PhoenixAI_8C_Demo import enroll
from PhoenixAI_8EF_Demo import setup
from phoenix.causal_cli import outputs, reserve
from phoenix.config import Config
from phoenix.domains import build_coordinator
from phoenix.goals import GoalSession, RunBudget
from phoenix.reasoning_view import _PAGE, _text

# Intentionally unordered. The join requires two separately verified parents.
GRAPH = [("route", CASES[3].actions, ["research", "model"]),
         ("model", CASES[0].actions, ["syntax"]),
         ("research", CASES[2].actions, []),
         ("syntax", CASES[1].actions, [])]
CHANGES = {n: CASES[i].changes[0] for n, i in zip(
    ("model", "syntax", "research", "route"), range(4), strict=True)}


def inputs(cfg, specs):
    service = build_coordinator(cfg)
    plans = {n: plan_for(service, actions)["plan"] for n, actions, _ in specs}
    goals = [dict(id=n, objective=plans[n]["objective"], after=after) for n, _, after in specs]
    return goals, plans


def board_for(cfg, specs=GRAPH, **options):
    goals, plans = inputs(cfg, specs)
    return GoalSession(cfg, goals, plans=plans, **options)


def start(board):
    v = board.preview()
    return board.start(v["approval_sha256"], dependencies_reviewed=v["scope"]["dependencies_review_required"])


def decide(board, result, expected=None):
    review = result["review"]
    proposal = review["body"]["change"]
    if expected:
        change = proposal["change"]
        check((change["field"], change["new"]) == expected, "unexpected fixture edit")
    return board.decide(review["review_sha256"], accept=expected is not None,
                        revised_plan_sha256=proposal["revised_plan_sha256"] if expected else None)


def exercise(root):
    rows = []

    def record(title, result, status, calls):
        check(result["status"] == status and result["calls"] == calls and result["review"] is None
              and not result["execution_authorized"] and sum(g["calls"] for g in result["goals"]) == calls, title)
        rows.append(dict(title=title, **result))
        print(f"{title:38} {status:10} calls={calls}")

    for warm in (False, True):
        cfg = setup(root / ("warm" if warm else "cold"))
        if warm:
            for example in CASES[:4]:
                enroll(cfg, example)
        board = board_for(cfg)
        result = start(board)
        for name in board.preview()["scope"]["order"]:
            body = result["review"]["body"]
            check(body["goal"] == name and body["kind"] == ("preventive" if warm else "repair"), name)
            result = decide(board, result, CHANGES[name])
        check(all(len(g["proofs"]) == 1 for g in result["goals"]), "four proofs")
        record("With prior experience" if warm else "First encounter", result, "verified", 4 if warm else 8)

    cfg = setup(root / "branches")
    branch = [("blocked_child", CASES[0].actions, ["search"]),
              ("independent", (MODULE,), []), ("search", (TIE,), [])]
    result = start(board_for(cfg, branch))
    check([g["status"] for g in result["goals"]] == ["blocked", "verified", "stopped"], "isolation")
    record("Ambiguity isolates one branch", result, "partial", 2)

    board = board_for(cfg, [("chain", CASES[4].actions, [])])
    result = start(board)
    for expected in CASES[4].changes:
        result = decide(board, result, expected)
    check(board.results()["chain"]["audit"]["reused"] == 3, "retained proofs")
    record("Replan remaining steps", result, "verified", 7)

    board = board_for(cfg, [("module", (MODULE,), []), ("route", CASES[3].actions, ["module"])])
    pending = start(board)
    path = cfg.workspace / "sources/intake.py"
    path.write_bytes(path.read_bytes() + b"\n")
    result = decide(board, pending, CHANGES["route"])
    check(result["goals"][0]["status"] == "stale", "stale proof")
    record("Prerequisite changed at review", result, "stopped", 2)

    board = board_for(cfg, [("syntax", CASES[1].actions, []), ("module", (MODULE,), [])])
    result = decide(board, start(board))
    record("Decline and continue independent work", result, "partial", 2)
    board = board_for(cfg)
    pending = start(board)
    board.cancel()
    record("Cancel all remaining work", decide(board, pending), "stopped", 1)
    result = start(board_for(cfg, [("model", CASES[0].actions, [])], budget=RunBudget(1, 60)))
    record("One-call limit", result, "stopped", 1)
    return dict(schema_version=1, execution_authorized=False, cases=rows)


def render(data):
    parts = [_PAGE.replace("Recovery evidence", "Goal coordination"), '<main id="top">',
             '<small>AutoCurix AI / 10</small><h1>Which goals can continue?</h1>',
             '<p>Four domains · Local fixtures · Reviewed decisions · Isolated histories</p>',
             '<div class="finding">']
    rows = data["cases"]
    for title, value in (("Scenarios", len(rows)), ("First encounter", rows[0]["calls"]),
                         ("With experience", rows[1]["calls"]), ("Verified goals in each comparison", 4)):
        parts.append(f'<div><small>{title}</small><strong>{value}</strong></div>')
    parts.append('</div><nav>')
    for i, row in enumerate(rows, 1):
        parts.append(f'<a href="#case{i}">{i:02} · {_text(row["title"])}</a>')
    parts.append('</nav><aside><b>How to read the run</b><p>Routing waits for model training and research. '
                 'Training waits for syntax. Each revision needs separate approval. A partial outcome '
                 'preserves independent verified goals. Counts cover tool calls only, excluding setup, '
                 'planning and review. These examples do not predict production speed.</p></aside>')
    for i, row in enumerate(rows, 1):
        style = "ok" if row["verified"] else "hold"
        parts.append(f'<article id="case{i}"><div class="heading"><h2>{_text(row["title"])}</h2>'
                     f'<b class="badge {style}">{_text(row["status"])} · {row["calls"]} calls</b></div>')
        for g in row["goals"]:
            evidence = ", ".join(g["proofs"]) or g["reason"]
            parts.append(f'<div class="finding"><b>{_text(g["id"])}</b><span>{_text(g["status"])}</span>'
                         f'<span>{_text(evidence)}</span></div>')
        parts.append('<details><summary>Decision timeline</summary><ol>')
        for event in row["events"]:
            detail = event.get("reason") or event.get("kind") or event.get("step", "")
            parts.append(f'<li>{_text(event["goal"] or "board")} · {_text(event["event"])} '
                         f'{_text(detail)} · calls {event["calls"]}</li>')
        parts.append('</ol></details><a class="top" href="#top">Overview ↑</a></article>')
    return "".join(parts) + "</main></body></html>"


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
    print("PASS | 8 scenarios, four domains, reviewed replanning and protected dependencies.")


if __name__ == "__main__":
    main()
