"""Domain-neutral capability boundary. Trusted adapters register explicitly."""
from dataclasses import dataclass
from copy import deepcopy
import json
import math
import re
from uuid import uuid4

TYPES = {'string': str, 'integer': int, 'number': (int,float), 'boolean': bool, 'array': list, 'object': dict}

@dataclass(frozen=True)
class Argument:
    kind: str
    required: bool = False
    nullable: bool = False
    choices: tuple = ()
    minimum: float | None = None
    maximum: float | None = None
    description: str = ""
    explicit_label: bool = False

    def validate(self, value):
        if value is None and self.nullable: return
        if not isinstance(value, TYPES[self.kind]) or (self.kind in ('integer','number') and isinstance(value,bool)):
            raise ValueError('Incorrect argument type')
        if self.kind == 'string' and (not value.strip() or len(value)>1000): raise ValueError('Invalid string length')
        if self.kind == 'number' and not math.isfinite(value): raise ValueError('Nonfinite number')
        if self.choices and value not in self.choices: raise ValueError('Unsupported argument value')
        if self.minimum is not None and value < self.minimum: raise ValueError('Argument below minimum')
        if self.maximum is not None and value > self.maximum: raise ValueError('Argument above maximum')

@dataclass(frozen=True)
class Capability:
    name: str
    domain: str
    description: str
    arguments: dict
    permission: str = 'read'
    result_fields: tuple = ()
    version: int = 1

    def schema(self):
        properties = {}
        for name,arg in self.arguments.items():
            p = {'type':[arg.kind,'null'] if arg.nullable else arg.kind}
            if arg.choices: p['enum']=list(arg.choices)
            if arg.minimum is not None: p['minimum']=arg.minimum
            if arg.maximum is not None: p['maximum']=arg.maximum
            if arg.description: p['description']=arg.description
            if arg.explicit_label: p['x-explicit-label']=True
            properties[name]=p
        return {'name':self.name,'domain':self.domain,'description':self.description,'version':self.version,
                'permission':self.permission,'input_schema':{'type':'object','properties':properties,'required':[n for n,a in self.arguments.items() if a.required],'additionalProperties':False},
                'output_schema':{'type':'object','required':list(self.result_fields)},'result_contract':'structured_envelope_v1'}

class CapabilityRegistry:
    def __init__(self):
        self._entries = {}
        self._optional_selectors = {}
        self._sentence_period_rules = {}

    def register_sentence_period_rule(self, name, field, rule):
        """Opt in a read-only text field to prose boundary detection.

        A trusted predicate inspects the lead-in and the candidate without
        the final period. It cannot supply a new value or change a contract.
        """
        contract = self._entries[name][0]
        arg = contract.arguments[field]
        key = (name, field)
        if (contract.permission != "read" or arg.kind != "string" or arg.choices
                or not callable(rule) or key in self._sentence_period_rules):
            raise ValueError("Expected a single rule for a free-text read argument")
        self._sentence_period_rules[key] = rule

    def sentence_period_rule(self, name, field):
        return self._sentence_period_rules.get((name, field))

    def register_optional_selector(self, name, field, values):
        """Trusted interpretation hints only. Invocation contracts stay unchanged."""
        contract = self._entries[name][0]
        arg = contract.arguments[field]
        if (arg.required or arg.kind != "string" or contract.permission != "read"
                or name in self._optional_selectors or isinstance(values, str)):
            raise ValueError("Expected a single optional read-only string selector")
        choices = tuple(values)
        if not choices or any(not isinstance(v, str) or not v.strip() for v in choices):
            raise ValueError("Expected non-empty selector names")
        self._optional_selectors[name] = (field, choices)

    def optional_selector(self, name):
        return self._optional_selectors.get(name)

    def register(self, contract, handler):
        if not isinstance(contract,Capability) or not callable(handler): raise ValueError('Invalid registration')
        if not all(re.fullmatch(r'[a-z][a-z0-9_]{0,79}',s) for s in (contract.name,contract.domain)): raise ValueError('Invalid identifier')
        if contract.name in self._entries: raise ValueError('Duplicate capability')
        if contract.permission not in ('read','write','execute','network'): raise ValueError('Invalid permission')
        if any(not isinstance(a,Argument) or a.kind not in TYPES for a in contract.arguments.values()): raise ValueError('Invalid argument contract')
        self._entries[contract.name]=(deepcopy(contract),handler)

    def discover(self, domain=None):
        return [c.schema() for c,_ in sorted(self._entries.values(),key=lambda x:x[0].name) if domain is None or c.domain==domain]

    def invoke(self,name,arguments,*,approved=()):
        def fail(code,message):
            return {'status':'tool_failed','tool':str(name)[:200],'error':message,'failure_code':code,'failure_id':str(uuid4()),'schema_version':1,'category':'CAPABILITY','stage':'capability_boundary','retryable':False,'evidence':{},'recovery_candidates':[]}
        if not isinstance(name,str) or name not in self._entries: return fail('UNKNOWN_CAPABILITY','Capability unavailable')
        c,handler=self._entries[name]
        try:
            if not isinstance(arguments,dict) or len(json.dumps(arguments,allow_nan=False).encode())>2_000_000: raise ValueError('Invalid argument payload')
            if set(arguments)-set(c.arguments): raise ValueError('Unknown argument')
            for key,arg in c.arguments.items():
                if key in arguments: arg.validate(arguments[key])
                elif arg.required: raise ValueError('Missing required argument: '+key)
        except (ValueError,TypeError,OverflowError,RecursionError) as exc: return fail('INVALID_CAPABILITY_ARGUMENTS',str(exc)[:300])
        if c.permission!='read' and name not in approved: return fail('CAPABILITY_APPROVAL_REQUIRED','Explicit capability approval required')
        try:
            result=handler(deepcopy(arguments))
            if not isinstance(result,dict) or result.get('tool')!=name: raise ValueError('Invalid result envelope')
            if result.get('status')=='ok':
                payload=result.get('result')
                if not isinstance(payload,dict) or not all(k in payload for k in c.result_fields): raise ValueError('Invalid result fields')
            elif result.get('status')!='tool_failed' or not isinstance(result.get('failure_code'),str): raise ValueError('Invalid failure envelope')
            json.dumps(result,allow_nan=False)
            return result
        except Exception as exc:
            return fail('CAPABILITY_HANDLER_FAILED','Handler or result contract failed: '+type(exc).__name__)
