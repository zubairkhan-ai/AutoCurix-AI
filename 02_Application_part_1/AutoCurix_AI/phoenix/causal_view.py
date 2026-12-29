"""Self-contained view of the value-free 8A evidence. No external resources or scripts."""
from collections import Counter
from html import escape

from .reasoning_view import _PAGE, _text


_LABELS = {"local_effect": ("ok", "Local effect verified"),
           "association_only": ("neutral", "Association only"),
           "withheld": ("hold", "Attribution withheld")}
_REASONS = {
    "one_field_changed_test_result": "The reviewed field changed the result of this check under the same conditions.",
    "stored_observation_only": "The saved graph retains the outcome. It does not retain both private inputs for testing.",
    "elapsed_time_uncontrolled": "The retry passed. The file could have become available during the wait.",
    "other_attempts_present": "More than one attempt was needed. The effect of the edit cannot be isolated.",
    "review_declined": "The operator declined this change. It was never tested.",
    "resource_changed": "The protected input changed before the approved revision could run.",
    "control_event": "The supervisor recorded a stop. It made no correction.",
    "incomplete_verification": "A later step stopped the workflow before final verification.",
    "comparison_unavailable": "The local comparison could not be verified. The original execution result is preserved.",
    "no_verified_retry": "No retry with a verified outcome was recorded.",
    "insufficient_diagnosis": "The evidence did not isolate a cause.",
    "approval_pending": "The proposed change is awaiting separate review.",
    "ambiguous_ranking": "Equally ranked alternatives remain unresolved.",
    "manual_source_review": "The file requires manual review. Source files were left untouched.",
    "replan_limit": "The approved limit for revisions was reached.",
}
_STYLE = """
main{overflow-wrap:anywhere}header{border-top:4px solid #146d64;padding-top:20px}
.metrics{background:#122f42;color:#fff;grid-template-columns:repeat(3,1fr);border-radius:12px;padding:18px 24px}
.metrics dt{color:#cfdee7}.metrics dd{font-size:28px}.neutral{background:#e0edf9;color:#1c517a}
.section{border-top:1px solid #dae6ed;margin-top:18px;padding-top:14px}
.compare{display:grid;grid-template-columns:1.4fr 1fr 1fr;gap:10px;margin:14px 0}
.compare div{border-radius:8px;padding:13px 15px;background:#eef4f7}
.compare b{display:block;margin-top:5px}.compare .pass{background:#ddf4ec;color:#0d5148}
.compare .fail{background:#fff0df;color:#873f0a}h3{margin:12px 0 5px;font-size:17px}
details{font-size:14px}nav{gap:7px}.heading h2{font-size:22px;margin:0}
@media(max-width:660px){.metrics{padding:14px;grid-template-columns:1fr}.metrics div{display:flex;align-items:center;justify-content:space-between}
.metrics dd{font-size:22px}.compare{grid-template-columns:1fr 1fr}.compare div:first-child{grid-column:1/-1}}
"""


def _row(c):
    style, label = _LABELS[c["verdict"]]
    reason = _REASONS.get(c["reason"], _text(c["reason"]).capitalize())
    pair = c["contrast"]
    comparison = ""
    if pair:
        comparison = f"""<div class="compare"><div><small>Check</small><b>{_text(pair['condition']).capitalize()}</b></div>
        <div class="fail"><small>Original</small><b>Failed</b></div>
        <div class="pass"><small>Reviewed change</small><b>Passed</b></div></div>
        <p>Revision {pair['revision']} · field <b>{_text(pair['field'])}</b> · {_text(pair['control'])}
        · other arguments unchanged</p>"""
    lineage = "".join(f"<p>{_text(p['relation']).title()} · " +
                      " → ".join(_text(s) for s in p["path"]) + "</p>" for p in (c["impact"] or ()))
    context = c["prior"]
    history = (f"Earlier 7C evidence · {_text(context['quality'])} · "
               f"{_text(context.get('current_workflows', 'unknown'))} current workflows" if context
               else "No prior review assessment attached")
    return f"""<section class="section"><div class="heading"><small>{_text(c['domain'])} / {_text(c['capability'])}</small>
    <span class="badge {style}">{label}</span></div>
    <h3>{_text(c['code'])}</h3><p>{reason}</p>{comparison}
    <p>Outcome · {_text(c['outcome'])} &nbsp; / &nbsp; Proof · {_text(c['proof'] or 'none')}</p>
    <details><summary>Evidence and dependencies · {c['blocked_count']} downstream skips</summary>
    <p>{_text(c['step'])} · {_text(c['action'] or 'no action')}</p>
    <p>Diagnosis · {_text(c['diagnosis'])} · {_text(c['mechanism'] or 'no confirmed mechanism')}</p>
    <p>{history}</p>{lineage}
    <p>Evidence references · {escape(', '.join(c['evidence_refs']))}</p>
    <p>Incident ID<br><code>{escape(c['id'])}</code></p></details></section>"""


def render(report):
    demo = report["kind"] == "causal_experiment"
    entries = report["examples"] if demo else [dict(title="Evidence review", report=report)]
    total, links, articles = Counter(), [], []
    for i, entry in enumerate(entries, 1):
        title, data = escape(entry["title"]), entry["report"]
        total.update(data["counts"])
        links.append(f'<a href="#entry-{i}">{i:02} · {title}</a>')
        if data["source"] == "retained_graph":
            line = "Retained graph · historical observation"
        elif data["status"] == "unavailable":
            line = "Session evidence unavailable"
        else:
            status = "Verified workflow" if data["workflow_verified"] else "Workflow unverified"
            line = f"{status} · {data['calls']} calls · {data['replans']} revisions"
        body = "".join(_row(r) for r in data["incidents"]) or f'<p>{_text(data["status"]).capitalize()}</p>'
        articles.append(f"""<article id="entry-{i}"><small>{i:02} / {line}</small>
        <h2>{title}</h2>{body}<a class="top" href="#top">Back to overview ↑</a></article>""")
    stats = "".join(f"<div><dt>{name}</dt><dd>{total[k]}</dd></div>" for k, (_, name) in _LABELS.items())
    heading = ("Isolated demo · fixture approvals · simulated busy reads" if demo else "Local evidence review")
    page = _PAGE.replace("Recovery evidence", "Causal evidence").replace("</style>", _STYLE + "</style>")
    return page + f"""<main id="top"><header><small>AUTOCURIX AI &nbsp; / &nbsp; 8A</small>
    <h1>What changed the outcome?</h1><p>{heading}</p></header>
    <dl class="metrics">{stats}</dl>
    <aside><b>Scope of the evidence</b><p>Counts cover the incident assessments shown, including any historical replay.
    A verified local effect concerns one failure check. It does not establish intent, guarantee future success
    or authorize another action. The workflow verdict comes from the original verifier.</p></aside>
    <nav aria-label="Report sections">{''.join(links)}</nav>{''.join(articles)}</main></body></html>"""
