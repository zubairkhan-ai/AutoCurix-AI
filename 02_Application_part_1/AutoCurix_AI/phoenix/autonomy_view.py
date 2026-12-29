"""Offline view of decisions and outcomes. All data is escaped. No external assets."""
from html import escape

from .reasoning_view import _PAGE, _text

_LABELS = {"automatic": "Verified automatic correction", "manual": "Separate review",
           "escalated": "Escalated", "blocked": "Blocked", "stopped": "Stopped",
           "unchanged": "No correction needed"}
_EXPLAIN = {
    "verified_local_effect": "One approved edit passed the original verifier and the paired local check.",
    "no_preapproval": "The original approval covers only the initial plan. Each proposed change needs its own review.",
    "recommendation_withheld": "Current or historical evidence did not support automatic use of this correction.",
    "assessment_changed": "The assessment changed while the review was pending. The grant cannot be used.",
    "history_changed": "The graph changed after the preview. Check the new history before starting again.",
    "input_changed": "The local input no longer matches the bytes shown at preapproval.",
    "invalid_grant": "The submitted decision did not match a current offer in this session.",
    "grant_expired": "The time allowed to begin the correction elapsed.",
    "correction_unverified": "The revised call was stopped or did not verify. Inspect the run before trying again.",
    "evidence_incomplete": "Execution verified, but some supporting evidence is unavailable. Check the record before any rerun.",
    "no_open_review": "The supervised workflow ended without a pending correction.",
}
_STYLE = """
main{overflow-wrap:anywhere}header{border-top:4px solid #116e66;padding:20px 0 2px}
h1{line-height:1.12;margin:20px 0 15px}.totals{display:grid;grid-template-columns:repeat(4,1fr);
background:#112f42;padding:21px;border-radius:14px;color:#fff}.totals dt{color:#c9e0eb}.totals dd{font-size:28px}
h2{font-size:22px;margin:10px 0}.blue{background:#e4eff8;color:#164263}.metric{display:grid;
grid-template-columns:repeat(4,1fr);background:#f0f5f8;padding:13px 16px;border-radius:10px}
.metric dd{font-size:17px}summary{font-size:15px}details p{font-size:14px}
.end{display:flex;gap:15px;flex-wrap:wrap;border-top:1px solid #d9e4eb;padding-top:12px}
.end a{margin-left:auto;font-size:14px}.tag{color:#05665e}nav{gap:7px;margin:18px 0 25px}
@media(max-width:670px){.metric,.totals{grid-template-columns:1fr 1fr}.totals dd{font-size:22px}
.end a{margin-left:0}.totals{padding:14px}.badge{font-size:13px}}"""


def _metrics(css, pairs):
    cells = "".join(f"<div><dt>{title}</dt><dd>{_text(value) if value is not None else '—'}</dd></div>"
                    for title, value in pairs)
    return f'<dl class="{css}">{cells}</dl>'


def _card(i, title, r):
    mode = r["mode"]
    color = "ok" if mode == "automatic" else "blue" if mode in ("manual", "unchanged") else "hold"
    label = _LABELS[mode]
    why = escape(_EXPLAIN.get(r["reason"], r["reason"].replace("_", " ").capitalize()))
    scope = "Preapproval matched" if r["preapproved"] else "No active preapproval"
    metrics = _metrics("metric", (("Prior verified", r["prior_verified"]), ("Contexts", r["contexts"]),
                                  ("Matching runs", r["matches"]), ("Automatic calls", r["automatic_calls"])))
    detail = ""
    if r["domain"]:
        detail = f"""<details><summary>Evidence at the decision</summary>
        <p>{_text(r['domain'])} · {_text(r['capability'])} · {_text(r['failure'])}</p>
        <p>8B advice · {_text(r['recommendation'])} · {_text(r['evidence_reason'])}</p>
        <p>Required proof · {_text(r['proof'] or 'unavailable')} &nbsp; / &nbsp;
        Graph · {_text(r['graph'] or 'unavailable')}</p></details>"""
    return f"""<article id="case-{i}"><div class="heading"><small>{i:02d} / {scope}</small>
    <b class="badge {color}">{label}</b></div><h2>{title}</h2><p>{why}</p>{metrics}{detail}
    <div class="end"><b>Workflow · {_text(r['workflow_status']).capitalize()}</b>
    <span>Calls · {_text(r['calls'])}</span><span>Revisions · {_text(r['revisions'])}</span>
    <span>Audit · {_text(r['audit'] or '—')}</span><a href="#top">Overview ↑</a></div></article>"""


def render(data):
    demo = data["kind"] == "autonomy_experiment"
    entries = data["examples"] if demo else [dict(title="Local workflow", report=data)]
    modes = [e["report"]["mode"] for e in entries]
    count = modes.count
    totals = _metrics("totals", (("Cases shown", len(entries)), ("Automatic verified", count("automatic")),
                                  ("Separate review", count("manual")),
                                  ("Stopped or escalated", sum(count(k) for k in ("stopped", "blocked", "escalated")))))
    links, cards = [], []
    for i, item in enumerate(entries, 1):
        title = escape(item["title"])
        links.append(f'<a href="#case-{i}">{i:02d} · {title}</a>')
        cards.append(_card(i, title, item["report"]))
    subtitle = ("Temporary history · fixture approvals · controlled faults · no external actions" if demo
                else "Local supervised workflow · redacted decision record")
    page = _PAGE.replace("Recovery evidence", "Controlled autonomy").replace("</style>", _STYLE + "</style>")
    return page + f"""<main id="top"><header><small class="tag">AutoCurix AI &nbsp; / &nbsp; 8C</small>
    <h1>When can AutoCurix AI correct a failure?</h1><p>{subtitle}</p></header>{totals}
    <aside><b>Permission and evidence are separate checks</b><p>An exact one-use approval covers one
    local correction. The same contract needs at least four verified workflows, two contexts and a match
    to the current context. A conflicting result prevents automatic use. Each card shows the first
    review decision and the final workflow outcome. A dash means the check did not apply or was unavailable.</p></aside>
    <nav aria-label="Cases">{''.join(links)}</nav>{''.join(cards)}</main></body></html>"""
