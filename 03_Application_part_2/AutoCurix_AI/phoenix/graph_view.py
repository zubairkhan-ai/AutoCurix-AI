"""Self-contained, read-only view of a Phase 7A experiment. No external requests."""
from html import escape
import os
from pathlib import Path


def _text(value):
    return escape(str(value).replace("_", " "))


def _card(label, title, note, accent=""):
    return (f'<div class="node {accent}"><small>{_text(label)}</small>'
            f'<b>{_text(title)}</b><span>{_text(note)}</span></div>')


def _incident(workflow, case, index, numbers):
    verified = case["verification"] is not None
    status = "verified" if verified else "stopped"
    impacts = ", ".join(x[1] for x in case["blocked"])
    facts = ", ".join(f"{k} = {v}" for k, v in case["facts"])
    links = []
    for similar in case["similar"]:
        other = numbers[similar["id"]]
        badge = "Cross-domain" if similar["cross_domain"] else "Same domain"
        links.append(f'<a href="#case-{other}"><b>{other:02d} · {_text(similar["domain"])}</b>'
                     f'<span>{badge} · shared {_text(", ".join(similar["matched_on"]))}</span>'
                     f'<span>{_text(similar["outcome"])}</span></a>')
    row = "".join((
        _card("Failure", case["code"], facts or case["category"]),
        _card("Diagnosis", case["cause"] or "Unconfirmed", case["mechanism"] or case["diagnosis"]),
        _card("Attempted" if case["attempted"] else "Considered",
              case["strategy"] or "No strategy", "Review only" if not case["attempted"] else "Local action"),
        _card("Outcome", case["outcome"], case["verification"] or "No verified solution", status)))
    return (f'<article id="case-{index}" data-domain="{escape(case["domain"])}">'
            f'<header><small>INCIDENT {index:02d} · {_text(workflow["label"])}</small>'
            f'<h2>{_text(case["domain"])} <span>/ {_text(case["capability"])}</span></h2></header>'
            f'<section class="flow">{row}</section>'
            f'<p>Downstream steps blocked at failure · {_text(impacts or "none")}</p>'
            '<details><summary>Evidence and related incidents</summary>'
            f'<p>Step · {_text(case["step"])} &nbsp; Contract v{case["version"]} &nbsp; '
            f'Observations · {len(case["references"])}</p>'
            f'<p>Workflow reference · <code>{escape(case["workflow"])}</code></p>'
            f'<section class="related">{"".join(links) or "No evidence-based match in another workflow"}</section>'
            '</details></article>')


def save_view(path, workspace, report):
    if (path.suffix.lower() != ".html" or path.resolve() != Path(os.path.abspath(path))
            or path.resolve().is_relative_to(workspace.resolve())):
        raise ValueError("Choose a new HTML path outside the workspace")
    rows = [(w, c) for w in report["workflows"] for c in w["incidents"]]
    numbers = {c["id"]: i for i, (_, c) in enumerate(rows, 1)}
    cards = "".join(_incident(w, c, i, numbers) for i, (w, c) in enumerate(rows, 1))
    totals = report["summary"]
    verified = sum(d["verified_recoveries"] for d in totals["domains"])
    counts = f'{totals["workflows"]} workflows · {len(rows)} incidents · {verified} verified recoveries'
    with path.open("x", encoding="utf-8") as stream:
        stream.write(_STYLE + '<main><small>AUTOCURIX AI &nbsp; / &nbsp; PHASE 7A</small>'
                     '<h1>Failure knowledge graph</h1><strong>' + counts +
                     '</strong><p>Offline experiment with fixture approvals and simulated busy reads. '
                     'Open a case to explore related observations. Matches never authorize actions.</p>'
                     + cards + '</main></body></html>')


_STYLE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>AutoCurix AI | Failure knowledge graph</title>
<style>
*{box-sizing:border-box}body{background:#f0f4f5;color:#172c3d;margin:0;font:16px/1.55 system-ui,sans-serif}
main{max-width:1180px;padding:36px 24px;margin:auto}h1{font-size:clamp(28px,5vw,46px);margin:4px 0 10px;line-height:1.1}
strong,summary,a{color:#00655e}h2{font-size:21px;text-transform:capitalize;margin:6px 0 19px}
h2 span{color:#506578;font-weight:400}small{font-size:12px;text-transform:uppercase;letter-spacing:.09em;font-weight:700;color:#516a7c}
article{background:white;border:1px solid #d8e2e6;border-radius:14px;margin-top:22px;padding:24px;scroll-margin:24px}
article:target{outline:3px solid #16857a}.flow,.related{display:grid;gap:22px;grid-template-columns:repeat(4,minmax(0,1fr))}
.node,a{display:flex;flex-direction:column;gap:7px;padding:15px;border-radius:9px;position:relative;overflow-wrap:anywhere;background:#edf2f8}
.node b{text-transform:capitalize}.node span,p,a span{font-size:14px;color:#45586a}
.node:not(:last-child):after{content:"→";position:absolute;width:22px;text-align:center;right:-22px;top:42%;color:#566d7a}
.verified{background:#dbf5ed;color:#075b4f}.stopped{background:#fff1da;color:#714509}
summary{cursor:pointer;font-weight:600}a{text-decoration:none;border:1px solid #ccdde5;background:white}
a:hover,a:focus{background:#e1f5ee}.related{margin-top:12px;grid-template-columns:repeat(auto-fit,minmax(210px,1fr))}
code{overflow-wrap:anywhere}@media(max-width:850px){.flow{grid-template-columns:1fr}.node:not(:last-child):after{content:"↓";top:auto;bottom:-22px;left:48%}article{padding:16px}main{padding:24px 12px}}
</style></head><body>"""
