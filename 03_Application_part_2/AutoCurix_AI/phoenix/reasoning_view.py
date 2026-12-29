"""Offline rendering of redacted 7B reports. No script, browser storage or external resources."""
from html import escape
import os
from pathlib import Path


def _text(value):
    return escape(str(value).replace("_", " "))


def _path(name, path):
    if not path:
        return ""
    steps = []
    for node in path:
        if node.get("via"):
            link = ("← " if node["reverse"] else "→ ") + _text(node["via"])
            steps.append(f'<span class="via">{link}</span>')
        item = _text(node["label"])
        if node["kind"] == "incident":
            item = "Case " + escape(node["id"][:8])
        steps.append(f'<span class="node">{item}</span>')
    return f'<h4>{escape(name)}</h4><div class="path">{"".join(steps)}</div>'


def _witnesses(summary):
    content = []
    for bucket, rows in summary["examples"].items():
        for entry in rows:
            paths = entry["paths"]
            cause = _path("Diagnosis", paths["diagnosis"])
            outcome = _path("Action and result", paths["outcome"])
            analogy = _path("Shared mechanism across incidents", entry.get("shared_mechanism_path"))
            evidence = entry.get("failure_evidence")
            reason = (f'<p>Corroborating event · {_text(evidence["code"])} '
                      f'<code>{escape(evidence["id"])}</code></p>') if evidence else ""
            content.append(f'<details><summary>{_text(bucket).capitalize()} example · '
                           f'{_text(entry["outcome"])}</summary><code>{escape(entry["id"])}</code>'
                           f'{reason}{analogy}{cause}{outcome}</details>')
    return "".join(content)


def _counts(summary):
    counts = summary["counts"]
    stats = [("Verified", counts["verified"]), ("Failed", counts["failed"]),
             ("Inconclusive", counts["inconclusive"]), ("Declined", counts["declined"]),
             ("No attempt", counts["not_attempted"]), ("Conflict", counts["conflict"])]
    return '<dl>' + "".join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in stats) + '</dl>'


def _panel(index, title, report):
    subject, stats, decision = report["subject"], report["comparable"], report["assessment"]
    level = "ok" if decision["status"] == "supported" else "hold"
    verdict = "History supports review" if level == "ok" else "Support withheld"
    reason = " · ".join(_text(s) for s in decision["reasons"])
    if not reason:
        reason = ("Review separately · " + _text(decision["advisory_strategy"])
                  if decision["advisory_strategy"] else "Historical comparison only")
    score = stats["support_score"]
    metric = "No score" if score is None else f"{score:.3f}"
    paths = report["paths"]
    subject_paths = _path("Diagnosis", paths["diagnosis"]) + _path("Observed result", paths["outcome"])
    subject_paths += "".join(_path("Blocked at failure", p) for p in paths["downstream"])
    others = []
    for related in report["related"]:
        context = related["context"]
        others.append(f'<h4>{_text(related["relation"])} · {_text(context["domain"])} '
                      f'· {_text(context["capability"])}</h4>'
                      f'<p>{_text(context["strategy"] or "No strategy")} · excluded from the score</p>'
                      f'{_counts(related)}{_witnesses(related)}')
    return f"""<article id="review-{index}"><div class="heading"><div>
<small>{index:02d} &nbsp; / &nbsp; {_text(report["context"])}</small>
<h2>{escape(title)}</h2></div><b class="badge {level}">{verdict}</b></div>
<p>{_text(subject["domain"])} · {_text(subject["capability"])} · {_text(subject["code"])}</p>
<div class="finding"><div><small>Historical support</small><strong>{metric}</strong></div>
<div><small>{stats["resolved_attempts"]} resolved · {stats["workflows"]} comparable workflows</small>
<p>{reason}</p></div></div>
{_counts(stats)}
<details><summary>Evidence paths and historical examples</summary>
<p>Incident <code>{escape(subject["id"])}</code></p>{subject_paths}
<h4>Earlier evidence · one example per outcome group where available</h4>
{_witnesses(stats) or '<p>No matching earlier workflow.</p>'}</details>
{('<details><summary>Related patterns and differences (' + str(len(others)) + ')</summary>' +
  ''.join(others) + '</details>') if others else ''}
<a class="top" href="#top">Back to index ↑</a></article>"""


