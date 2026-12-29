"""Public entry points, compatibility, neural validation gates and safe abstention."""
import codecs
from copy import deepcopy
from unittest.mock import patch

import pytest

from checks.verify_studio131 import Case, upload, standalone, proposal, generator, paired, controls
from phoenix import local_ranker, discovery, skills13, repair_ext
from phoenix.agent_review import history
from phoenix.studio import Studio, RequestError
from test_studio4 import app
from test_studio7 import run


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv('AUTOCURIX_NEURAL',raising=False)
    with patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError('Unexpected model')), \
         patch('phoenix.discovery.fetch',side_effect=AssertionError('Unexpected network')):
        yield


def prime():
    return Case('prime13.csv','Analyze prime13.csv',
                '~~~\nitem,units\nPencil,6\nBook,4\n~~~'.encode('utf-32'),None)


def discover(app,c):
    return app.api('discover',dict(goal=c.goal,examples=c.examples))['options'][0]


def test_reported_prime_failure(app):
    c=prime()
    upload(app,c)
    o=discover(app,c)
    assert o['review13'] and o['recovery12']['path']==[skills13.FORMAT,skills13.UNWRAP]
    assert not app.store.jobs()
    with pytest.raises(RequestError,match='confirm'):
        app.api('execute',dict(token=o['token'],confirm_recovery=1))
    assert not app.store.jobs()
    o['path13'].clear()
    r=app.api('execute',dict(token=o['token'],confirm_recovery=True))
    assert r['status']=='checked' and r['audit13']['output']==dict(rows=2,features=2,missing=0)
    assert r['verified_by']==r['audit13']['verified_by']=='DataAgent'
    assert (app.cfg.workspace/'datasets'/c.name).read_bytes()==c.raw
    with pytest.raises(RequestError):
        app.api('execute',dict(token=o['token'],confirm_recovery=True))


def test_changed_input_never_learned(app):
    c=prime()
    upload(app,c)
    item=discover(app,c)
    (app.cfg.workspace/'datasets'/c.name).write_bytes(b'a,b\n1,2')
    r=app.api('execute',dict(token=item['token'],confirm_recovery=True))
    assert r['status']=='failed' and 'Input changed' in r['error']
    assert not history(app.store)


def test_expired_review(app):
    c=prime()
    upload(app,c)
    item=discover(app,c)
    with patch('phoenix.discovery.time.monotonic',return_value=1e20):
        with pytest.raises(RequestError,match='expired'):
            app.api('execute',dict(token=item['token'],confirm_recovery=True))
    assert not app.store.jobs()


def test_audit_failure_cannot_teach(app):
    c=prime()
    upload(app,c)
    with patch('phoenix.agent_review.verify_output',side_effect=ValueError('audit rejected')):
        r=standalone(app,c)
    assert r['status']=='failed' and 'output' not in r
    assert not history(app.store)


def test_accurate_error_labels():
    import json
    assert 'encoding' in discovery.source_error(UnicodeError('bad'))
    assert 'JSON' not in discovery.source_error(UnicodeError('bad'))
    assert 'JSON' in discovery.source_error(json.JSONDecodeError('bad','?',0))


def test_cross_route_and_no_duplicate_metrics(app):
    c=prime()
    upload(app,c)
    assert standalone(app,c)['status']=='checked'
    target=Case('terms14.md','Research refunds in terms14.md',
                '~~~\nReimbursement in 37 days.\n~~~'.encode('utf-32'),None)
    upload(app,target)
    p=proposal(app,target)
    assert p['stages'][0]['recovery12']['transfer']==['Data science']
    assert run(app,p)['status']=='checked'
    assert len(history(app.store))==2
    stats=app.api('learning11',{})
    assert stats['workflows']==1 and sum(m['verified'] for m in stats['skills13'])==5
    assert discover(app,c)['recovery12']['transfer']==['Research']


@pytest.mark.parametrize('c',list(generator(5263,3)))
def test_both_entry_points(c):
    paired(c)


def test_negative_controls():
    assert controls()==8


def test_uncertain_second_order_solution():
    from phoenix.adapters13 import Review
    # Both sum and difference fit zero second arguments.
    cases=[[x,0,x*3] for x in (1,2,3,4)]
    with pytest.raises(Review,match='Multiple'):
        repair_ext.pair_patch('def f(a,b): return (a*b)+3',cases)


def test_no_two_edit_search_on_repeated_example():
    assert repair_ext.pair_patch('def f(x,y): return (x-y)+3',[[1,1,6]]*8) is None


@pytest.mark.parametrize('text',['a||b;c\n1||2;3','a||b\n1||||3','a||b\n1||2||3'])
def test_malformed_delimiter(text):
    with pytest.raises(ValueError):
        repair_ext.parse_multi(text)


def test_new_quoted_separator():
    out=repair_ext.parse_multi('a||b\r\n"x||y"||"hello ""friend"""')
    assert skills13.old.table(out.decode(),',')[1]==['x||y','hello "friend"']


