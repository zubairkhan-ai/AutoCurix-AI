"""Phase 7C. Validate the entire retained graph before analysis or offline copying."""
from dataclasses import dataclass, replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .failure_ontology import VERSION, _ID, identifier, require
from .graph_reasoning import _history, _MAX_WORKFLOWS, _MAX_INCIDENTS
from .graph_store import FailureGraph, _body
from .reasoning_paths import classify_attempt


@dataclass(frozen=True)
class Snapshot:
    # Newest workflow first. Each event keeps its original order within that workflow.
    workflows: tuple
    counts: dict
    digest: str


def snapshot(graph):
    """One SQLite transaction. Reject incomplete histories, including old and unrelated rows."""
    with graph._connect() as db:
        tables = ("workflows", "cases", "nodes", "edges")
        counts = {t: db.execute(f"SELECT count(*) FROM {t}").fetchone()[0] if db else 0
                  for t in tables}
        if db is None:
            return Snapshot((), counts, identifier(VERSION, []))
        require(counts["workflows"] <= _MAX_WORKFLOWS and counts["cases"] <= _MAX_INCIDENTS)
        # Each retained edge is incident-owned. Every retained node must participate.
        require(counts["edges"] <= counts["cases"] * 255 and counts["nodes"] <= 2 * counts["edges"])
        require(db.execute("PRAGMA integrity_check(1)").fetchone()[0] == "ok")
        require(db.execute("PRAGMA foreign_key_check").fetchone() is None)
        require(db.execute("""SELECT 1 FROM nodes n WHERE
                  NOT EXISTS (SELECT 1 FROM edges WHERE source=n.id)
              AND NOT EXISTS (SELECT 1 FROM edges WHERE target=n.id) LIMIT 1""").fetchone() is None)
        index = [tuple(r) for r in db.execute(
            "SELECT seq,workflow,digest FROM workflows ORDER BY seq DESC")]
        records = []
        for (seq, wid, _), paths in zip(index, _history(db, None), strict=True):
            require(paths.cases[0].workflow == wid)
            events = []
            for case in paths.cases:
                bucket, witness = classify_attempt(case, paths)
                events.append((case, bucket, witness.id if witness else None))
            records.append((seq, tuple(events)))
        require(len(records) == counts["workflows"])
        require(sum(len(batch) for _, batch in records) == counts["cases"])
        # The checked workflow bodies deterministically define all edges and nodes.
        return Snapshot(tuple(records), counts, identifier(VERSION, index))


def _populate(graph, source):
    """Recreate the known schema from checked incidents only. Keep sequence numbers and IDs."""
    with graph._connect(write=True) as db:
        for seq, batch in reversed(source.workflows):
            digest = identifier([_body(case) for case, _, _ in batch])
            db.execute("INSERT INTO workflows(seq,workflow,digest) VALUES(?,?,?)",
                       (seq, batch[0][0].workflow, digest))
            previous = None
            for case, _, _ in batch:
                graph._insert(db, case, previous)
                previous = case.id


def rebuild_copy(config, destination, *, expected_sha256):
    """Create an independent graph in a fresh workspace. No in-place repair or file imports."""
    require(type(expected_sha256) is str and _ID.fullmatch(expected_sha256))
    source = snapshot(FailureGraph(config))
    require(source.workflows and source.digest == expected_sha256)
    destination = Path(destination).absolute()
    if (destination.resolve() != destination or destination.is_relative_to(config.workspace.resolve())
            or not destination.parent.is_dir() or destination.exists() or destination.is_symlink()):
        raise ValueError("Choose a new directory outside the active workspace")
    target = FailureGraph(replace(config, workspace=destination))
    # Verify the candidate before publishing. Use exclusive publication on the same
    # volume. Windows rename refuses existing files. POSIX rename could overwrite.
    with TemporaryDirectory(dir=destination.parent, prefix=".phoenix-copy-") as tmp:
        stage = FailureGraph(replace(config, workspace=Path(tmp)))
        _populate(stage, source)
        require(snapshot(stage) == source)
        destination.mkdir(mode=0o700)
        try:
            target.path.parent.mkdir(mode=0o700)
            target._safe()
            if os.name == "nt":
                stage.path.rename(target.path)
            else:
                os.link(stage.path, target.path)
        except BaseException:
            # Never remove a file owned by another writer.
            for path in (target.path.parent, destination):
                try:
                    path.rmdir()
                except OSError:
                    pass
            raise
    require(snapshot(target) == source)
    return dict(schema_version=1, kind="graph_copy", status="verified",
                execution_authorized=False, snapshot_sha256=source.digest, counts=source.counts)
