"""Local, read-only replay of completed tool runs. No grants or session objects."""
import json
import sqlite3
from contextlib import closing


def archive_value(value):
    if isinstance(value, dict):
        return {k: archive_value(v) for k, v in value.items()
                if k not in ('approval_sha256', 'review_sha256', 'nonce', 'review', 'token')}
    if isinstance(value, (tuple, list)):
        return [archive_value(v) for v in value]
    return value


class RunStore:
    def __init__(self, root):
        self.path = root / 'memory' / 'studio.sqlite3'
        with closing(self.connect()) as db, db:
            if db.execute('PRAGMA user_version').fetchone()[0] not in (0, 1, 2):
                raise ValueError('Unsupported archive version')
            db.execute('''CREATE TABLE IF NOT EXISTS runs (
                seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, created INTEGER NOT NULL,
                status TEXT NOT NULL, prompt TEXT NOT NULL, snapshot TEXT NOT NULL)''')
            db.execute("""CREATE TABLE IF NOT EXISTS turns(seq INTEGER PRIMARY KEY,
                       thread TEXT,id TEXT UNIQUE,prompt TEXT,reply TEXT,status TEXT)""")
            db.execute("UPDATE turns SET status='interrupted' WHERE status='writing'")
            db.execute("CREATE TABLE IF NOT EXISTS jobs(seq INTEGER PRIMARY KEY,report TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS sources(name TEXT PRIMARY KEY,url TEXT)")
            db.execute("PRAGMA user_version=2")

    def connect(self):
        for suffix in ('', '-journal', '-wal', '-shm'):
            p = self.path.with_name(self.path.name + suffix)
            if p.is_symlink() or p.resolve() != p.absolute() or (
                    p.exists() and (not p.is_file() or p.stat().st_nlink != 1)):
                raise ValueError('Unsafe archive path')
        return sqlite3.connect(self.path, timeout=2)

    def save(self, s):
        if s['mode'] != 'plan' or s['busy'] or s['status'] in ('review_required', 'preview'):
            return
        with closing(self.connect()) as db, db:
            db.execute('INSERT INTO runs(id,created,status,prompt,snapshot) VALUES(?,?,?,?,?)',
                       (s['id'], s['created'], s['status'], s['text'], json.dumps(archive_value(dict(s, stored=True)))))

    def list(self):
        with closing(self.connect()) as db:
            return [dict(id=i, created=t, status=status, text=text, sample=False, stored=True)
                    for i, t, status, text in db.execute(
                        'SELECT id,created,status,prompt FROM runs ORDER BY seq DESC')]

    def load(self, key):
        with closing(self.connect()) as db:
            row = db.execute('SELECT snapshot FROM runs WHERE id=?', (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def query(self,sql,*args):
        with closing(self.connect()) as db, db:
            return db.execute(sql,args).fetchall()

    def messages(self,key):
        rows=self.query('SELECT id,prompt,reply,status FROM turns WHERE thread=? ORDER BY seq',key)
        return [dict(id=i,text=t,reply=r,status=s) for i,t,r,s in rows]

    def threads(self):
        rows=self.query("""SELECT a.thread,substr(a.prompt,1,80) FROM turns a JOIN
             (SELECT thread,min(seq) f,max(seq) l FROM turns GROUP BY thread) b
             ON a.seq=b.f ORDER BY b.l DESC""")
        return [dict(id=i,title=t) for i,t in rows]

    def jobs(self):
        return [dict(json.loads(r[1]), graph_key='agent:'+str(r[0])) for r in self.query(
            'SELECT seq,report FROM jobs ORDER BY seq DESC LIMIT 100')]
