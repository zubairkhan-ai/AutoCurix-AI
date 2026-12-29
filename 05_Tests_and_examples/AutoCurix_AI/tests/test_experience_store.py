"""Safety and durability tests for the opt-in history file."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os
import sqlite3

import pytest

from phoenix import experience_store
from phoenix.experience_store import ExperienceStore


def test_no_side_effect_on_empty_lookup(tmp_path):
    store = ExperienceStore(tmp_path / "missing")
    assert not store.recent("not-found", 4) and not store.pending("unknown")
    assert not store.path.parent.exists()


def test_unique_runs_and_recent_window(tmp_path, monkeypatch):
    store = ExperienceStore(tmp_path)
    monkeypatch.setattr(experience_store, "_LIMIT", 4)
    for i, outcome in enumerate(["early", "exhausted", "late", "other", "adapted"]):
        assert store.record(str(i), "same", outcome)
        assert not store.record(str(i), "new", "early")
    assert store.recent("same", 10) == ("adapted", "other", "late", "exhausted")
    assert store.recent("same", 2) == ("adapted", "other")
    assert store.recent("new", 1) == ()


def test_duplicate_observation_does_not_vote_twice(tmp_path):
    store = ExperienceStore(tmp_path)
    store.record("seed", "unrelated", "late")
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(store.record, "same", "history", "late") for _ in range(2)]
        assert sum(f.result() for f in futures) == 1
    assert store.recent("history", 10) == ("late",)


def test_resolution_is_atomic_and_single_use(tmp_path):
    store = ExperienceStore(tmp_path)
    for uid in ("failed", "another"):
        store.record(uid, "topic", "pending", field="key", context="ctx", original="old")
    proof = store.pending("failed")
    assert not store.resolve("failed", ("key", "other", "old"), "success")
    assert store.resolve("failed", proof, "success")
    assert not store.resolve("failed", proof, "different")
    assert not store.resolve("another", proof, "success")
    assert store.pending("failed") is None
    with closing(sqlite3.connect(store.path)) as db:
        assert db.execute("SELECT field,context,original FROM experience WHERE run='failed'").fetchone() == (
            None, None, None)


@pytest.mark.parametrize("suffix", ["", "-shm", "-wal", "-journal"])
def test_redirected_files_rejected(tmp_path, suffix):
    store = ExperienceStore(tmp_path)
    other = tmp_path / "other"
    other.write_bytes(b"private")
    try:
        os.link(other, tmp_path / (store.path.name + suffix))
    except OSError:
        pytest.skip("Filesystem does not support hard links")
    with pytest.raises(OSError):
        store.record("one", "topic", "late")
    assert other.read_bytes() == b"private"


@pytest.mark.parametrize("version", [0, 1, 999])
def test_unrelated_database_is_preserved(tmp_path, version):
    store = ExperienceStore(tmp_path)
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("CREATE TABLE outside (value TEXT)")
        db.execute(f"PRAGMA user_version={version}")
    original = store.path.read_bytes()
    with pytest.raises(sqlite3.DatabaseError):
        store.record("one", "topic", "late")
    assert store.path.read_bytes() == original


def test_rollback_on_invalid_observation(tmp_path):
    store = ExperienceStore(tmp_path)
    store.record("one", "topic", "early")
    with pytest.raises(sqlite3.IntegrityError):
        store.record("two", "topic", "unverified")
    assert store.recent("topic", 2) == ("early",)
