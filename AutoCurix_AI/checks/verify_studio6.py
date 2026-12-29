"""Compare a reviewed retry with a fresh corrected run using isolated local inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phoenix.studio import Studio, Config


def run(app, plan):
    choices={str(s['id']):[0] for s in plan['stages'] if 'options' in s}
    before=len(app.store.jobs())
    app.api('runFlow', dict(token=plan['token'],approve=True,choices=choices))
    app.flow.worker.join(90)
    if app.flow.worker.is_alive():
        raise RuntimeError('Workflow timed out')
    return app.flow.recent()[0], len(app.store.jobs())-before


def compare(root):
    app=Studio(Config(root))
    try:
        (root/'datasets/sample.csv').write_text('feature,Label\n'+''.join(
            f'{i},{int(i>29)}\n' for i in range(60)))
        (root/'sources/total.py').write_text('def total(a,b): return a+b')
        (root/'documents/guide.md').write_text('Refunds take five working days.')
        (root/'documents/invoice.txt').write_text('Invoice: Q07\nSubtotal: 80\nTax: 4\nTotal: 84')
        goal=('Analyze sample.csv then train a classifier with target label\n'
              'Debug total.py\nResearch refunds in guide.md\nCheck invoice invoice.txt\n'
              'Draft a summary email')
        def build(text):
            return app.api('planFlow',dict(goal=text,examples='[[2,3,5],[1,0,1]]'))
        first,n=run(app,build(goal))
        assert first['status']=='partial' and first['stages'][2]['status']=='failed'
        plan=app.api('retryFlow',dict(id=first['id']))
        assert plan['stages'][2]['change']['after']=='Label'
        retry,m=run(app,plan)
        fresh,k=run(app,build(goal.replace('target label','target Label')))
        assert retry['status']==fresh['status']=='checked'
        assert m<k and len(retry['stages'])==10
        for index in (1,2,4,6):
            assert retry['stages'][index]['output']==fresh['stages'][index]['output']
        assert retry['stages'][8]['output']['fields']==fresh['stages'][8]['output']['fields']
        assert all(r['stages'][-1]['output']['sent'] is False for r in (retry,fresh))
        print('PASS | four domains, approved target correction, matching checked outputs')
        print(f'Local agent jobs: initial partial {n}, retry {m}, corrected fresh run {k}')
        print('Counts exclude planner, training, verification and review. No speed or accuracy claim.')
    finally:
        app.close()


if __name__=='__main__':
    with TemporaryDirectory() as temp, patch('phoenix.discovery.fetch',side_effect=AssertionError), \
            patch('phoenix.discovery.OllamaClient.generate',side_effect=AssertionError):
        compare(Path(temp))
