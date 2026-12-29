"""Standalone HTML for the redacted 8B report. No remote assets or scripts."""
from html import escape

from .reasoning_view import _PAGE, _text

_ROUTES = {
    "review_correction": "Recommend a correction for review",
    "inspect_candidate": "Inspect the candidate",
    "check_context": "Check the new context",
    "clarify_choice": "Clarify the choice",
    "investigate_history": "Investigate prior outcomes",
    "collect_evidence": "Collect more evidence",
    "manual_source_review": "Inspect the module manually",
    "check_resource": "Check resource availability",
    "no_advice": "Advice unavailable",
    "complete": "Workflow verified",
    "stop": "Stop",
}
_WHY = {
    "current_and_prior_checks_agree": "One option passed local checks and has consistent prior support. Review its exact value separately.",
    "no_matching_history": "No earlier workflow supports this strategy for this contract.",
    "insufficient_history": "Too few earlier workflows have a verified outcome.",
    "limited_context_diversity": "All verified cases share one evidence context. Repetition alone is insufficient.",
    "unseen_evidence_context": "The current facts or dependent tools differ from earlier verified contexts.",
    "contradictory_or_incomplete": "The history contains a counterexample, conflicting evidence or an incomplete verification.",
    "option_tradeoff": "The smallest edit has fewer matching lines. Confirm which wording the user intended.",
    "competing_attempts": "Other attempts make the effect of the change uncertain.",
    "review_declined": "The operator declined the proposal. No revised step ran for this review.",
    "resource_changed": "The protected input changed. The previous proposal cannot be used.",
    "tied_options": "The best candidates tied. History cannot choose a literal value.",
    "insufficient_current_evidence": "The local evidence does not support a unique correction.",
    "source_file_unchanged": "The file requires manual inspection. No source was edited.",
    "no_retry_authority": "A repeatable read failed temporarily. No additional attempt was approved.",
    "history_changed": "A new graph snapshot appeared during review. The two assessments cannot be combined.",
    "history_unavailable": "The local history could not be validated. Check the graph before relying on prior results.",
    "assessment_unavailable": "The checks could not be reconciled. Inspect the original workflow.",
    "workflow_verified": "The original verifier confirmed all required steps.",
}

_CSS = """
main{overflow-wrap:anywhere}header{border-top:4px solid #14766d;padding-top:18px}
.totals{grid-template-columns:repeat(3,1fr);background:#122f42;color:white;border-radius:14px;padding:20px}
.totals dt{color:#d2e3ec}.totals dd{font-size:27px}article h2{font-size:22px}
section{border-top:1px solid #d7e1e9;padding:17px 0 6px}section h3{font-size:18px;margin:4px 0 7px}
.neutral{background:#e3eef7;color:#164466}.finding{gap:14px}.finding div{flex:1 1 115px}
.finding b{display:block;font-size:18px}table{width:100%;border-collapse:collapse;font-size:14px}
th,td{text-align:left;padding:7px 5px;border-bottom:1px solid #dce5e8}
th{background:#edf4f7}.closing{margin-top:14px;padding:12px 14px;border-left:4px solid #5e8094;background:#f3f7fa}
@media(max-width:600px){.totals{grid-template-columns:1fr;padding:14px}.totals div{display:flex;align-items:center;
justify-content:space-between}.totals dd{font-size:20px}.finding div{flex-basis:42%}th,td{font-size:12px}}
"""


def _why(decision):
    key = decision["reason"]
    return _WHY.get(key, _text(key).capitalize())


def _metrics(prior):
    score = prior["support_score"]
    cells = (("Prior verified", prior["current_verified"]), ("Contexts", prior["verified_contexts"]),
             ("Matching context", prior["matching_verified"]), ("Support", f"{score:.3f}" if score is not None else "—"))
    return '<div class="finding">' + "".join(
        f"<div><small>{name}</small><b>{_text(value)}</b></div>" for name, value in cells) + "</div>"


