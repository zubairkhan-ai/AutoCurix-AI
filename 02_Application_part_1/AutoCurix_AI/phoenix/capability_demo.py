"""Local integration smoke test, no workspace writes beyond initialization."""
import json
from .config import Config
from .domain_adapters import build_registry, register_software_probe

def main():
    config=Config.from_env(); config.initialize()
    registry=build_registry(config); register_software_probe(registry)
    results={'catalog_count':len(registry.discover()),'domains':sorted({c['domain'] for c in registry.discover()}),'checks':{}}
    for key,name,args in [('datasets','list_datasets',{}),('syntax','check_python_syntax',{'source':'x = 1'}),('invalid_syntax','check_python_syntax',{'source':'x ='}),('unknown','unknown',{}),('invalid_args','train_classifier',{'file_name':'customers.csv','target':'purchased','unexpected':True}),('approval','clean_dataset',{'file_name':'customers.csv','output_name':'never_written.csv'})]:
        results['checks'][key]=registry.invoke(name,args)
    expected={'datasets':'ok','syntax':'ok','invalid_syntax':'PYTHON_SYNTAX_ERROR','unknown':'UNKNOWN_CAPABILITY','invalid_args':'INVALID_CAPABILITY_ARGUMENTS','approval':'CAPABILITY_APPROVAL_REQUIRED'}
    results['passed']=all(results['checks'][k].get('failure_code',results['checks'][k]['status'])==v for k,v in expected.items())
    print(json.dumps(results,indent=2,allow_nan=False)); return 0 if results['passed'] else 1
if __name__=='__main__': raise SystemExit(main())
