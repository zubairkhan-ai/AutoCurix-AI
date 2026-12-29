"""Isolated four-domain acceptance check. No mail or public HTTP."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phoenix.studio import Config, Studio


def run(app,p):
    choices={str(s['id']):[0] for s in p['stages'] if s.get('options')}
    app.api('runFlow',dict(token=p['token'],choices=choices,approve=True,confirm_risk=True))
    app.flow.worker.join(90)
    assert not app.flow.worker.is_alive(), 'Workflow timeout'
    return app.flow.recent()[0]


def check(root,vectors):
    app=Studio(Config(root))
    try:
        (root/'datasets/team.csv').write_text('feature,Label\n'+''.join(
            f'{i},{int(i>29)}\n' for i in range(60)))
        (root/'sources/total.py').write_text('def total(x,y): return x+y')
        (root/'documents/refunds.md').write_text('Refunds are reviewed within five days.')
        (root/'documents/invoice.txt').write_text('Invoice: V701\nSubtotal: 50\nTax: 3\nTotal: 53')
        def build(phrase):
            goal=('Analyze team.csv then train a classifier with target label\n'
                  'Debug total.py\nResearch '+phrase+' in refunds.md\nCheck invoice invoice.txt\n'
                  'Draft a summary email')
            return app.api('planFlow',dict(goal=goal,examples='[[1,2,3],[2,3,5]]',
                                            intelligence='vectors' if vectors else 'concepts'))
        p=build('refunds')
        assert p['stages'][2]['change']['after']=='Label' and p['needs_review']
        first=run(app,p)
        assert first['status']=='checked' and first['stages'][-1]['output']['sent'] is False
        assert len(set(first['stages'][-1]['handoff']))==4
        print('PASS | preflight target correction and four-domain handoff')
        app.close()
        app=Studio(Config(root))
        next_plan=build('refunds reviewed')
        advice=[s['advice'] for s in next_plan['stages'] if s.get('advice')]
        assert len(advice)==4 and all(a['matches'] for a in advice)
        if vectors:
            assert all('nomic-embed-text' in a['method'] for a in advice),'Check local nomic-embed-text'
        print('PASS | SQLite recall after restart in four domains using',advice[0]['method'])
        (root/'documents/refunds.md').write_text('Refunds are reviewed within six days.')
        interrupted=run(app,next_plan)
        assert interrupted['status']=='partial' and interrupted.get('proposal')
        assert not app.flow.pending
        print('PASS | changed input detected, recovery proposed without execution')
        revision=app.api('retryFlow',dict(id=interrupted['id']))
        final=run(app,revision)
        assert final['status']=='checked' and 'six days' in final['stages'][-1]['output']['body']
        assert not final['stages'][-1]['output']['sent']
        assert app.api('evaluation7',{})['Research']['recovered']==1
        print('PASS | approved recovery used updated evidence and recorded its outcome')
    finally:
        app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vectors',action='store_true',help='Require local Ollama nomic-embed-text')
    with TemporaryDirectory() as root:
        check(Path(root),parser.parse_args().vectors)
