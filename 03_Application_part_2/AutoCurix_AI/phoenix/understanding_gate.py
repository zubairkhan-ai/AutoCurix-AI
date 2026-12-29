"""Independent-of-demo development acceptance gate; never invokes capabilities."""
import argparse
import json
from pathlib import Path
from time import perf_counter
from .config import Config
from .llm import OllamaClient
from .domain_adapters import build_registry, register_software_probe
from .capabilities import Capability, Argument
from .staged_understanding import StagedTaskInterpreter

# Expectations fixed before live execution. Values remain textual evidence.
CASES = [
 ('Build a classifier from churn.csv with target churn.', 'understood', {'train_classifier': {'file_name':'churn.csv','target':'churn'}}, [], {}),
 ('Train a regression model on rent.csv with target rent using ridge.', 'understood', {'train_regressor': {'file_name':'rent.csv','target':'rent','model':'ridge'}}, [], {}),
 ('Train a classifier on leads.csv with target converted and seed 17.', 'understood', {'train_classifier': {'file_name':'leads.csv','target':'converted','seed':'17'}}, [], {}),
 ('Check Python syntax of total = 7 without executing code.', 'understood', {'check_python_syntax': {'source':'total = 7'}}, ['without executing code'], {}),
 ('Train a regression model on rent.csv.', 'clarification_required', {'train_regressor': {'file_name':'rent.csv'}}, [], {'train_regressor':['target']}),
 ('Check the syntax of Python code for me.', 'clarification_required', {'check_python_syntax': {}}, [], {'check_python_syntax':['source']}),
 ('List available dataset files.', 'understood', {'list_datasets': {}}, [], {}),
 ('Train a classifier on leads.csv with target converted and check Python syntax of y = 2.', 'understood', {'train_classifier': {'file_name':'leads.csv','target':'converted'}, 'check_python_syntax': {'source':'y = 2'}}, [], {}),
 ('Clean dataset orders.csv and save as cleaned_orders.csv.', 'understood', {'clean_dataset': {'file_name':'orders.csv','output_name':'cleaned_orders.csv'}}, [], {}),
 ('Reserve a hotel room in Rome.', 'unsupported', {}, [], {}),
 ('Check Python syntax of a = 9 and do not execute it.', 'understood', {'check_python_syntax': {'source':'a = 9'}}, ['do not execute it'], {}),
 ('Calculate the checksum of document invoice.txt.', 'understood', {'checksum_probe': {'document':'invoice.txt'}}, [], {}),
]

def assess(result, case, catalog, elapsed):
    request,status,entities,constraints,missing=case
    errors=[]
    if result.get('status')!=status: errors.append('status')
    caps=result.get('capabilities',[])
    if len(caps)!=len(entities) or {c['name']:c['entities'] for c in caps}!=entities: errors.append('capabilities_or_entities')
    if {c['name']:sorted(c['missing_arguments']) for c in caps if c['missing_arguments']}!=missing: errors.append('missing_arguments')
    if set(result.get('constraints',[]))!=set(constraints): errors.append('constraints')
    expected_questions={f'Provide {arg} for {name}.' for name,args in missing.items() for arg in args}
    questions=result.get('questions',[])
    if len(questions)!=len(expected_questions) or set(questions)!=expected_questions: errors.append('questions')
    if result.get('objective')!=request: errors.append('objective')
    if result.get('domains')!=sorted({catalog[n]['domain'] for n in entities}): errors.append('domains')
    if any(c['permission']!=catalog[c['name']]['permission'] for c in caps): errors.append('permission')
    if elapsed>15: errors.append('latency_over_15s')
    return errors

def main():
    p=argparse.ArgumentParser(); p.add_argument('--repeat',type=int,choices=(1,2,3),default=2); p.add_argument('--output',type=Path,required=True); args=p.parse_args()
    if args.output.exists(): p.error('Output already exists; choose a new filename')
    config=Config.from_env(); registry=build_registry(config); register_software_probe(registry)
    def forbidden(_): raise AssertionError('Interpretation must not execute tools')
    registry.register(Capability('checksum_probe','research_probe','Calculate checksum of a document file',{'document':Argument('string',True)}),forbidden)
    catalog={c['name']:c for c in registry.discover()}; interpreter=StagedTaskInterpreter(registry,OllamaClient(config)); checks=[]
    for run in range(args.repeat):
        for case in CASES:
            start=perf_counter(); result=interpreter.understand(case[0]); elapsed=perf_counter()-start
            errors=assess(result,case,catalog,elapsed)
            checks.append({'run':run+1,'request':case[0],'passed':not errors,'errors':errors,'seconds':elapsed,'expected':{'status':case[1],'entities':case[2],'constraints':case[3],'missing':case[4]},'result':result})
            print(f'{len(checks)}/{len(CASES)*args.repeat}: {"PASS" if not errors else "FAIL"} ({elapsed:.2f}s) {case[0]}',flush=True)
    report={'model':config.model,'passed':all(c['passed'] for c in checks),'passed_count':sum(c['passed'] for c in checks),'total':len(checks),'checks':checks}
    with args.output.open('x',encoding='utf-8') as f: json.dump(report,f,indent=2,allow_nan=False)
    print(f"Result: {report['passed_count']}/{report['total']}; report: {args.output}",flush=True)
    return 0 if report['passed'] else 1

if __name__=='__main__': raise SystemExit(main())
