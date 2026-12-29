"""Live opt-in dependency preview; never executes."""
import argparse
import json
from .config import Config
from .llm import OllamaClient
from .domain_adapters import build_registry, register_software_probe, artifact_dependency_roles
from .staged_understanding import StagedTaskInterpreter
from .decomposition import DecompositionEngine
from .dependencies import DependencyEngine

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request")
    args=parser.parse_args()
    config=Config.from_env()
    registry=build_registry(config)
    register_software_probe(registry)
    model=OllamaClient(config)
    result=DependencyEngine(DecompositionEngine(registry,StagedTaskInterpreter(registry,model),model), registry=registry, roles=artifact_dependency_roles()).preview(args.request)
    print(json.dumps(result,indent=2))
    return 0 if result["status"]=="planned" else 1

if __name__=="__main__":
    raise SystemExit(main())
