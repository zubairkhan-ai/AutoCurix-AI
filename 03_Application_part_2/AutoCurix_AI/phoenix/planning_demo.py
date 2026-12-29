"""Live understanding-to-plan preview; never invokes capabilities."""
import argparse
import json
from .config import Config
from .llm import OllamaClient
from .domain_adapters import build_registry, register_software_probe
from .staged_understanding import StagedTaskInterpreter
from .planning import PlanningEngine

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request")
    args=parser.parse_args()
    config=Config.from_env()
    registry=build_registry(config)
    register_software_probe(registry)
    interpretation=StagedTaskInterpreter(registry,OllamaClient(config)).understand(args.request)
    plan=PlanningEngine(registry).plan(interpretation)
    print(json.dumps({"interpretation":interpretation,"plan":plan},indent=2))
    return 0 if plan["status"]=="planned" else 1

if __name__=="__main__":
    raise SystemExit(main())
