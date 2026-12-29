"""Live local-model acceptance checks; no tool execution."""
import json
import argparse
from time import perf_counter
from .config import Config
from .llm import OllamaClient
from .domain_adapters import build_registry, register_software_probe
from .staged_understanding import StagedTaskInterpreter as TaskInterpreter

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("--expanded",action="store_true"); parser.add_argument("--repeat",type=int,choices=(1,2,3),default=1); args=parser.parse_args()
    config=Config.from_env(); registry=build_registry(config); register_software_probe(registry)
    interpreter=TaskInterpreter(registry,OllamaClient(config))
    cases=[('Train a classification model on customers.csv with target purchased.', 'understood','train_classifier'),('Check Python syntax of x = 1','understood','check_python_syntax'),('Train a classifier on customers.csv.','clarification_required','train_classifier'),('Book a flight to Tokyo.','unsupported',None)]
    if args.expanded:
        cases += [("Fit a classifier using customers.csv to predict purchased.","understood","train_classifier"),("Validate the Python code print(123) for syntax errors.","understood","check_python_syntax"),("Train a regression model on houses.csv with target price.","understood","train_regressor"),("Check Python syntax.","clarification_required","check_python_syntax"),("Send an email to my manager.","unsupported",None)]
    results=[]
    for request,status,name in cases*args.repeat:
        start=perf_counter()
        result=interpreter.understand(request)
        expected_entities = [ {'file_name':'customers.csv','target':'purchased'}, {'source':'x = 1'}, {'file_name':'customers.csv'}, {}, {'file_name':'customers.csv','target':'purchased'}, {'source':'print(123)'}, {'file_name':'houses.csv','target':'price'}, {}, {} ][len(results)%len(cases)]
        selected=result.get('capabilities',[])
        passed=result['status']==status and ([c['name'] for c in selected]==([name] if name else [])) and (not name or selected[0]['entities']==expected_entities)
        expected_questions = ([f'Provide {arg} for {name}.' for arg in ({'train_classifier':['target'],'check_python_syntax':['source']}[name])] if status=='clarification_required' else [])
        passed = passed and result.get('questions',[]) == expected_questions
        results.append({'request':request,'expected_status':status,'passed':passed,'seconds':perf_counter()-start,'result':result})
    passed=all(r['passed'] for r in results)
    print(json.dumps({'passed':passed,'model':config.model,'passed_count':sum(r['passed'] for r in results),'total':len(results),'checks':results},indent=2,ensure_ascii=True))
    return 0 if passed else 1
if __name__=='__main__':
    raise SystemExit(main())
