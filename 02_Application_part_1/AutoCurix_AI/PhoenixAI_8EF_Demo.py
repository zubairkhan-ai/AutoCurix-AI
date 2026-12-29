"""8F paired evaluation with real local tools, isolated history and fixture approvals."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from PhoenixAI_6F_6I_Demo import CASES, DOC, TICKET, TIE, fixtures
from PhoenixAI_7C_Demo import begin, check, review
from PhoenixAI_8C_Demo import prepare, enroll, _fixture_approval
from phoenix.adaptive_recovery import AdaptiveFlow
from phoenix.causal_cli import outputs, reserve
from phoenix.config import Config
from phoenix.controlled_autonomy import AutonomyFlow
from phoenix.reasoning_view import _PAGE, _text


def setup(root):
    cfg = fixtures(root)
    (root / "documents/guide.md").write_text(
        "Review the return  window before approval.\nnew  order status\nnew order  status\n",
        encoding="utf-8")
    return cfg


def approved(cls, cfg, case):
    flow = cls(cfg)
    args = prepare(flow, case.actions)
    token = _fixture_approval(flow, args, case.changes[0])
    return flow, flow.start(**args, grant_sha256=token)


def single_class(cfg):
    path = cfg.workspace / "datasets/customers.csv"
    header, *rows = path.read_text(encoding="utf-8").splitlines()
    check(header.endswith(",purchased"), "target column")
    path.write_text("\n".join([header] + [r.rsplit(",", 1)[0] + ",1" for r in rows]) + "\n",
                    encoding="utf-8")


def run_arm(root, cls):
    cfg = setup(root)
    rows = []

    def record(label, result, status, calls, automatic=0):
        data = result.get("adaptive", result["autonomy"])
        check((result["status"], data["calls"], data["automatic_calls"]) == (status, calls, automatic)
              and not data["execution_authorized"] and result["verified"] is (status == "verified"), label)
        if result["verified"]:
            check(result["audit"]["status"] == "passed", "audit")
            if cls is AdaptiveFlow:
                check(data["verified_effects"] == result["replans"], "effect count")
        rows.append(dict(case=label, result=data))

    for case in CASES[:4]:
        flow, pending = approved(cls, cfg, case)
        check(pending["status"] == "review_required" and pending["autonomy"]["prior_verified"] == 0,
              "first review isolated")
        record(case.name + " / cold", flow.decline(), "declined", 1)
        enroll(cfg, case)
        _, final = approved(cls, cfg, case)
        check(final["autonomy"]["prior_verified"] == 4 and final["autonomy"]["contexts"] == 2,
              "matched history")
        record(case.name + " / supported", final, "verified", 2, 1)

    flow, pending = begin(cfg, [TICKET], flow_type=cls)
    check(pending["status"] == "review_required", "missing permission")
    record("No grant", flow.decline(), "declined", 1)
    chain = CASES[4]
    flow, current = begin(cfg, chain.actions, flow_type=cls, limit=3)
    for change in chain.changes:
        current = review(flow, current, change)
    check(current["audit"]["reused"] == 3, "prefix proof reuse")
    record("Four domains / separate reviews", current, "verified", 7)
    _, tied = begin(cfg, [TIE], flow_type=cls)
    record("Equally ranked phrases", tied, "stopped", 1)
    flow, pending = begin(cfg, [TICKET], flow_type=cls)
    path = root / "business/routing.json"
    path.write_bytes(path.read_bytes() + b"\n")
    record("Changed policy", review(flow, pending, CASES[3].changes[0]), "stopped", 1)
    single_class(cfg)
    _, blocked = approved(cls, cfg, CASES[0])
    adaptive = cls is AdaptiveFlow
    if adaptive:
        check(blocked["reason"] == "adaptive_no_viable_option", "one class veto")
    record("One class despite earlier success", blocked, "stopped", 1 if adaptive else 2, int(not adaptive))
    separate = fixtures(root / "distinct")
    flow, response = begin(separate, [DOC], flow_type=cls)
    if adaptive:
        check(response["reason"] == "adaptive_clarify", "different citation lines")
    else:
        check(response["status"] == "review_required", "baseline review")
        response = flow.decline()
    record("Different citation lines", response, "stopped" if adaptive else "declined", 1)
    return rows


def exercise(root):
    old = run_arm(root / "baseline", AutonomyFlow)
    new = run_arm(root / "adaptive", AdaptiveFlow)
    rows = []
    for a, b in zip(old, new, strict=True):
        left, right = a["result"], b["result"]
        check(a["case"] == b["case"] and left["workflow_verified"] == right["workflow_verified"],
              "paired workflow outcome")
        rows.append(dict(case=a["case"], baseline=left, adaptive=right))
        print(f"{a['case']:40} {left['workflow_status']:10} {right['workflow_status']:10} "
              f"calls {left['calls']} -> {right['calls']}")
    totals = {k: sum(r[k]["calls"] for r in rows) for k in ("baseline", "adaptive")}
    check(totals["baseline"] - totals["adaptive"] == 1, "avoided call")
    return dict(schema_version=1, execution_authorized=False, paired_cases=len(rows), calls=totals,
                verified=sum(r["adaptive"]["workflow_verified"] for r in rows), cases=rows)


def render(data):
    parts = [_PAGE.replace("Recovery evidence", "Recovery comparison"), '<main id="top">',
             '<small>AutoCurix AI / 8E + 8F</small><h1>When should recovery stop?</h1>',
             '<p>Four domains · Local fixtures · Separate temporary histories · No external actions</p>',
             '<div class="finding">']
    for label, n in (("Paired cases", data["paired_cases"]), ("Verified in each arm", data["verified"]),
                     ("8C calls", data["calls"]["baseline"]), ("8E calls", data["calls"]["adaptive"])):
        parts.append(f'<div><small>{label}</small><strong>{n}</strong></div>')
    parts.append('</div><nav>')
    for i, row in enumerate(data["cases"], 1):
        parts.append(f'<a href="#c{i}">{i:02} · {_text(row["case"])}</a>')
    parts.append('</nav><aside><b>What the comparison measures</b><p>Each arm uses the same inputs and '
                 'fixture approvals. Calls exclude history setup and local checks. A cold review is declined '
                 'by the fixture. Different citation lines require clarification in 8E. A single class blocks '
                 'training before a second call. These cases do not estimate production success.</p></aside>')
    for i, row in enumerate(data["cases"], 1):
        a, b = row["baseline"], row["adaptive"]
        tag = "ok" if b["workflow_verified"] else "hold"
        parts.append(f'<article id="c{i}"><div class="heading"><h2>{i:02} · {_text(row["case"])}</h2>'
                     f'<b class="badge {tag}">{_text(b["workflow_status"])}</b></div>')
        for label, item in (("8C", a), ("8E", b)):
            parts.append(f'<p><b>{label}</b> · {_text(item["workflow_status"])} · {item["calls"]} calls · '
                         f'{item["automatic_calls"]} automatic · {_text(item["reason"])}</p>')
        for d in b["decisions"]:
            why = ", ".join(d["vetoes"]) or d["reason"]
            parts.append(f'<div class="finding"><b>{_text(d["capability"] or row["case"])}</b>'
                         f'<span>{_text(d["route"])} · {_text(why)}</span><span>{_text(d["outcome"])}</span></div>')
        parts.append('<a class="top" href="#top">Overview ↑</a></article>')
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
    print(f"PASS | {data['paired_cases']} pairs, {data['verified']} verified per arm. "
          "One unproductive call avoided in this fixture.")


if __name__ == "__main__":
    main()
