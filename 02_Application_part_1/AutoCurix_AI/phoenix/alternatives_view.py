"""Standalone, escaped comparison report with no remote resources or scripts."""
from html import escape

from .reasoning_view import _PAGE, _text

_ROUTES = {
    "supported_review": ("Supported for review", "Current checks and earlier workflows support reviewing this correction."),
    "inspect": ("Inspect the change", "Local checks passed. Review the intended meaning separately."),
    "investigate_history": ("Investigate history", "Previous outcomes include contradictory or incomplete evidence."),
    "clarify": ("Clarify intent", "The alternatives differ in coverage or no unique choice is available. Confirm the intended evidence."),
    "no_viable_option": ("Withheld", "The candidate did not pass the extra checks. Inspect the input."),
    "manual_source_review": ("Manual source review", "Inspect the module locally. No file was edited."),
    "collect_evidence": ("More evidence needed", "A grounded replacement could not be established."),
    "check_resource": ("Check resource", "Review resource availability and the original retry permission."),
    "stopped": ("Stopped", "The supervisor stopped this workflow."),
    "comparison_unavailable": ("Unavailable", "The comparison could not be validated. Inspect the original review."),
}
_STYLE = """
main{overflow-wrap:anywhere}header{border-top:4px solid #14766d;padding-top:20px}
h1{line-height:1.15;margin:20px 0 14px}h2{font-size:22px;margin:12px 0}
.metrics{grid-template-columns:repeat(4,1fr);background:#112f42;color:white;border-radius:14px;padding:20px}
.metrics dt{color:#c8dfeb}.metrics dd{font-size:27px}section{border-top:1px solid #d5e2e9;margin:18px 0;padding:15px 0 0}
.choices{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(215px,100%),1fr))}
.choice{border:1px solid #cadde3;border-radius:9px;background:#f3f7fa;padding:14px}
.choice b{display:block;margin:4px 0}.choice p{margin:5px 0;font-size:14px}
.live{background:#e3f5f0;border-color:#91cabb}.ending{background:#e8f0f7;padding:11px 14px;border-radius:9px;margin-top:12px}
@media(max-width:720px){.metrics{grid-template-columns:1fr 1fr}.metrics dd{font-size:21px}}"""


def _panel(p):
    label, why = _ROUTES[p["route"]]
    if p["status"] != "compared":
        return f'<section><b>{label}</b><p>{why}</p></section>'
    cards = ['<div class="choice"><small>Control</small><b>Keep input unchanged</b>'
             '<p>The original condition still fails. No retry was run.</p></div>']
    for o in p["options"]:
        n = o["option"]
        live = n in p["frontier"]
        facts = " · ".join(f"{_text(k)} {_text(v)}" for k, v in o.get("facts", {}).items())
        status = ("Kept for comparison" if live else "Dominated") if o["status"] == "feasible" else "Rejected"
        metric = f'{_text(o["edits"])} edits · {_text(o["calls"])} planned calls' if "calls" in o else ""
        cards.append(f"""<div class="choice {'live' if live else ''}"><small>Option {_text(n)}</small>
        <b>{status}</b><p>{metric}</p><p>{facts}</p><p>{_text(o.get('reason') or '')}</p></div>""")
    prior = p["prior"]
    context = ("A stopped case cannot provide its own historical support." if prior is None else
               f"Prior verified · {_text(prior['current_verified'])} &nbsp; Contexts · {_text(prior['verified_contexts'])}"
               f" &nbsp; Matching runs · {_text(prior['matching_verified'])} &nbsp; 8B · {_text(prior['advice'])}")
    pairs = "".join(f"""<p>Options {_text(q['left'])} and {_text(q['right'])} · {_text(q['relation'])}
    · Shared lines {_text(q['shared'])} · Only left {_text(q['left_only'])} · Only right {_text(q['right_only'])}</p>"""
                    for q in p["pairs"])
    return f"""<section><div class="heading"><small>{_text(p['domain'])} / {_text(p['capability'])}</small>
    <b>{label}</b></div><p>{why}</p><div class="choices">{''.join(cards)}</div>{pairs}
    <details><summary>Evidence and workflow impact</summary><p>{context}</p>
    <p>Predicate · {_text(p['condition'])} &nbsp; Required proof · {_text(p['proof'])}</p>
    <p>Prefix checked · {_text(p['prefix_checks'])} &nbsp; Blocked steps · {_text(p['blocked_steps'])}
    &nbsp; Original offer · {_text(p['original_offer'] or 'none')}</p></details>
    <div class="ending">Observed outcome · {_text(p['outcome'])}</div></section>"""


def render(data):
    demo = data["kind"] == "alternative_experiment"
    entries = data["examples"] if demo else [dict(title="Local workflow", report=data)]
    panels = [p for e in entries for p in e["report"]["comparisons"]]
    metrics = [("Cases shown", len(entries)), ("Options checked", sum(len(p["options"]) for p in panels)),
               ("Clarifications", sum(p["route"] == "clarify" for p in panels)),
               ("Verified effects", sum(p["outcome"] == "verified_local_effect" for p in panels))]
    totals = "".join(f"<div><dt>{k}</dt><dd>{n}</dd></div>" for k, n in metrics)
    links, cards = [], []
    for i, e in enumerate(entries, 1):
        title, r = escape(e["title"]), e["report"]
        links.append(f'<a href="#case-{i}">{i:02d} · {title}</a>')
        sections = "".join(_panel(p) for p in r["comparisons"]) or "<p>No comparison was needed or available.</p>"
        tone = "ok" if r["workflow_verified"] else "hold"
        cards.append(f"""<article id="case-{i}"><div class="heading">
        <small>{i:02d} / {_text(r['calls'])} calls / {_text(r['revisions'])} revisions</small>
        <b class="badge {tone}">{_text(r['workflow_status']).capitalize()}</b></div>
        <h2>{title}</h2>{sections}<a class="top" href="#top">Overview ↑</a></article>""")
    page = _PAGE.replace("Recovery evidence", "Recovery alternatives").replace("</style>", _STYLE + "</style>")
    subtitle = "Isolated demo · local tools · fixture approvals" if demo else "Local workflow · supervised review"
    return page + f"""<main id="top"><header><small>AutoCurix AI / 8D</small>
    <h1>Which corrections preserve the evidence?</h1><p>{subtitle}</p></header><dl class="metrics">{totals}</dl>
    <aside><b>How to read the comparison</b><p>Green options remain in consideration. An option can
    dominate another only if it covers all the same lines and uses no more edits or calls, with at least
    one improvement. Only an approved, executed revision can earn a verified effect. History applies to
    the strategy as a whole. Counts include the displayed cases only.</p></aside>
    <nav aria-label="Cases">{''.join(links)}</nav>{''.join(cards)}</main></body></html>"""
