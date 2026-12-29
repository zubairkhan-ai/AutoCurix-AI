"""Explicit local diagnostic capture; never invokes a capability."""
import json
from .config import Config
from .llm import OllamaClient
from .domain_adapters import build_registry, register_software_probe
from .staged_understanding import StagedTaskInterpreter as TaskInterpreter

class Capture:
    def __init__(self, client):
        self.client=client
        self.calls=[]
    def generate(self,prompt,schema):
        raw=self.client.generate(prompt,schema)
        self.calls.append({'prompt_chars':len(prompt),'schema':schema,'raw_response':raw[:32000]})
        return raw

def main():
    config=Config.from_env()
    registry=build_registry(config)
    register_software_probe(registry)
    checks=[]
    for request in ['Train a classification model on customers.csv with target purchased.', 'Check Python syntax of x = 1','Train a classifier on customers.csv.','Book a flight to Tokyo.']:
        capture=Capture(OllamaClient(config))
        result=TaskInterpreter(registry,capture).understand(request)
        checks.append({'request':request,'result':result,'calls':capture.calls})
    print(json.dumps({'model':config.model,'checks':checks},indent=2))

if __name__=='__main__': main()
