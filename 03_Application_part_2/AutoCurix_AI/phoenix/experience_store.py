"""Small, workspace-local SQLite store. No plans, tool payloads or free text."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import stat


_LIMIT = 4096
_VERSION = 1
_SCHEMA = """CREATE TABLE experience (
    seq INTEGER PRIMARY KEY,
    run TEXT NOT NULL UNIQUE,
    signature TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN
        ('early','late','adapted','other','exhausted','pending','corrected')),
    field TEXT,
    context TEXT,
    original TEXT,
    resolution TEXT UNIQUE
)"""
_INDEX = "CREATE INDEX by_signature ON experience(signature,seq)"


class ExperienceStore:
    """One finalized observation per run. Only the supervisor writes observations."""

    def __init__(self, directory):
        self.path = Path(directory).absolute() / "recovery_v1.sqlite3"

    def _safe(self):
        if self.path.parent.resolve() != self.path.parent:
            raise OSError("Redirected memory directory")
        for suffix in ("", "-journal", "-wal", "-shm"):
            file = self.path.with_name(self.path.name + suffix)
            try:
                info = file.lstat()
            except FileNotFoundError:
                continue
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or file.resolve() != file:
                raise OSError("Invalid memory file")

    @contextmanager
    def _open(self, *, write):
        self._safe()
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        uri = self.path.as_uri() + ("?mode=rwc" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=0.025)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            schema = dict(db.execute(
                "SELECT name, sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'"))
            if write and version == 0 and not schema:
                db.execute(_SCHEMA)
                db.execute(_INDEX)
                db.execute(f"PRAGMA user_version={_VERSION}")
            elif version != _VERSION or schema != {"experience": _SCHEMA, "by_signature": _INDEX}:
                raise sqlite3.DatabaseError("Unrecognized experience schema")
            yield db

    def recent(self, signature, limit):
        self._safe()
        if not self.path.exists():
            return ()
        with self._open(write=False) as db:
            return tuple(row[0] for row in db.execute(
                "SELECT outcome FROM experience WHERE signature=? ORDER BY seq DESC LIMIT ?",
                (signature, limit)))

    def record(self, run, signature, outcome, *, field=None, context=None, original=None):
        with self._open(write=True) as db:
            added = db.execute(
                """INSERT INTO experience(run, signature, outcome, field, context, original)
                   VALUES(?,?,?,?,?,?) ON CONFLICT(run) DO NOTHING""",
                (run, signature, outcome, field, context, original)).rowcount
            if added:
                db.execute("""DELETE FROM experience WHERE seq <=
                    (SELECT seq FROM experience ORDER BY seq DESC LIMIT 1 OFFSET ?)""", (_LIMIT,))
            return bool(added)

    def pending(self, run):
        if not self.path.exists():
            return None
        with self._open(write=False) as db:
            return db.execute(
                "SELECT field, context, original FROM experience WHERE run=? AND outcome='pending'",
                (run,)).fetchone()

    def resolve(self, run, proof, new_run):
        # Apply once and only to the unchanged pending record. Erase the comparison tokens.
        with self._open(write=True) as db:
            return bool(db.execute(
                """UPDATE experience SET outcome='corrected', resolution=?,
                       context=NULL, original=NULL, field=NULL
                   WHERE run=? AND outcome='pending' AND field=? AND context=? AND original=?
                   AND NOT EXISTS (SELECT 1 FROM experience WHERE resolution=?)""",
                (new_run, run, *proof, new_run)).rowcount)
