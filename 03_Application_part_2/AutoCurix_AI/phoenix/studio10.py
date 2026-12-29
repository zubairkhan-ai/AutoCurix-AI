"""Workflow normalization, evidence summaries and reviewed recovery strategies."""
import re

_GENERIC = re.compile(
    r'(?i)(?:then )?(?:draft|prepare|write|compose|create) (?:a |an |the )?'
    r'(?:summary |combined |final )?e-?mail(?: (?:from|of|with) (?:all )?(?:the )?'
    r'(?:checked |verified )?(?:results|findings|outputs))?[.!]?')


def consolidate(rows):
    """Map old 1-based dependencies to canonical rows, retaining distinct scopes."""
    mapping, seen, result = {}, {}, []
    for index, row in enumerate(rows, 1):
        parents = list(dict.fromkeys(mapping[p] for p in row['after']))
        text = ' '.join(row['text'].split())
        summary = row['tool'] == 'brief' and _GENERIC.fullmatch(text)
        if summary:
            # Aggregate evidence leaves, never recursively quote a previous brief.
            def leaves(i):
                node = result[i-1]
                if node['tool'] == 'brief':
                    return [k for p in node['after'] for k in leaves(p)]
                return [i]
            parents = list(dict.fromkeys(k for i in parents for k in leaves(i)))
        key = (row['tool'], 'generic' if summary else row['text'].strip(), tuple(sorted(parents)))
        if key not in seen:
            result.append(dict(row, after=parents))
            seen[key] = len(result)
        elif summary and len(text) > len(result[seen[key]-1]['text']):
            result[seen[key]-1]['text'] = row['text']
        mapping[index] = seen[key]
    return result


def describe(step):
    out = step.get('output') or {}
    tool = step['tool']
    if step.get('status') != 'checked':
        return step.get('error') or step.get('status','pending')
    if tool == 'summary':
        return f"{out['rows']} rows, {out['features']} columns, {out['missing']} missing cells."
    if tool == 'analysis':
        return f"{out['rows']} rows profiled across {len(out['columns'])} columns."
    if tool in ('debug','generate','test'):
        count = out.get('examples_passed',0)
        method = out.get('repair_method','Syntax valid')
        detail=out.get('verification14',{})
        branches=detail.get('branches_total',0)
        scope=f" Branch outcomes checked {detail['branches_checked']}/{branches}." if branches else ''
        return method + (f'. {count} examples passed.' if count else '. Behavior untested.') + scope
    if tool == 'report':
        return out['report'][:4000]
    if tool == 'research':
        return f"{len(out['references'])} cited passages."
    if tool == 'train':
        metrics = out.get('metrics',out)
        values = ', '.join(f'{k} {v}' for k,v in metrics.items() if isinstance(v,(float,int))) if isinstance(metrics,dict) else ''
        return 'Verified training for '+step['target']+'. '+values[:400]
    if tool == 'brief':
        return 'Combined draft prepared for review.'
    fields = out.get('fields') or {}
    if fields.get('invoice'):
        return (f"Invoice {fields['invoice']} · subtotal {fields['subtotal']} + tax {fields['tax']} "
                f"= {fields['total']}"+(' '+fields['currency'] if fields.get('currency') else '')+". Draft prepared. "+(out.get('warning','') if tool=='audit' else ''))
    return str(out.get('subject','Draft ready'))+' · prepared for review.'


def report(plan):
    steps = plan['stages']
    lines = ['AutoCurix AI · Workflow report', plan['goal'], '',
             f"{plan['status'].upper()} · {sum(s['status']=='checked' for s in steps)}/{len(steps)} checked"
             f" · {plan['elapsed_ms']/1000:.2f} s", 'Run '+plan['id']]
    for step in steps:
        lines.extend(['',f"{step['id']}. {step['domain']} · {step['label']} [{step['status']}]",
                      describe(step)])
        if step.get('name'):
            lines.append('Source · '+step['name'])
        if step.get('recovery12'):
            r=step['recovery12']
            lines.append('Reviewed recovery · '+r['method']+' · '+r['cause'])
            if r.get('trace'):
                lines.append('Candidate checks · '+str(r['probes']))
                lines.extend('  '+t['method']+' · '+t['state'] for t in r['trace'])
            if r['transfer']:
                lines.append('Related domains · '+', '.join(r['transfer']))
        if step.get('after'):
            lines.append('Inputs · '+', '.join(map(str,step['after'])))
        if step.get('strategy'):
            lines.append('Next action · '+step['strategy'])
        if step.get('diagnosis'):
            lines.append('Likely cause · '+step['diagnosis']['cause'])
    return '\n'.join(lines)


def revise(plan, old):
    """Change only the review proposal. Existing approval and fingerprint checks still apply."""
    for step, prior in zip(plan['stages'], old['stages']):
        if prior['status'] != 'failed':
            continue
        tool = step['tool']
        options = step.get('options',[])
        if tool in ('debug','generate'):
            for option in options:
                option['repair_once'] = True
            message = 'Allow one additional local model correction using verification feedback. Review tests.'
        elif tool == 'research' and options and options[0]['name'] in ('Wikipedia search','Crossref'):
            failed = {a.get('name') for a in prior.get('attempts',[]) if a.get('status')=='failed'}
            options.sort(key=lambda o:o['name'] in failed)
            message = 'Review provider order and query. Only approved providers may be called.'
        else:
            message = prior.get('strategy','Recheck updated evidence.')
        step['strategy'] = message
        if step.get('advice'):
            advice = step['advice']
            advice['message'] = message+' '+advice['message']
            if options:
                advice['source'] = options[0]['name']
            if advice['confidence'] != 'clarify':
                advice['confidence'] = 'confirm'
            plan['needs_review'] = True


def strategy(step):
    return {'Data science':'Review CSV headers and target spelling, then recheck the input.',
            'Software engineering':'Review the failing case and request a corrected draft.',
            'Research':'Review terms and source relevance or choose another approved provider.',
            'Business automation':'Reconcile invoice fields and check the draft before delivery.'}[step['domain']]
