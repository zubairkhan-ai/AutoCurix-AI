"""Bounded, escaped, evidence-based reports; no executable HTML or LLM claims."""
import hashlib
import html
import json
import re
from .failures import FailureSignal

TOOLS = {'analyze_dataset','train_classifier','train_regressor','forecast_series','automl_search','inspect_model','inspect_dataset','profile_dataset','preprocess_dataset','explore_clusters'}
ARTIFACT_TOOLS = {'visualize_dataset','explain_model','visualize_forecast'}

def fail(message, code='REPORT_INVALID'):
    raise FailureSignal(message, code, 'DATA_VALIDATION', 'reporting')

def report(config, output_name, evidence):
    if not isinstance(output_name,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.(html|json)',output_name):
        fail('Expected simple HTML or JSON filename','REPORT_PATH_INVALID')
    root=config.workspace/'artifacts'
    if root.is_symlink() or not root.resolve().is_relative_to(config.workspace.resolve()):
        fail('Unsafe report directory','REPORT_PATH_INVALID')
    path=root/output_name
    if path.exists() or path.is_symlink(): raise FileExistsError('Report already exists')
    if not isinstance(evidence,list) or not 1<=len(evidence)<=20: fail('Expected 1-20 evidence records')
    findings=[]; charts=[]
    for item in evidence:
        if not isinstance(item,dict) or item.get('tool') not in TOOLS|ARTIFACT_TOOLS: fail('Unsupported evidence tool')
        status=item.get('status'); tool=item['tool']
        if status=='ok':
            r=item.get('result')
            if not isinstance(r,dict): fail('Missing evidence result')
            if tool in ARTIFACT_TOOLS:
                name=r.get('artifact','')
                if not isinstance(name,str) or not re.fullmatch(r'artifacts/[A-Za-z0-9][A-Za-z0-9_-]{0,79}\.png',name): fail('Invalid chart reference')
                p=root/name.split('/')[1]
                if p.is_symlink() or not p.is_file() or p.stat().st_size>10_000_000: fail('Chart unavailable')
                data=p.read_bytes()
                if not data.startswith(b'\x89PNG\r\n\x1a\n') or hashlib.sha256(data).hexdigest()!=r.get('sha256'): fail('Chart integrity mismatch','REPORT_ARTIFACT_INTEGRITY')
                charts.append(p.name)
            findings.append({'tool':tool,'status':status,'summary':{k:r[k] for k in ('rows','column_count','missing_cells','duplicates','completeness_pct','model','train_rows','test_rows','accuracy','macro_f1','mae','rmse','r2','smape','baseline_mae','metrics','holdout_metrics','best_parameters','fit_scope') if k in r}})
        elif status=='tool_failed' and isinstance(item.get('failure_code'),str):
            findings.append({'tool':tool,'status':status,'failure_code':item['failure_code'],'error':item.get('error')})
        elif status in {'recovered','approval_required','stopped','retry_budget_exhausted','verification_failed'} and isinstance(item.get('history'),list):
            findings.append({'tool':tool,'status':status,'attempts':item.get('attempts'),'retries':item.get('retries'),'verified':item.get('verified')})
        else: fail('Invalid evidence envelope')
    payload={'schema_version':1,'provenance':'supplied_tool_envelopes_not_independently_authenticated','findings':findings,'charts':charts,'limitations':['Metrics are reported as supplied; no independent quality or causal validation.','Dataset and model results may refer to different runs.'],'evidence':evidence}
    try: raw=json.dumps(payload,ensure_ascii=True,allow_nan=False,indent=2)
    except (ValueError,TypeError,RecursionError) as exc: fail('Evidence must be finite JSON')
    if len(raw)>2_000_000: fail('Report exceeds evidence budget','REPORT_SIZE_LIMIT')
    if output_name.endswith('.html'):
        esc=html.escape
        sections=''.join('<section><h2>'+esc(f['tool'])+'</h2><pre>'+esc(json.dumps(f,indent=2))+'</pre></section>' for f in findings)
        images=''.join('<figure><img src="'+esc(n,quote=True)+'" alt="'+esc(n,quote=True)+'"><figcaption>'+esc(n)+'</figcaption></figure>' for n in charts)
        raw='<!doctype html><html lang="en"><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; img-src \'self\' file:; style-src \'unsafe-inline\'"><title>AutoCurix AI Evidence Report</title><style>body{font:16px system-ui;max-width:960px;margin:40px auto;padding:20px;color:#172b3a}h1,h2{color:#135c65}section,figure{border:1px solid #ccd6db;padding:18px;margin:16px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere}img{max-width:100%}</style><h1>AutoCurix AI Evidence Report</h1><p>Evidence records: '+str(len(evidence))+'</p><p>'+esc(' '.join(payload['limitations']))+'</p>'+sections+images+'<details><summary>Full evidence and provenance</summary><pre>'+esc(raw)+'</pre></details></html>'
    data=raw.encode('utf-8')
    if len(data)>4_000_000: fail('Report exceeds output budget','REPORT_SIZE_LIMIT')
    with path.open('xb') as f: f.write(data)
    return {'artifact':'artifacts/'+output_name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest(),'evidence_count':len(evidence),'findings':findings,'charts':charts}