def test_two_independent_approvals(app):
    c=prime()
    upload(app,c)
    o=discover(app,c)
    p=proposal(app,c)
    assert run(app,p)['status']=='checked'
    r=app.api('execute',dict(token=o['token'],confirm_recovery=True))
    assert r['status']=='checked'
    assert app.api('learning11',{})['neural13']['encoding']['unique']==1


def test_budget_and_nested_documents(app):
    import json
    raw='a,b\n3,4'
    for _ in range(3):
        raw=json.dumps(dict(text=raw))
    c=Case('nested.csv','Analyze nested.csv',raw.encode(),None)
    upload(app,c)
    assert discover(app,c).get('blocked13')


def test_invoice_conflict_on_standalone(app):
    c=Case('first.txt','Check invoice first.txt',b'Invoice: D14\nSubtotal: 12\nTax: 1\nTotal: 13',None)
    upload(app,c)
    assert standalone(app,c)['status']=='checked'
    other=Case('other.txt','Check invoice other.txt',b'Invoice No = D14\nSubtotal = 12,00\nTax = 2,00\nTotal = 14,00',None)
    upload(app,other)
    assert 'different amounts' in discover(app,other)['blocked13']
    assert standalone(app,other)['status']=='failed'


def test_marker_features_never_store_body_text():
    secret='confidentialphrase'
    family,v=local_ranker.features(secret.encode('utf-16'),local_ranker.DECODERS)
    assert family=='encoding' and len(v)==12 and all(0<=x<=1 for x in v)


def teach(app,kind):
    for i in range(8):
        raw=f'a,b\n{i},1'
        if kind=='encoding':
            raw=raw.encode('utf-16' if i<5 else 'utf-32')
        else:
            raw=raw.replace(',',';' if i<5 else '|').encode()
        c=Case(f'in{i}.csv',f'Analyze in{i}.csv',raw,None)
        upload(app,c)
        assert standalone(app,c)['status']=='checked'


@pytest.mark.parametrize('kind',['encoding','separator'])
def test_model_learning_and_restart(app,kind,monkeypatch):
    assert app.api('learning11',{})['neural13'][kind]['status']=='collecting'
    teach(app,kind)
    model=app.api('learning11',{})['neural13'][kind]
    assert model['unique']==8 and model['trained']==6 and model['validation']==2
    assert model['status']=='active' and model['correct']>model['baseline']
    raw='z,p\n40,50'.encode('utf-32') if kind=='encoding' else b'z|p\n40|50'
    target=Case('target.csv','Analyze target.csv',raw,None)
    upload(app,target)
    local_ranker.fit.cache_clear()
    other=Studio(app.cfg)
    try:
        trial=discover(other,target)['recovery12']
        first=trial['trace'][0]
        assert first['neural']['method']==first['method'] and first['state']=='candidate'
        assert first['neural']['previous_first']!=first['method']
        monkeypatch.setenv('AUTOCURIX_NEURAL','0')
        baseline=discover(other,target)['recovery12']
        assert 'neural' not in baseline['trace'][0]
        assert baseline['digest']==trial['digest']
        assert other.api('learning11',{})['neural13'][kind]['status']=='disabled'
    finally:
        other.close()


def test_noisy_data_withholds_model():
    a,b,_=local_ranker.DECODERS
    rows=tuple((str(i),(0.,)*12,a if i<3 else b) for i in range(6))
    info,model=local_ranker.fit(rows)
    assert info['status']=='withheld' and model is None


def test_dropout_never_grants_execution(app):
    c=prime()
    upload(app,c)
    with patch('phoenix.local_ranker.fit',side_effect=RuntimeError('unavailable')):
        o=discover(app,c)
        assert o['review13'] and 'neural' not in o['recovery12']['trace'][0]


def test_wrong_recommendation_still_validated(app):
    c=prime()
    upload(app,c)
    with patch.object(local_ranker.Ranker,'recommend',return_value=dict(method=skills13.old.ENCODING)):
        result=standalone(app,c)
    trace=result['recovery12']['trace']
    assert trace[0]['state']=='not applicable'
    assert result['status']=='checked' and result['output']['rows']==2


def test_rejected_and_reused_records_not_training_examples(app):
    c=prime()
    upload(app,c)
    run(app,proposal(app,c))
    row=history(app.store)[0]
    assert len(local_ranker.samples([row,row])['encoding'])==1
    for key,value in [('status','failed'),('reused_from','previous')]:
        copy=deepcopy(row)
        copy['stages'][0][key]=value
        assert local_ranker.samples([copy])=={}
    row['stages'][1]['status']='blocked'
    assert local_ranker.samples([row])=={}


def test_big_endian_and_no_spurious_json_error(app):
    c=Case('east.csv','Analyze east.csv',codecs.BOM_UTF32_BE+'a,b\n10,12'.encode('utf-32-be'),None)
    upload(app,c)
    assert standalone(app,c)['status']=='checked'
    (app.cfg.workspace/'datasets'/'bad.csv').write_bytes(b'\x81\x8f')
    item=app.api('discover',dict(goal='Analyze bad.csv'))['options'][0]
    assert 'encoding' in item['blocked13'].lower() and 'JSON' not in item['blocked13']
