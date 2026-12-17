import os
from datetime import datetime, timezone

from dubletten.actions import execute_deletion
from dubletten.model import FileEntry


def make_entry(tmp_path, name):
    file_path = tmp_path / name
    file_path.write_bytes(b"x")
    return FileEntry(path=str(file_path), ident=str(file_path), size=1,
                     modified=datetime(2024, 1, 1, tzinfo=timezone.utc))


def test_execute_deletion_reports_progress(tmp_path):
    entries = [make_entry(tmp_path, f"f{i}.txt") for i in range(5)]
    seen = []

    ok, failed, deleted = execute_deletion(
        entries, permanent=True,
        progress=lambda phase, cur, total: seen.append((phase, cur, total)))

    assert (ok, failed) == (5, 0)
    assert deleted == entries
    assert seen[0] == ("Löschen", 1, 5)
    assert seen[-1] == ("Löschen", 5, 5)
    assert [c for _p, c, _t in seen] == [1, 2, 3, 4, 5]
    assert all(not os.path.exists(e.ident) for e in entries)


def test_execute_deletion_cancel_stops_early(tmp_path):
    entries = [make_entry(tmp_path, f"f{i}.txt") for i in range(10)]
    calls = {"n": 0}

    def should_stop():
        calls["n"] += 1
        return calls["n"] > 3

    ok, failed, deleted = execute_deletion(
        entries, permanent=True, should_stop=should_stop)

    assert ok < 10
    assert len(deleted) == ok
    remaining = sum(1 for e in entries if os.path.exists(e.ident))
    assert remaining == 10 - ok
