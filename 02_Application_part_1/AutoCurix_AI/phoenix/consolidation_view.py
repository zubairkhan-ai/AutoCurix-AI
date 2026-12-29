"""Self-contained Phase 7C report, limited to redacted metadata from the checked snapshot."""
from html import escape
import os
from pathlib import Path

from .reasoning_view import _counts, _PAGE, _text

_STYLE = """
main{overflow-wrap:anywhere} h1{margin-bottom:2px}
header{border-top:4px solid #116b62;padding:22px 0 4px}
.metrics{grid-template-columns:repeat(4,1fr);padding:16px 22px;background:#132f42;border-radius:12px}
.metrics dt{color:#cee2ed}.metrics dd{color:#fff;font-size:28px}
.muted{font-size:14px}.section{margin-top:32px;font-size:22px}
article h3{margin:4px 0 12px;font-size:21px}nav{margin:16px 0 24px}
.link{display:block;margin-top:8px}.evidence{border-left:3px solid #b7cbd4;padding:0 12px;margin-top:14px}
.evidence p{margin-bottom:4px}summary{line-height:1.6}h3+small{display:block;margin-bottom:8px}
@media(max-width:630px){.metrics{grid-template-columns:1fr 1fr}.metrics dd{font-size:23px}}
"""


def _reason(group):
    notes = {
        "limited_context_diversity": "Fewer than two distinct verified contexts",
        "mixed_outcomes": "Conflicting outcomes in retained history",
        "insufficient_history": "Fewer than four resolved workflows",
        "incomplete_verification": "An attempt lacks a complete verdict",
        "no_grounded_strategy": "No supported strategy was proposed",
        "outside_tool_scope": "Supervisor or verifier observation",
        "no_current_evidence": "No current observations",
    }
    return " · ".join(notes.get(k, _text(k).capitalize()) for k in group["reasons"])


def _panel(group):
    c = group["context"]
    total, current = group["retained"], group["current"]
    ok = group["quality"] == "corroborated"
    reasons = _reason(group) or "Historical evidence meets the review criteria. Separate approval is required."
    exclusions = " · ".join(f"{n} {_text(k)}" for k, n in group["exclusions"].items()) or "None"
    examples = []
    for row in group["patterns"]:
        facts = " · ".join(f"{_text(k)} = {_text(v)}" for k, v in row["facts"].items()) or "None"
        downstream = ", ".join(_text(item["capability"]) for item in row["downstream"]) or "None"
        examples.append(f"""<div class="evidence"><b>{_text(row['outcome']).capitalize()}</b>
        · {_text(row['classification'])} · {_text(row['proof'] or 'no proof')}
        <p>{row['observations']} observations in {row['workflows']} workflows · {row['current_observations']} current</p>
        <p>Recorded facts · {facts}<br>Blocked tools · {downstream}</p>
        <small>Example incident</small><br><code>{escape(row['example_id'])}</code></div>""")
    return f"""<article id="g-{escape(group['group_id'])}">
    <div class="heading"><small>{_text(c['domain'])} / {_text(c['origin'])}</small>
    <b class="badge {'ok' if ok else 'hold'}">{'Corroborated' if ok else 'Support withheld'}</b></div>
    <h3>{_text(c['capability']).title()} · {_text(c['code'])}</h3>
    <p>{_text(c['cause'] or c['diagnosis'])} · {_text(c['strategy'] or 'no action proposed')}</p>
    <div class="finding"><div><small>Verified contexts</small><strong>{group['verified_contexts']}</strong></div>
    <div><small>{current['workflows']} current workflows / {total['workflows']} retained</small>
    <p>{reasons}</p></div></div>
    <h4>Current workflow outcomes</h4>{_counts(current)}
    <details><summary>Retained outcomes and exclusions</summary>{_counts(total)}
    <p>Exclusion flags · {exclusions}</p>
    <p>Contract v{c['version']} · <code>{escape(c['contract'])}</code></p></details>
    <details><summary>Evidence patterns ({len(examples)})</summary>{''.join(examples)}</details>
    <a class="top" href="#top">Back to overview ↑</a></article>"""


def _related(report):
    links = []
    for item in report["related_patterns"]:
        entries = []
        for domain, groups in item["domains"].items():
            for row in groups:
                entries.append(f"""<a class="link" href="#g-{escape(row['group_id'])}">{_text(domain).title()}
                · {_text(row['capability'])} · {_text(row['quality'])}</a>""")
        links.append(f"""<aside><b>{_text(item['mechanism']).capitalize()}</b>
        <p>The same mechanism was observed in separate domains. Each keeps its own proofs and approvals.</p>
        {''.join(entries)}</aside>""")
    return "".join(links) or "<p>No shared mechanism qualified in this window.</p>"


def save_view(path, workspace, report):
    if (path.suffix.lower() != ".html" or path.resolve() != Path(os.path.abspath(path))
            or path.resolve().is_relative_to(workspace.resolve())):
        raise ValueError("Use a new HTML file outside the workspace")
    c = report["counts"]
    items = [("Workflows", c["workflows"]), ("Incidents", c["cases"]),
             ("Distinct patterns", c["patterns"]), ("Repeat observations", c["repeated_observations"])]
    summary = "".join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in items)
    groups = sorted(report["groups"], key=lambda g: (g["context"]["domain"], g["context"]["capability"],
                                                     g["quality"], g["group_id"]))
    index = {}
    for g in groups:
        index.setdefault(g["context"]["domain"], g["group_id"])
    nav = "".join(f'<a href="#g-{escape(i)}">{_text(d).title()} · {report["domain_incidents"][d]}</a>'
                  for d, i in index.items())
    demo = "experiment" in report
    label = ("Isolated demo · fixture approvals · simulated busy reads" if demo
             else "Local snapshot · retained history only")
    status = "Integrity checked" if report["status"] == "checked" else "No recorded incidents"
    checks = ("<p>Separate copy verified. The original graph remained unchanged. "
              "A one-workflow window kept the earlier failure warning.</p>" if demo else "")
    page = _PAGE.replace("Recovery evidence", "Knowledge audit").replace("</style>", _STYLE + "</style>")
    content = f"""<main id="top"><header><div class="heading"><small>AUTOCURIX AI &nbsp; / &nbsp; 7C</small>
    <b class="badge ok">{status}</b></div><h1>Knowledge audit</h1><p>{label}</p></header>
    <dl class="metrics">{summary}</dl>
    <p>{c['corroborated_groups']} of {c['groups']} groups corroborated · {c['excluded_observations']} excluded observations
    · window of {report['policy']['window']} workflows</p>
    <nav aria-label="Incidents per domain">{nav}</nav>
    <aside><b>How to read this audit</b>
    <p>Each workflow counts once per group. Repeated observations share a redacted pattern and can come
    from different inputs. A corroborated group needs at least four resolved workflows, consistent evidence
    and two verified contexts. Context compares recorded facts and blocked tools. No action is authorized.</p></aside>
    <h2 class="section">Shared mechanisms</h2>{_related(report)}
    <h2 class="section">Evidence by domain</h2>{''.join(_panel(g) for g in groups) or '<p>No history to assess.</p>'}
    <h2 class="section">Graph integrity</h2><p>{c['nodes']} nodes · {c['edges']} edges
    · {c['outside_window_workflows']} workflows outside the window</p>{checks}
    <p class="muted">Snapshot SHA-256<br><code>{escape(report['snapshot_sha256'])}</code></p>
    </main></body></html>"""
    with path.open("x", encoding="utf-8") as stream:
        stream.write(page + content)
