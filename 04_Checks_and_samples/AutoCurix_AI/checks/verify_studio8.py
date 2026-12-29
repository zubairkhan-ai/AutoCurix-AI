"""Isolated four-domain acceptance check. No mail. Public HTTP only with --online."""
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


def check(root,vectors=False,live=False,online=False):
    app=Studio(Config(root))
    try:
        (root/'datasets/team.csv').write_text('feature,Label\n'+''.join(
            f'{i},{int(i>29)}\n' for i in range(60)))
        (root/'sources/total.py').write_text('def total(x,y): return x+y')
        (root/'documents/refunds.md').write_text('Refunds are reviewed within five days.')
        (root/'documents/invoice.txt').write_text('Invoice: V701\nSubtotal: 50\nTax: 3\nTotal: 53')
        thread=""
        def build(phrase):
            goal=('Analyze team.csv then train a classifier with target label\n'
                  'Debug total.py\nResearch '+phrase+' in refunds.md\nCheck invoice invoice.txt\n'
                  'Draft a summary email')
            return app.api('assist',dict(thread=thread,text=goal,examples='[[1,2,3],[2,3,5]]',
                                            vectors=vectors))['plan']
        p=build('refunds')
        assert p['stages'][2]['change']['after']=='Label' and p['needs_review']
        first=run(app,p)
        assert first['status']=='checked' and first['stages'][-1]['output']['sent'] is False
        assert len(set(first['stages'][-1]['handoff']))==4
        print('PASS | preflight target correction and four-domain handoff')
        thread=first['conversation']
        assert len(first['stages'])==10
        for step in first['stages']:
            print('PASS |',step['label'])
        app.close()
        app=Studio(Config(root))
        assert app.api('chats',dict(thread=thread))['messages'][0]['workflow']==first['id']
        assert app.api('assist',dict(thread=thread,text='Show results'))['route']=='recap'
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
        revision=app.api('assist',dict(text='Retry',thread=thread,retry=interrupted['id']))['plan']
        final=run(app,revision)
        assert final['status']=='checked' and 'six days' in final['stages'][-1]['output']['body']
        messages=app.api('chats',dict(thread=thread))['messages']
        assert messages[-2]['retry'] and messages[-1]['state']=='checked'
        assert 'six days' in messages[-1]['reply']
        assert not final['stages'][-1]['output']['sent']
        assert app.api('evaluation7',{})['Research']['recovered']==1
        print('PASS | approved recovery used updated evidence and recorded its outcome')
        if live:
            (root/'sources/add.py').write_text('def add(x,y): return x-y')
            fix=app.api('assist',dict(text='Debug add.py to add two numbers',repair_once=True,
                                      examples='[[2,3,5],[4,6,10],[-3,2,-1]]'))
            result=run(app,fix['plan'])
            assert result['status']=='checked',result['stages'][0].get('error')
            assert result['stages'][1]['output']['examples_passed']==3
            print('PASS | Local Ollama repaired the incorrect arithmetic function')
            c=app.api('assist',dict(text='What is a histogram?'))
            app.worker.join(120)
            assert app.snapshot()['status']=='answered' and app.snapshot()['reply'].strip()
            print('PASS | Local chat response saved')
        if online:
            p=app.api('assist',dict(text='Research artificial intelligence in education'))['plan']
            sources=p['stages'][0]['options']
            ids=[i for i,item in enumerate(sources) if item['name'] in ('Wikipedia search','Crossref')]
            assert ids, 'Public sources missing'
            for i in ids[:2]:
                print('GET',sources[i]['url'])
            app.api('runFlow',dict(token=p['token'],choices={'1':ids[:2]},approve=True,confirm_risk=True))
            app.flow.worker.join(120)
            item=app.flow.recent()[0]
            assert item['status']=='checked' and item['stages'][1]['output']['report'],item['stages'][0].get('error')
            print('PASS | Online referenced extracts from',item['stages'][0]['name'])
    finally:
        app.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vectors',action='store_true',help='Require local Ollama nomic-embed-text')
    parser.add_argument('--live',action='store_true',help='Require local Ollama chat and source repair')
    parser.add_argument('--online',action='store_true',help='Send a fixed public education query to Wikipedia with Crossref fallback')
    args=parser.parse_args()
    with TemporaryDirectory() as root:
        check(Path(root),args.vectors,args.live,args.online)