def save_view(path, workspace, reports, *, demo=False):
    if (path.suffix.lower() != ".html" or path.resolve() != Path(os.path.abspath(path))
            or path.resolve().is_relative_to(workspace.resolve())):
        raise ValueError("Use a fresh .html destination outside the workspace")
    links = "".join(f'<a href="#review-{i}">{i:02d} · {escape(title)}</a>'
                    for i, (title, _) in enumerate(reports, 1))
    panels = "".join(_panel(i, title, r) for i, (title, r) in enumerate(reports, 1))
    label = ("Isolated demo · fixture approvals and simulated busy reads" if demo
             else "Local graph · earlier retained workflows only")
    with path.open("x", encoding="utf-8") as stream:
        stream.write(_PAGE + f"""<main id="top"><small>AUTOCURIX AI &nbsp; / &nbsp; 7B</small>
<h1>Recovery evidence</h1><p>{label}</p><nav aria-label="Review index">{links}</nav>
<aside><b>How to read this report</b>
<p>Each score compares earlier workflows with the same capability, contract, diagnosis and strategy.
The score penalizes small samples. It does not predict the probability of success.
Support requires at least four resolved workflows, a score of 0.50 or higher and consistent evidence.
Related domains are shown separately. No action is authorized here.</p></aside>
{panels}</main></body></html>""")


_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>AutoCurix AI | Recovery evidence</title><style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f7;color:#152e40;font:16px/1.5 system-ui,sans-serif}
main{max-width:1060px;margin:auto;padding:40px 24px}h1{font-size:clamp(32px,5vw,48px);letter-spacing:-.035em}
h1,h2,h4,p{margin:4px 0 12px}p,dt,.via{color:#43586a}small,dt{font-size:12px;letter-spacing:.055em;font-weight:700}
small{text-transform:uppercase;color:#465f70}code,.path{overflow-wrap:anywhere}code{font-size:13px}
nav,.heading,.finding,.path{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
nav{margin:24px 0}nav a,.node{padding:6px 10px;border-radius:6px;background:white;border:1px solid #cfdee5}
a,summary{color:#00685f;text-underline-offset:3px;font-weight:600}a:hover,summary:hover{color:#073545}
nav a{font-size:14px;text-decoration:none}nav a:focus,nav a:hover{border-color:#00685f}
aside,article{border-radius:14px;padding:24px}aside{background:#dfebf2}aside p{margin:6px 0 0;font-size:15px}
article{background:white;border:1px solid #dbe4ea;margin:22px 0;scroll-margin:18px}article:target{outline:3px solid #228a80}
.heading{justify-content:space-between}.badge{font-size:14px;padding:7px 12px;border-radius:22px}
.ok{background:#d7f2e8;color:#075646}.hold{background:#fff0d4;color:#754408}
.finding{padding:16px;background:#f0f5f8;border-radius:10px;gap:26px}.finding p{margin:2px 0 0;font-weight:600}
strong{display:block;font-size:26px}dl{display:grid;grid-template-columns:repeat(6,1fr);gap:12px}
dd{margin:0;font-size:21px;font-weight:600}details{border-top:1px solid #dee6ed;padding:13px 0}
details details{margin-left:12px}summary{cursor:pointer}details[open]>summary{margin-bottom:12px}
h4{font-size:14px;margin-top:17px}.via{font-size:13px}.node{background:#f1f6f9;font-size:14px;max-width:100%}
.path{margin-bottom:16px}.top{display:inline-block;margin-top:8px;font-size:13px}
@media(max-width:760px){dl{grid-template-columns:repeat(3,1fr)}main{padding:24px 12px}article,aside{padding:16px}}
@media(max-width:410px){dl{grid-template-columns:1fr 1fr}}@media print{nav,.top{display:none}article{break-inside:avoid}}
</style></head><body>"""
