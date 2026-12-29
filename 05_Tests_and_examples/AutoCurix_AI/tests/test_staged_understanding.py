import json
import pytest
from phoenix.capabilities import CapabilityRegistry, Capability, Argument
from phoenix.staged_understanding import StagedTaskInterpreter
from phoenix.llm import LLMError

class Model:
    def __init__(self,*answers): self.answers=iter(answers); self.calls=[]
    def generate(self,prompt,schema):
        self.calls.append(schema)
        value=next(self.answers)
        if isinstance(value,Exception): raise value
        return json.dumps(value)

@pytest.fixture
def registry():
    r=CapabilityRegistry()
    r.register(Capability('new_tool','future_domain','Read a thing',{'source':Argument('string',True)},permission='write'),lambda a:pytest.fail('Executed'))
    return r

def extract(source='abc',questions=None,constraints=None):
    return {'arguments':{'source':source},'questions':questions or [],'constraints':constraints or []}

@pytest.mark.parametrize('source,status',[('abc','understood'),('','clarification_required')])
def test_status_derived(registry,source,status):
    model=Model({'names':['new_tool']},extract(source))
    result=StagedTaskInterpreter(registry,model).understand('Read abc')
    assert result['status']==status and result['domains']==['future_domain']
    assert result['capabilities'][0]['permission']=='write'
    assert len(model.calls)==2

def test_unsupported(registry):
    model=Model({'names':[]})
    assert StagedTaskInterpreter(registry,model).understand('Book flight')['status']=='unsupported'
    assert len(model.calls)==1

@pytest.mark.parametrize('selection',[{'names':['invented']},{'names':[],'status':'understood'},{'names':'new_tool'}])
def test_bad_selection(registry,selection):
    result=StagedTaskInterpreter(registry,Model(selection)).understand('Read abc')
    assert result['status']=='invalid_llm_response' and result['stage']=='selection'

@pytest.mark.parametrize('data',[extract('invented'),extract(constraints=['destination']),{'arguments':{'unknown':'abc'},'questions':[],'constraints':[]},{**extract(),'approved':True}])
def test_bad_extraction(registry,data):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']},data)).understand('Read abc')
    assert result['status']=='invalid_llm_response' and result['stage']=='extraction:new_tool'

def test_ambiguity(registry):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']},extract(questions=['Which version?']))).understand('Read abc')
    assert result['status']=='clarification_required'

def test_offline(registry):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']},LLMError('offline'))).understand('Read abc')
    assert result['status']=='llm_unavailable' and result['stage']=='extraction:new_tool'


def test_sparse_missing(registry):
    model=Model({'names':['new_tool']},{'arguments':{},'questions':[],'constraints':[]})
    result=StagedTaskInterpreter(registry,model).understand('Read a thing')
    assert result['status']=='clarification_required'
    assert result['capabilities'][0]['missing_arguments']==['source']
    assert model.calls[1]['properties']['arguments']['required']==[]

@pytest.mark.parametrize('target',['purchased',''])
@pytest.mark.parametrize('invented',[False,True])
def test_recorded_classifier_failure(target,invented):
    from phoenix.config import Config
    from phoenix.domain_adapters import build_registry
    r=build_registry(Config.from_env())
    request='Train a classification model on customers.csv with target purchased.' if target else 'Train a classifier on customers.csv.'
    arguments={'file_name':'customers.csv'}
    if target: arguments['target']=target
    if invented:
        arguments.update(dict.fromkeys(['imputation','scaling','encoding','reduction','feature_count','power','balance','model'],''))
        arguments.update(seed='default_seed',target=target)
    model=Model({'names':['train_classifier']},{'arguments':arguments,'questions':[],'constraints':[]})
    result=StagedTaskInterpreter(r,model).understand(request)
    if invented:
        assert result['status']=='invalid_llm_response'
        assert result['validation_reason']=='Ungrounded entity: seed'
    else:
        assert result['status']==('understood' if target else 'clarification_required')
        assert result['capabilities'][0]['entities']==arguments
        assert model.calls[1]['properties']['arguments']['required']==[]

def test_explicit_optional_argument():
    r=CapabilityRegistry()
    r.register(Capability('probe','future_domain','Read a thing',{'source':Argument('string',True),'seed':Argument('integer')}),lambda a:pytest.fail('Executed'))
    model=Model({'names':['probe']},{'arguments':{'source':'abc','seed':'42'},'questions':[],'constraints':[]})
    result=StagedTaskInterpreter(r,model).understand('Read abc with seed 42')
    assert result['status']=='understood'
    assert result['capabilities'][0]['entities']=={'source':'abc','seed':'42'}


