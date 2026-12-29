"""Workspace-local, indexed Agent Failure Knowledge Graph. No execution privileges."""
from contextlib import closing, contextmanager
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import stat

from .failure_ontology import Incident, SUCCESS, VERSION, _ID, _LABEL, diagram, identifier, require

_LIMIT = 1024
_SCHEMA = {
    "workflows": """CREATE TABLE workflows (
        seq INTEGER PRIMARY KEY, workflow TEXT NOT NULL UNIQUE, digest TEXT NOT NULL)""",
    "cases": """CREATE TABLE cases (
        id TEXT PRIMARY KEY, workflow TEXT NOT NULL REFERENCES workflows(workflow) ON DELETE CASCADE,
        position INTEGER NOT NULL, domain TEXT NOT NULL, capability TEXT NOT NULL,
        contract TEXT NOT NULL, origin TEXT NOT NULL, code TEXT NOT NULL, cause TEXT, mechanism TEXT,
        outcome TEXT NOT NULL, body TEXT NOT NULL CHECK(length(body)<=32768), digest TEXT NOT NULL,
        UNIQUE(workflow,position))""",
    "nodes": """CREATE TABLE nodes (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, label TEXT NOT NULL)""",
    "edges": """CREATE TABLE edges (
        incident TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
        source TEXT NOT NULL REFERENCES nodes(id), relation TEXT NOT NULL,
        target TEXT NOT NULL REFERENCES nodes(id), PRIMARY KEY(incident,source,relation,target))""",
    "by_code": "CREATE INDEX by_code ON cases(code,origin)",
    "by_domain": "CREATE INDEX by_domain ON cases(domain,capability)",
    "by_mechanism": "CREATE INDEX by_mechanism ON cases(mechanism) WHERE mechanism IS NOT NULL",
    "by_cause": "CREATE INDEX by_cause ON cases(cause) WHERE cause IS NOT NULL",
    "outbound": "CREATE INDEX outbound ON edges(source,relation)",
    "inbound": "CREATE INDEX inbound ON edges(target,relation)",
}
_COLUMNS = ("workflow", "position", "domain", "capability", "contract", "origin",
            "code", "cause", "mechanism", "outcome")


def _limit(value):
    if type(value) is not int or not 1 <= value <= 50:
        raise ValueError("Use a limit from 1 through 50")
    return value


def _body(case):
    return json.dumps(asdict(case), sort_keys=True, separators=(",", ":"), allow_nan=False)


def _decode(row):
    raw = row["body"]
    require(len(raw) <= 32768 and identifier(raw) == row["digest"])
    fields = json.loads(raw)
    fields["references"] = tuple(fields["references"])
    fields["facts"] = tuple(tuple(x) for x in fields["facts"])
    fields["blocked"] = tuple(tuple(x) for x in fields["blocked"])
    case = Incident(**fields)
    require(case.outcome != "pending" and row["id"] == case.id and _body(case) == raw
            and all(row[k] == getattr(case, k) for k in _COLUMNS))
    return case


def _match(query, prior):
    """Match evidence, never request text. Prefer local contracts over analogies."""
    if query.origin != prior.origin or query.workflow == prior.workflow:
        return ()
    if (query.domain, query.capability) == (prior.domain, prior.capability) and query.contract != prior.contract:
        return ()
    if query.mechanism and prior.mechanism and query.mechanism != prior.mechanism:
        return ()
    # Domain-specific cause names may refer to the same observed mechanism.
    # A shared category by itself is never a reason to transfer information.
    if (query.cause and prior.cause and query.cause != prior.cause
            and not (query.domain != prior.domain and query.mechanism
                     and query.mechanism == prior.mechanism)):
        return ()
    if query.diagnosis != prior.diagnosis:
        return ()
    if (query.domain != prior.domain and not query.mechanism
            and query.condition in (None, "unspecified")):
        return ()
    if query.condition != prior.condition:
        return ()
    reasons = [k for k in ("code", "mechanism", "cause")
               if getattr(query, k) and getattr(query, k) == getattr(prior, k)]
    if not reasons or query.category == "unknown" or prior.category != query.category:
        return ()
    if query.condition and query.condition != "unspecified":
        reasons.append("condition")
    if query.contract == prior.contract:
        reasons.insert(0, "contract")
    return tuple(reasons)


