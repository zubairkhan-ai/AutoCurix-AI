"""Run through both planning and downstream verification. No live LLM required."""
import codecs
from unittest.mock import patch

import pytest

from checks.verify_studio12 import CASES
from checks.verify_studio13 import (Challenge, NEGATIVE, benchmark, generate,
                                    new_separators, oracle, plan, wrap)
from phoenix import adapters13 as a, skills13 as s
from phoenix.studio import RequestError
from test_studio4 import app
from test_studio7 import build, run


@pytest.fixture(autouse=True)
def offline():
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=ValueError('Offline')), \
         patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected network')):
        yield


def test_different_seed():
    results=benchmark(41883,2)
    for data in results.values():
        assert data['cold_checked']==data['warm_checked']==data['shared_evidence']==2
        assert data['warm_method_checks']<data['cold_method_checks']


def test_symbol_inference_and_transfer():
    assert new_separators(93472)==8


@pytest.mark.parametrize('case',list(generate(332,0)))
def test_review_and_input_changed(app,case):
    p=plan(app,case,0)
    meta=p['stages'][0]['recovery12']
    assert meta['version']==13 and 3<=len(meta['path'])<=5
    assert meta['preview'] and meta['probes']==len(meta['trace'])
    with pytest.raises(RequestError,match='Confirm'):
        run(app,p,False)
    assert not app.flow.recent()
    (app.cfg.workspace/case.folder/case.name).write_bytes(b'changed')
    result=run(app,p)
    assert result['status']=='failed' and 'Input changed' in result['stages'][0]['error']
    assert result['stages'][1]['status']=='blocked'
    assert app.api('learning11',{})['skills13']==[]
    with pytest.raises(RequestError):
        run(app,p)


@pytest.mark.parametrize('folder,name,goal,text,tests',NEGATIVE)
def test_refuse_unsafe_even_with_confirmation(app,folder,name,goal,text,tests):
    case=Challenge(folder,name,goal,text,None,tests)
    p=plan(app,case,0)
    assert p['stages'][0]['advice']['confidence']=='clarify'
    with pytest.raises(RequestError):
        run(app,p)
    assert not app.flow.recent()


@pytest.mark.parametrize('folder,name,goal,body,tests',CASES)
def test_previous_recoveries(app,folder,name,goal,body,tests):
    p=plan(app,Challenge(folder,name,goal,body,None,tests),3)
    assert p['needs_review']
    result=run(app,p)
    assert result['status']=='checked'
    assert (app.cfg.workspace/folder/name).read_bytes()==body.encode()


def test_compound_workflow(app):
    cases=list(generate(23,0))
    for c in cases:
        (app.cfg.workspace/c.folder/c.name).write_bytes(wrap(c.body,0))
    goal='\n'.join(c.goal for c in cases)+'\nDraft a summary email\nDraft a summary email'
    p=build(app,goal,enhanced=True,skills13=True,examples=cases[1].examples)
    result=run(app,p)
    assert result['status']=='checked' and len(result['stages'])==9
    draft=result['stages'][-1]
    assert draft['after']==[2,4,6,8] and draft['output']['sent'] is False
    assert result['report_text'].count('Reviewed recovery')==4
    assert result['report_text'].count('Candidate checks')==4
    for i,c in enumerate(cases):
        oracle(c,dict(stages=result['stages'][2*i:2*i+2]),0)
        assert (app.cfg.workspace/c.folder/c.name).read_bytes()==wrap(c.body,0)


def test_approval_is_server_side(app):
    case=next(generate(76,0))
    p=plan(app,case,0)
    p['stages'][0]['options'][0]['path13']=['OTHER']
    r=run(app,p)
    oracle(case,r,0)
    job=r['stages'][0]['sources'][0]
    raw=wrap(case.body,0)
    for changes in [dict(expected12='000'),dict(path13=['OTHER'],method12='OTHER'),
                    dict(path13=[s.FORMAT]*7)]:
        with pytest.raises(ValueError):
            s.replay(dict(job,**changes),raw)


def test_failed_audit_and_reuse_excluded(app):
    case=next(generate(786,0))
    record=run(app,plan(app,case,0))
    record['stages'][1]['status']='blocked'
    assert not s.experience([record])
    record['stages'][1]['status']='failed'
    assert not s.evidence(s.experience([record]),'Research',s.FORMAT)['transfer']
    assert all(row['failed']==1 and not row['verified'] for row in s.dashboard([record]))
    record['stages'][0]['reused_from']='prior'
    assert not s.dashboard([record])


def test_specialist_skills_not_shared(app):
    case=next(generate(19,0))
    r=run(app,plan(app,case,0))
    stats=s.experience([r])
    assert s.evidence(stats,'Research',s.FORMAT)['transfer']==['Data science']
    assert not s.evidence(stats,'Research',a.DECLARED)['wins']
    assert not any(k[1]==a.DECLARED for k in s.sequences([r],'Research'))
    # The receiving file lacks the markers. It must not inherit a decoder.
    p=build(app,'Research returns in policy.md',enhanced=True,skills13=True)
    assert 'recovery12' not in p['stages'][0]