def test_duplicate_normalization(registry):
    model=Model({'names':['new_tool','new_tool']},extract())
    result=StagedTaskInterpreter(registry,model).understand('Read abc')
    assert result['status']=='understood'
    assert len(result['capabilities'])==1
    assert result['interpretation_trace']['stages'][0]['duplicates_removed']==1
    assert len(model.calls)==2

def test_constraint_schema_no_empty_only(registry):
    model=Model({'names':['new_tool']},extract(constraints=['Read abc']))
    result=StagedTaskInterpreter(registry,model).understand('Read abc')
    assert result['constraints']==[]
    assert model.calls[1]['properties']['constraints']['items']['enum'] != ['']

def test_real_restriction(registry):
    model=Model({'names':['new_tool']},extract(constraints=['without writing']))
    result=StagedTaskInterpreter(registry,model).understand('Read abc without writing')
    assert result['constraints']==['without writing']

def test_labeled_repair_generic():
    r=CapabilityRegistry()
    r.register(Capability('probe','future_domain','Read a thing',{'field':Argument('string',True,explicit_label=True)}),lambda a:pytest.fail('Executed'))
    result=StagedTaskInterpreter(r,Model({'names':['probe']},{'arguments':{},'questions':[],'constraints':[]})).understand('Read thing with field converted.')
    assert result['capabilities'][0]['entities']=={'field':'converted'}
    assert result['status']=='understood'

def test_selection_review(registry):
    r=registry
    r.register(Capability('extra','future_domain','Save a thing',{}),lambda a:pytest.fail('Executed'))
    result=StagedTaskInterpreter(r,Model({'names':['new_tool','extra']},{'names':['new_tool']},extract())).understand('Read abc')
    assert [c['name'] for c in result['capabilities']]==['new_tool']

def test_false_negative_review():
    r=CapabilityRegistry()
    r.register(Capability('list_items','future_domain','List available items',{}),lambda a:pytest.fail('Executed'))
    result=StagedTaskInterpreter(r,Model({'names':[]},{'names':['list_items']},{'arguments':{},'questions':[],'constraints':[]})).understand('List available items.')
    assert result['status']=='understood'

def test_constraint_boundary(registry):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']},extract(constraints=['do not execute']))).understand('Read abc and do not execute it.')
    assert result['constraints']==['do not execute it']


def test_unrelated_single_selection(registry):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']})).understand('Reserve accommodation')
    assert result['status']=='unsupported'

@pytest.mark.parametrize('review',[{'names':['invented']}, LLMError('timeout'), {'wrong':[]}])
def test_review_fallback(registry,review):
    registry.register(Capability('extra','other','Save a thing',{}),lambda a:pytest.fail('Executed'))
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool','extra']},review,extract())).understand('Read abc')
    assert result['status']=='understood'
    assert [c['name'] for c in result['capabilities']]==['new_tool']
    assert result['interpretation_trace']['stages'][1]['status']=='fallback'

def test_optional_algorithm_question():
    r=CapabilityRegistry()
    r.register(Capability('transform','other','Transform input',{'source':Argument('string',True),'model':Argument('string',description='Algorithm name')}),lambda a:pytest.fail('Executed'))
    result=StagedTaskInterpreter(r,Model({'names':['transform']},extract(questions=['Which algorithm would you prefer?']))).understand('Transform abc')
    assert result['status']=='understood' and not result['questions']

def test_gate_rejects_redundant_questions():
    from phoenix.understanding_gate import assess
    case=('Read','clarification_required',{'probe':{}},[],{'probe':['source']})
    result={'status':'clarification_required','objective':'Read','domains':['other'],'constraints':[],
            'capabilities':[{'name':'probe','entities':{},'missing_arguments':['source'],'permission':'read'}],
            'questions':['Provide source for probe.','Which algorithm?']}
    assert 'questions' in assess(result,case,{'probe':{'domain':'other','permission':'read'}},0)


