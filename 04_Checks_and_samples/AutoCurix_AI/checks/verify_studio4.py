"""Studio 4 checks in temporary storage. No outgoing mail."""
import argparse
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory
from dataclasses import replace

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from phoenix.studio import Studio,Config


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--browser',action='store_true')
    p.add_argument('--live',action='store_true',help='Also check local Ollama planning')
    p.add_argument('--online',action='store_true',help='GET public Wikipedia, Crossref fallback and Iris CSV')
    args=p.parse_args()
    cmd=[sys.executable,'checks/verify_phase11.py']
    if args.browser:
        cmd.append('--browser')
    if args.live:
        cmd.append('--live')
    subprocess.run(cmd,check=True,cwd=root)
    with TemporaryDirectory() as d:
        app=Studio(replace(Config.from_env(),workspace=Path(d)))
        try:
            if args.live:
                (Path(d)/'datasets/demo.csv').write_text('x,y\n1,2\n3,4')
                plan=app.api('planFlow',dict(goal='Analyze demo.csv',model=True))
                if plan['stages'][0]['tool']!='analysis':
                    raise RuntimeError('Wrong tool')
                print('PASS | Local model produced a validated analysis plan')
            if args.online:
                for goal in ('Research artificial intelligence in education','Analyze the iris dataset'):
                    proposal=app.api('planFlow',dict(goal=goal))
                    sources=proposal['stages'][0]['options']
                    for source in sources:
                        print(source['url'])
                    app.api('runFlow',dict(token=proposal['token'],approve=True,
                                          choices={'1':list(range(min(len(sources),2)))}))
                    app.flow.worker.join()
                    result=app.flow.recent()[0]
                    if result['status']!='checked':
                        raise RuntimeError(result['stages'][0].get('error','Check failed'))
                    print('PASS |',goal,result['stages'][0]['name'])
        finally:
            app.close()


if __name__=='__main__':
    main()