class FailureGraph:
    """Public operations are read-only. The supervised flow owns the private append path."""

    def __init__(self, config):
        self.path = Path(config.workspace).absolute() / "memory" / "failure_graph_v1.sqlite3"

    def _safe(self):
        root = self.path.parent
        if root.resolve() != root:
            raise OSError("Redirected graph directory")
        for entry in (root.parent, root, *(self.path.with_name(self.path.name + s)
                                           for s in ("", "-journal", "-shm", "-wal"))):
            try:
                info = entry.lstat()
            except FileNotFoundError:
                continue
            if (entry.resolve() != entry or stat.S_ISLNK(info.st_mode)
                    or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                raise OSError("Redirected graph path")
            if entry.parent == root and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
                raise OSError("Invalid graph file")

    @contextmanager
    def _connect(self, write=False):
        self._safe()
        if not write and not self.path.exists():
            yield None
            return
        if write:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._safe()
        mode = "rwc" if write else "ro"
        with closing(sqlite3.connect(self.path.as_uri()+"?mode="+mode, uri=True, timeout=0.2)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            schema = {r[0]: r[1] for r in db.execute(
                "SELECT name,sql FROM sqlite_master WHERE name NOT GLOB 'sqlite_*'")}
            if write and not version and not schema:
                for sql in _SCHEMA.values():
                    db.execute(sql)
                db.execute(f"PRAGMA user_version={VERSION}")
            elif version != VERSION or schema != _SCHEMA:
                raise sqlite3.DatabaseError("Unexpected failure graph schema")
            yield db

    @staticmethod
    def _insert(db, case, previous):
        body = _body(case)
        db.execute("INSERT INTO cases VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (case.id, *(getattr(case, k) for k in _COLUMNS), body, identifier(body)))
        nodes, edges = diagram(case, previous)
        db.executemany("INSERT INTO nodes VALUES (?,?,?) ON CONFLICT(id) DO NOTHING",
                       ((uid, kind, label) for uid, (kind, label) in nodes.items()))
        db.executemany("INSERT INTO edges VALUES (?,?,?,?)",
                       ((case.id, *edge) for edge in sorted(edges)))

    def _record(self, cases):
        if not cases:
            return "no_incidents"
        require(len(cases) <= 128 and all(type(c) is Incident and c.position == i
                and c.workflow == cases[0].workflow and c.outcome != "pending" for i, c in enumerate(cases)))
        workflow = cases[0].workflow
        signature = identifier([_body(c) for c in cases])
        with self._connect(write=True) as db:
            existing = db.execute("SELECT digest FROM workflows WHERE workflow=?", (workflow,)).fetchone()
            if existing:
                require(existing[0] == signature)
                return "already_recorded"
            db.execute("INSERT INTO workflows(workflow,digest) VALUES (?,?)", (workflow, signature))
            previous = None
            for case in cases:
                self._insert(db, case, previous)
                previous = case.id
            # Retain whole histories. Prune only nodes no remaining edge references.
            expired = db.execute("DELETE FROM workflows WHERE seq <= "
                                 "(SELECT seq FROM workflows ORDER BY seq DESC LIMIT 1 OFFSET ?)",
                                 (_LIMIT,)).rowcount
            if expired:
                db.execute("DELETE FROM nodes WHERE NOT EXISTS (SELECT 1 FROM edges WHERE source=nodes.id)"
                           " AND NOT EXISTS (SELECT 1 FROM edges WHERE target=nodes.id)")
        return "recorded"

    @staticmethod
    def _get(db, uid):
        if type(uid) is not str or not _ID.fullmatch(uid):
            raise ValueError("Expected an incident ID")
        row = db.execute("SELECT * FROM cases WHERE id=?", (uid,)).fetchone() if db else None
        if row is None:
            raise ValueError("Incident not found")
        return _decode(row)

    def summary(self):
        with self._connect() as db:
            counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if db else 0
                      for table in ("workflows", "cases", "nodes", "edges")}
            domains = [] if not db else [
                dict(row) for row in db.execute(
                    """SELECT domain,count(*) AS incidents,
                       sum(CASE WHEN outcome IN (?,?) THEN 1 ELSE 0 END) AS verified_recoveries
                       FROM cases GROUP BY domain ORDER BY domain""", SUCCESS)]
            require(all(_LABEL.fullmatch(d["domain"]) for d in domains))
            return {**counts, "domains": domains}

    def recent(self, *, domain=None, code=None, limit=10):
        args, clauses = [], []
        for field, value in (("domain", domain), ("code", code)):
            if value is not None:
                require(type(value) is str and _LABEL.fullmatch(value))
                clauses.append("c."+field+"=?")
                args.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        args.append(_limit(limit))
        with self._connect() as db:
            if not db:
                return []
            return [_decode(row).public() for row in db.execute(
                "SELECT c.* FROM cases c JOIN workflows w USING(workflow)" + where +
                " ORDER BY w.seq DESC,c.position LIMIT ?", args)]

    def trace(self, uid):
        """Follow the incident to its workflow, then read only that workflow's edges."""
        with self._connect() as db:
            return self._trace(db, uid)

    @staticmethod
    def _trace(db, uid):
        case = FailureGraph._get(db, uid)
        workflow = case.workflow
        rows = db.execute("SELECT * FROM cases WHERE workflow=? ORDER BY position LIMIT 129",
                          (workflow,)).fetchall()
        require(0 < len(rows) <= 128)
        cases = [_decode(r) for r in rows]
        digest = db.execute("SELECT digest FROM workflows WHERE workflow=?", (workflow,)).fetchone()
        require(digest and digest[0] == identifier([_body(c) for c in cases]))
        nodes, edges = {}, []
        previous = None
        for index, event in enumerate(cases):
            require(event.position == index)
            expected, links = diagram(event, previous)
            rows = db.execute("""SELECT source,relation,target,s.kind,s.label,t.kind,t.label
                FROM edges JOIN nodes s ON s.id=source JOIN nodes t ON t.id=target
                WHERE incident=? ORDER BY source,relation,target LIMIT 256""", (event.id,)).fetchall()
            require([tuple(r[:3]) for r in rows] == sorted(links))
            for source, relation, target, sk, sl, tk, tl in rows:
                require(expected[source] == (sk, sl) and expected[target] == (tk, tl))
                edges.append(dict(incident=event.id, source=source, relation=relation, target=target))
            nodes.update(expected)
            previous = event.id
        return {"workflow": workflow, "focus": uid, "incidents": [c.public() for c in cases],
                "nodes": [dict(id=n, kind=k, label=v) for n, (k, v) in sorted(nodes.items())],
                "edges": edges}
    def similar(self, uid, *, limit=5, cross_domain=False):
        with self._connect() as db:
            self._trace(db, uid)
            return self._lookup(db, self._get(db, uid), limit, cross_domain)

    def _prior(self, case, limit=5):
        with self._connect() as db:
            return self._lookup(db, case, limit, False)

    @staticmethod
    def _lookup(db, query, limit, cross_domain):
        _limit(limit)
        require(type(cross_domain) is bool)
        if not db:
            return []
        # Indexable equality lookups. Keep only the best bounded set in memory.
        import heapq
        rows = db.execute("""SELECT c.*,w.seq FROM cases c JOIN workflows w USING(workflow)
            WHERE (code=? OR mechanism=? OR cause=?) AND c.workflow<>? AND origin=?""",
            (query.code, query.mechanism, query.cause, query.workflow, query.origin))

        def candidates():
            for row in rows:
                if cross_domain and row["domain"] == query.domain:
                    continue
                other = _decode(row)
                reasons = _match(query, other)
                if not reasons:
                    continue
                priority = ("contract" in reasons, "code" in reasons, len(reasons),
                            other.outcome in SUCCESS, row["seq"], -other.position)
                yield priority, dict(id=other.id, domain=other.domain, capability=other.capability,
                                     code=other.code, cause=other.cause, mechanism=other.mechanism,
                                     matched_on=list(reasons), cross_domain=query.domain != other.domain,
                                     outcome=other.outcome, verified_strategy=other.strategy
                                     if other.outcome in SUCCESS else None, proof=other.verification,
                                     execution_authorized=False)

        matches = [item for _, item in heapq.nlargest(limit, candidates(), key=lambda pair: pair[0])]
        # Validate the selected graph paths under the same snapshot before
        # showing them to an operator. An orphaned index row is not evidence.
        checked = set()
        for match in matches:
            if match["id"] not in checked:
                trace = FailureGraph._trace(db, match["id"])
                checked.update(c["id"] for c in trace["incidents"])
        return matches