def _table(local):
    rows = "".join(f"""<tr><td>{_text(c['option'])}</td><td>{_text(c['required_calls'])}</td>
        <td>{_text(c['edit_distance'])}</td><td>{_text(c['supporting_lines'] or '—')}</td></tr>"""
                   for c in local["candidates"])
    return f"""<details><summary>Compare options and inspect risk</summary>
    <p>Proposed option {_text(local['proposed_option'])} · {_text(local['risk'])} ·
    {_text(local['blocked_steps'])} dependent steps skipped · {_text(local['remaining_calls'])} calls left</p>
    <table><thead><tr><th>Option</th><th>Calls needed</th><th>Edits</th><th>Matching lines</th></tr></thead>
    <tbody>{rows}</tbody></table>
    <p>Before approval · {', '.join(_text(c) for c in local['review_checks'])}</p>
    <p>Local check · {_text(local['check'])} · Final proof required · {_text(local['proof_required'])}</p>
    </details>"""


def _decision(d):
    prior, pick = d.get("history"), d["recommendation"]
    domain = _text(d.get("domain", "supervisor"))
    option = f" · Option {_text(pick['option'])} · {_text(pick['action'])}" if pick else ""
    summary = _metrics(prior) if prior else ""
    local = _table(d["local"]) if "local" in d else ""
    if prior:
        local += f"""<details><summary>History and exclusions</summary>
        <p>Window of {_text(prior['window'])} workflows · {_text(prior['current_resolved'])} comparable resolved attempts</p>
        <p>Retained failures · {_text(prior['retained_failures'])} &nbsp; Inconclusive · {_text(prior['retained_inconclusive'])}
        &nbsp; Conflicts · {_text(prior['retained_conflicts'])}</p>
        <p>{', '.join(_text(r) for r in prior['reasons']) or 'Corroborated by earlier workflows'}</p>
        <code>{escape(prior['group_id'])}</code></details>"""
    return f"""<section><small>{domain} · {_text(d.get('code', d['reason']))}</small>
    <h3>{_ROUTES[d['route']]}{option}</h3><p>{_why(d)}</p>{summary}{local}</section>"""


def render(data):
    demo = data["kind"] == "strategy_experiment"
    entries = data["examples"] if demo else [dict(title="Workflow", report=data)]
    reviews = [d for item in entries for d in item["report"]["reviews"]]
    picks = sum(d["recommendation"] is not None for d in reviews)
    counts = (("Cases shown", len(entries)), ("Corrections recommended", picks),
              ("Reviews without endorsement", len(reviews) - picks))
    totals = "".join(f"<div><dt>{name}</dt><dd>{count}</dd></div>" for name, count in counts)
    links, cards = [], []
    for i, item in enumerate(entries, 1):
        title, result = escape(item["title"]), item["report"]
        links.append(f'<a href="#case-{i}">{i:02d} · {title}</a>')
        decisions = result["reviews"] or [result["advice"]]
        history = "".join(_decision(d) for d in decisions)
        if not result["reviews"] and result["outcomes"]:
            incident = result["outcomes"][-1]
            history = _decision(dict(result["advice"], domain=incident["domain"], code=incident["code"]))
        verdicts = " · ".join(_text(o["verdict"]) for o in result["outcomes"])
        outcome = _why(result["advice"]) if result["reviews"] else _text(result["workflow_status"]).capitalize()
        tone = "ok" if result["workflow_verified"] else "hold"
        cards.append(f"""<article id="case-{i}"><div class="heading">
        <small>{i:02d} / Tool calls · {_text(result['calls'])} / Revisions · {_text(result['replans'])}</small>
        <span class="badge {tone}">{_text(result['workflow_status']).capitalize()}</span></div>
        <h2>{title}</h2>{history}<div class="closing"><b>Outcome</b> · {outcome}
        <br>8A evidence · {verdicts or 'No incident assessment'}</div><a class="top" href="#top">Back to overview ↑</a></article>""")
    label = "Isolated demo · fixture approvals · simulated busy reads" if demo else "Supervised local workflow"
    page = _PAGE.replace("Recovery evidence", "Strategy selection").replace("</style>", _CSS + "</style>")
    return page + f"""<main id="top"><header><small>AutoCurix AI &nbsp; / &nbsp; 8B</small>
    <h1>Which recovery should we review?</h1><p>{label}</p></header><dl class="totals">{totals}</dl>
    <aside><b>Read each decision in order</b><p>Recommendations describe the evidence available before approval.
    The final badge shows the workflow outcome. A decline or a changed input can stop a supported correction.
    Support measures historical evidence strength. Only a separate approval permits a revised call.</p></aside>
    <nav aria-label="Cases">{''.join(links)}</nav>{''.join(cards)}</main></body></html>"""