def test_no_false_success_on_bad_postcondition(app):
    case=next(generate(18,0))
    p=plan(app,case,0)
    with patch('phoenix.discovery.Agent.process',return_value=dict(rows=111,columns=[])):
        result=run(app,p)
    assert result['status']=='failed' and 'CSV audit' in result['stages'][0]['error']


def test_chat_and_opt_out(app):
    case=next(generate(89,0))
    legacy=plan(app,case,0,False)
    assert 'skills13' not in legacy
    assert 'recovery12' not in legacy['stages'][0]
    chat=app.api('assist',dict(text=case.goal,enhanced=True,skills13=True))['plan']
    assert chat['skills13'] and run(app,chat)['status']=='checked'


def test_budget_and_history_cannot_bypass_ambiguity():
    raw='x,y\n1,2'.encode('utf-32')
    with pytest.raises(a.Review,match='budget'):
        s.solve(raw,{}, {}, 'Data science',a.Profile(),budget=1)
    stats={('Data science','Read semicolon CSV'):dict(verified=200,failed=0)}
    with pytest.raises(a.Review,match='Ambiguous'):
        s.solve(b'a;b|c\n1;2|3',{},stats,'Data science',a.Profile())
    with pytest.raises(a.Review,match='Repeated'):
        s.solve(raw,{}, {('Data science',s.FORMAT):dict(verified=0,failed=2)},'Data science',a.Profile())


@pytest.mark.parametrize('raw',[b'\x00\x01',b'\x80\x97',b'~~~\nx,y\n~~~\n~~~\n1,2\n~~~',codecs.BOM_UTF32_LE+b'a'])
def test_malformed_sources(app,raw):
    (app.cfg.workspace/'datasets/binary.csv').write_bytes(raw)
    p=build(app,'Analyze binary.csv',enhanced=True,skills13=True)
    with pytest.raises(RequestError):
        run(app,p)


def test_duplicate_marker_and_quoted_cells(app):
    raw=codecs.BOM_UTF8*2+b'sep=;\r\na;b\r\n"x;y";3\r\n'
    (app.cfg.workspace/'datasets/test.csv').write_bytes(raw)
    p=build(app,'Analyze test.csv',enhanced=True,skills13=True)
    assert p['stages'][0]['recovery12']['path']==[s.BOM,a.DECLARED]
    assert run(app,p)['stages'][1]['output']['features']==2


def test_concepts_cite_only_the_whole_match():
    raw=b'Staff only.\nPermission for personnel is required.\nPermission granted.'
    job=dict(name='rules.md',goal='Research employee approval in rules.md')
    assert a.semantic_refs(job,raw)==[dict(reference='rules.md',location='line 2',
                                            quote='Permission for personnel is required.')]
    assert not a.semantic_refs(dict(job,goal='Research employee salary in rules.md'),raw)


def test_adapter_extension_and_cycle_limit():
    class Extra(a.Adapter):
        def diagnose(self,raw,job):
            return ('Extra input',('Trim prefix',)) if raw.startswith(b'@') else ('',())
        def transform(self,method,raw,job):
            return raw[1:]
    assert s.solve(b'@item',{}, {},'Extra',Extra()).path==('Trim prefix',)
    with pytest.raises(a.Review):
        s.solve(b'@@item',{}, {},'Extra',Extra())


def test_previous_duplicate_rule_and_unmodified_sources(app):
    run(app,build(app,'Check invoice bill.txt'))
    case=Challenge('documents','other.txt','Check invoice other.txt',
                   'Invoice No = B01\nSub Total = 13\nTax = 6\nGrand Total = 19',None)
    with pytest.raises(RequestError,match='different amounts'):
        run(app,plan(app,case,0))


@pytest.mark.parametrize('case',list(generate(634,0)))
@pytest.mark.parametrize('index',[0,1])
def test_import_review_and_read(app,case,index):
    from base64 import b64encode
    raw=wrap(case.body,index)
    req=dict(name=case.name,content=b64encode(raw).decode())
    app.api('upload',req)
    assert case.body in app.api('read',dict(name=case.name))['text']
    with pytest.raises(RequestError):
        app.api('upload',req)
    p=build(app,case.goal,examples=case.examples,enhanced=True,skills13=True)
    oracle(case,run(app,p),index)
    assert (app.cfg.workspace/case.folder/case.name).read_bytes()==raw


@pytest.mark.parametrize('name,raw',[('invalid.md',b'\xff\xfe\x00'),
 ('invalid.txt','a\x00b'.encode('utf-32')),('routing.json','{}'.encode('utf-16')),
 ('invalid.html','markup'.encode('utf-16')),('excess.csv',('z'*260000).encode('utf-16'))])
def test_refuse_malformed_import(app,name,raw):
    from base64 import b64encode
    with pytest.raises(RequestError):
        app.api('upload',dict(name=name,content=b64encode(raw).decode()))
    assert not list(app.cfg.workspace.rglob(name))
