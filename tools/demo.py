"""Offline Studio 15 walkthrough. Run from the repository root with Python 3.12."""
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp
from unittest.mock import patch
import argparse
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'AutoCurix_AI'
sys.path.insert(0, str(APP))
from checks.demo_studio131 import TRAIN, TARGET, Case, upload, standalone
from checks.verify_studio14 import lesson
from checks.verify_studio8 import run
from phoenix.studio import Studio, Config
from phoenix.local_ranker import fit

FAMILIES = ('separator', 'python', 'research', 'invoice')
GOAL = """Analyze sales.csv
Debug cost.py
Research reimbursement in returns.md
Verify invoice bill.txt
Then prepare a summary email from all checked results"""
TESTS = '[[2,3,5],[8,2,10],[-1,7,6],[5,0,5]]'


def seed(app):
    for family in FAMILIES:
        for i in [*range(21, 29), 91]:
            case = lesson(family, i, i >= 26)
            upload(app, case)
            result = standalone(app, case)
            assert result['status'] == result['audit13']['status'] == 'checked', case.name
        print('PASS |', family, '| 9 audited examples')
    for case in [*TRAIN, TARGET]:
        raw = (ROOT/'verification/studio131/Learn'/case.name).read_bytes()
        assert raw == case.raw, case.name
        upload(app, case)
        result = standalone(app, case)
        assert result['status'] == result['audit13']['status'] == 'checked', case.name
    recovery = result['recovery12']
    decision = recovery['trace'][0]['neural']
    assert 'Data science' in recovery['shared']['Decode marked UTF-32']
    assert decision['previous_first'] == 'Decode marked UTF-16'
    assert decision['method'] == recovery['method'] == 'Decode marked UTF-32'
    assert result['output']['references'] == [dict(reference=TARGET.name, location='line 1',
                                                   quote='Policy details are in the handbook.')]
    print('PASS | encoding | eight CSVs and one research file | UTF-16 -> UTF-32')
    # A specific query permits an omission check even if the broad query was withheld.
    focused = Case(TARGET.name, 'Research handbook in rank131.md', TARGET.raw, None)
    pair = standalone(app, focused)['recovery12']['intervention15']
    assert pair['control'] == 'same view'
    assert any(t['omitted'] == 'Decode marked UTF-32' and t['required_here'] for t in pair['trials'])
    print('PASS | handbook query | UTF-32 required on the selected path')


def verify_reopen(app):
    models = app.api('learning11', {})['neural13']
    for family in (*FAMILIES, 'encoding'):
        state = models[family]
        assert state['status'] == 'active' and state['unique'] == 9, state
        assert state['trained'] == 7 and state['correct'] == state['validation'] == 2, state
        assert state['baseline'] == 1, state
    print('PASS | five active families after reopen | 9 distinct inputs each')


def workflow(app):
    for name in ['sales.csv', 'cost.py', 'returns.md', 'bill.txt']:
        upload(app, Case(name, '', (ROOT/'examples/01_Recovery'/name).read_bytes(), None))
    plan = app.api('planFlow', dict(goal=GOAL, examples=TESTS, query='', enhanced=True,
                                  skills13=True, intelligence='concepts', repair_once=False, model=False))
    assert len(plan['stages']) == 9
    result = run(app, plan)
    stages = result['stages']
    assert len(stages) == 9 and all(s['status'] == 'checked' for s in stages)
    out = [s['output'] for s in stages]
    assert any(o.get('rows') == 4 and any(c['column'] == 'qty' and c['missing'] == 1
               and c['numeric_mean'] == 20 for c in o['columns']) for o in out)
    assert any(o.get('examples_passed') == 4 and o['executed'] is False for o in out)
    assert any(o.get('references') == [dict(reference='returns.md', location='line 2',
                quote='Refund requests must arrive within 14 days.')] for o in out)
    assert any(o.get('fields', {}).get('total') == '1575.00' and o['sent'] is False for o in out)
    assert out[-1]['draft'] and out[-1]['sent'] is False
    print('PASS | four-domain workflow | 9/9 checked | unsent summary')


def main():
    if not __debug__:
        raise SystemExit('Run without -O so all assertions are enabled.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show', action='store_true', help='Keep the new workspace and open Studio')
    args = parser.parse_args()
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        folder = Path(mkdtemp(prefix='AutoCurix_Demo_', dir=Path.home())) if args.show else Path(tmp)
        with patch.dict(os.environ, AUTOCURIX_NEURAL='1', PHOENIX_WORKSPACE=str(folder)), \
             patch('phoenix.discovery.fetch', side_effect=AssertionError('Unexpected web request')), \
             patch('phoenix.discovery.OllamaClient.generate', side_effect=AssertionError('Unexpected model call')):
            app = Studio(Config(folder))
            try:
                seed(app)
            finally:
                app.close()
            fit.cache_clear()
            app = Studio(Config(folder))
            try:
                verify_reopen(app)
                workflow(app)
            finally:
                app.close()
        if args.show:
            print('Demo workspace retained at', folder, flush=True)
            try:
                return subprocess.call([sys.executable, '-m', 'autocurix'], cwd=APP,
                      env=dict(os.environ, PHOENIX_WORKSPACE=str(folder), AUTOCURIX_NEURAL='1'))
            except KeyboardInterrupt:
                return 0


if __name__ == '__main__':
    raise SystemExit(main())