def test_checksum_does_not_list():
    r=CapabilityRegistry()
    r.register(Capability('checksum_probe','research','Calculate checksum of a document file',{'document':Argument('string',True)}),lambda a:pytest.fail('Executed'))
    r.register(Capability('list_datasets','data','List available dataset files',{}),lambda a:pytest.fail('Executed'))
    model=Model({'names':['checksum_probe','list_datasets']},{'names':['checksum_probe','list_datasets']},{'arguments':{'document':'invoice.txt'},'questions':[],'constraints':[]})
    result=StagedTaskInterpreter(r,model).understand('Calculate the checksum of document invoice.txt.')
    assert result['status']=='understood'
    assert [c['name'] for c in result['capabilities']]==['checksum_probe']


def test_missing_argument_canonical_question(registry):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']},extract('',questions=['Could you share the thing to read?']))).understand('Read a thing')
    assert result['questions']==['Provide source for new_tool.']

@pytest.mark.parametrize('initial,review',[
    (['check_item'], {'names':['check_item']}),
    (['read_item','check_item'], {'names':['check_item']}),
    (['check_item'], LLMError('timeout')),
])
def test_explicit_cross_domain_coverage(initial,review):
    r=CapabilityRegistry()
    r.register(Capability('read_item','first','Read an item',{'source':Argument('string',True)}),lambda a:pytest.fail('Executed'))
    r.register(Capability('check_item','second','Check an item',{'source':Argument('string',True)}),lambda a:pytest.fail('Executed'))
    # Review retains check first; extraction order follows reconciled selection.
    model=Model({'names':initial},review,extract('beta'),extract('alpha'))
    result=StagedTaskInterpreter(r,model).understand('Read item alpha and check item beta.')
    assert result['status']=='understood'
    assert result['domains']==['first','second']
    assert {c['name']:c['entities'] for c in result['capabilities']}=={'check_item':{'source':'beta'},'read_item':{'source':'alpha'}}
    assert result['questions']==[]


@pytest.mark.parametrize("question,expected", [
    ("Which model and what does target mean?", "understood"),
    ("Which model?", "understood"),
    ("Which version?", "clarification_required"),
])
def test_cross_contract_question_reconciliation(question, expected):
    r = CapabilityRegistry()
    r.register(Capability('read_item','first','Read an item',
        {'target':Argument('string',True),'model':Argument('string')}),lambda a:pytest.fail('Executed'))
    r.register(Capability('check_item','second','Check an item',
        {'source':Argument('string',True)}),lambda a:pytest.fail('Executed'))
    model = Model({'names':['check_item','read_item']},
        {'names':['check_item','read_item']},extract('beta',questions=[question]),
        {'arguments':{'target':'alpha'},'questions':[],'constraints':[]})
    result = StagedTaskInterpreter(r,model).understand('Read item alpha and check item beta.')
    assert result['status']==expected
    assert result['questions']==([question] if expected=='clarification_required' else [])


@pytest.mark.parametrize("question", [
    "Is there any specific classifier type or additional preprocessing required for the leads.csv data?",
    "Which classifier type?",
    "Is additional preprocessing required?",
])
def test_live_cross_domain_optional_choice(question):
    from phoenix.config import Config
    from phoenix.domain_adapters import build_registry, register_software_probe
    r = build_registry(Config.from_env())
    register_software_probe(r)
    names = ['check_python_syntax', 'train_classifier']
    model = Model({'names':names}, {'names':names},
        extract('y = 2', questions=[question]),
        {'arguments':{'file_name':'leads.csv','target':'converted'},'questions':[],'constraints':[]})
    result = StagedTaskInterpreter(r,model).understand(
        'Train a classifier on leads.csv with target converted and check Python syntax of y = 2.')
    assert result['status'] == 'understood'
    assert result['questions'] == []
    assert len(result['capabilities']) == 2

def test_adapter_alias_generic():
    r = CapabilityRegistry()
    r.register(Capability('probe','future_domain','Read a thing',
        {'source':Argument('string',True), 'mode':Argument('string',
         description='Optional mode [clarification aliases: reading style]')}),
        lambda a:pytest.fail('Executed'))
    result = StagedTaskInterpreter(r,Model({'names':['probe']},
        extract(questions=['Which reading style?']))).understand('Read abc')
    assert result['status']=='understood'


@pytest.mark.parametrize("field,value", [("target","converted"),("target","churn"),("region","west"),("field_name","alpha")])
def test_explicit_label_echo_repair(field,value):
    r=CapabilityRegistry()
    r.register(Capability('probe','future_domain','Read a thing',
        {field:Argument('string',True,explicit_label=True)}),lambda a:pytest.fail('Executed'))
    label=field.replace('_',' ')
    result=StagedTaskInterpreter(r,Model({'names':['probe']},
        {'arguments':{field:label},'questions':[],'constraints':[]})).understand(
        f'Read thing with {label} {value}.')
    assert result['status']=='understood'
    assert result['capabilities'][0]['entities']=={field:value}

