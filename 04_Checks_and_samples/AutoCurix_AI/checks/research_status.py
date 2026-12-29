"""Read the most recent research outcome without network access or database writes."""
import json
import sqlite3
from pathlib import Path
import sys
from contextlib import closing

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from phoenix.config import Config


def main():
    db=Config.from_env().workspace.resolve()/'memory'/'studio.sqlite3'
    if not db.is_file():
        print('No Studio database found. Open Studio in the same workspace as your run.')
        return
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        for (row,) in conn.execute('SELECT record FROM workflows ORDER BY rowid DESC LIMIT 100'):
            item=json.loads(row)
            stages=[s for s in item.get('stages',[]) if s.get('tool')=='research']
            if not stages:
                continue
            print('Latest research workflow',item['status'])
            for s in stages:
                print('Step',s['id'],s['status'])
                for a in s.get('attempts',[]):
                    name=a.get('name')
                    if name not in ('Crossref','Wikipedia search'):
                        name='Selected document'
                    print(name,a['status'],a.get('error') or '')
                if s.get('error') and not s.get('attempts'):
                    print(s['error'])
            return
    print('No research workflow in the last 100 records.')


if __name__=='__main__':
    main()
