"""Live opt-in decomposition preview; never executes."""
import argparse
import json
from .config import Config
from .llm import OllamaClient
from .domain_adapters import build_registry, register_software_probe
from .staged_understanding import StagedTaskInterpreter
from .decomposition import DecompositionEngine

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request")
    args=parser.parse_args()
    config=Config.from_env()
    registry=build_registry(config)
    register_software_probe(registry)
    model=OllamaClient(config)
    result=DecompositionEngine(registry,StagedTaskInterpreter(registry,model),model).preview(args.request)
    print(json.dumps(result,indent=2))
    return 0 if result["status"]=="planned" else 1

if __name__=="__main__":
    raise SystemExit(main())