def test_classifier_target_echo_with_seed():
    from phoenix.config import Config
    from phoenix.domain_adapters import build_registry
    r=build_registry(Config.from_env())
    result=StagedTaskInterpreter(r,Model({'names':['train_classifier']},
        {'arguments':{'file_name':'leads.csv','target':'target','seed':'17'},
         'questions':[],'constraints':[]})).understand(
        'Train a classifier on leads.csv with target converted and seed 17.')
    assert result['status']=='understood'
    assert result['capabilities'][0]['entities']=={'file_name':'leads.csv','target':'converted','seed':'17'}

def test_explicit_label_literal_value_preserved():
    r=CapabilityRegistry()
    r.register(Capability('probe','future_domain','Read a thing',
        {'field':Argument('string',True,explicit_label=True)}),lambda a:pytest.fail('Executed'))
    result=StagedTaskInterpreter(r,Model({'names':['probe']},
        {'arguments':{'field':'field'},'questions':[],'constraints':[]})).understand('Read thing with field field.')
    assert result['capabilities'][0]['entities']=={'field':'field'}


@pytest.mark.parametrize("value,expected",[("abc","understood"),("invented","invalid_llm_response")])
def test_opt_in_recovery_keeps_grounding(registry,value,expected):
    model=Model({'names':['new_tool']},extract(value))
    result=StagedTaskInterpreter(registry,model).recover('Read abc')
    assert result['status']==expected
    assert model.calls[1]['properties']['arguments']['properties']['source']['enum'] == ['', 'abc', 'Read', 'Read abc']


def test_recovery_reextracts_ungrounded_optional():
    r=CapabilityRegistry()
    r.register(Capability('probe','future_domain','Read a thing',
        {'source':Argument('string',True),'limit':Argument('integer')}),lambda a:pytest.fail('Executed'))
    bad={'arguments':{'source':'abc','limit':'999'},'questions':[],'constraints':[]}
    model=Model({'names':['probe']},bad,extract())
    result=StagedTaskInterpreter(r,model).recover('Read abc')
    assert result['status']=='understood'
    assert result['capabilities'][0]['entities']=={'source':'abc'}
    assert len(model.calls)==3
    model=Model({'names':['probe']},bad,bad)
    assert StagedTaskInterpreter(r,model).recover('Read abc')['status']=='invalid_llm_response'

@pytest.mark.parametrize('question,status',[
    ('Are there enums defined for this capability?','understood'),
    ('Which version should I read?','clarification_required'),
])
def test_recovery_schema_question(registry,question,status):
    result=StagedTaskInterpreter(registry,Model({'names':['new_tool']},extract(questions=[question]))).recover('Read abc')
    assert result['status']==status


def test_wide_recovery_keeps_all_fields_constrained():
    r=CapabilityRegistry()
    props={'source':Argument('string',True), **{f'option_{i}':Argument('string') for i in range(30)}}
    r.register(Capability('probe','future_domain','Read a thing',props),lambda a:pytest.fail('Executed'))
    request='Read abc with several words describing the requested operation and additional context for a longer task.'
    class WideModel:
        def __init__(self): self.groups=[]
        def generate(self,prompt,schema):
            if 'names' in schema['properties']: return json.dumps({'names':['probe']})
            fields=schema['properties']['arguments']['properties']
            assert all('enum' in spec for spec in fields.values())
            self.groups.append(set(fields))
            return json.dumps({'arguments':{'source':'abc'} if 'source' in fields else {},
                               'constraints':[],'questions':[]})
    model=WideModel()
    result=StagedTaskInterpreter(r,model).recover(request)
    assert result['status']=='understood', result
    assert len(model.groups)>1
    assert set.union(*model.groups)==set(props)
    assert sum(map(len,model.groups))==len(props)
    assert result['capabilities'][0]['entities']=={'source':'abc'}

def test_recovery_over_budget_fails_closed(registry):
    model=Model({'names':['new_tool']})
    result=StagedTaskInterpreter(registry,model).recover('Read '+ 'abc '*25)
    assert result['status']=='invalid_llm_response'
    assert 'budget' in result['validation_reason']
