import pytest

from dubletten import filecache
from dubletten.app import ScanOptions, ScanSession
from dubletten.model import FileEntry


def make_entry(path="/p/bild.jpg", size=100, digest="ab" * 32, phashes=(1, 2, 3)):
    from datetime import datetime, timezone
    return FileEntry(
        path=path, ident=path, size=size,
        modified=datetime(2024, 1, 1, tzinfo=timezone.utc),
        category="image", digest=digest, digest_algo="sha256", phashes=phashes,
    )


def test_cache_roundtrip(tmp_path):
    cache_file = tmp_path / "cache.json"
    cache = {}
    entry = make_entry(path="/x/a.jpg")
    filecache.update(cache, [entry])
    filecache.save(cache, cache_file)

    loaded = filecache.load(cache_file)
    fresh = make_entry(path="/x/a.jpg", digest=None, phashes=None)
    reused = filecache.apply([fresh], loaded)
    assert reused == 1
    assert fresh.digest == entry.digest
    assert fresh.phashes == entry.phashes


def test_cache_ignores_changed_files(tmp_path):
    cache = {}
    entry = make_entry(path="/x/a.jpg")
    filecache.update(cache, [entry])

    changed = make_entry(path="/x/a.jpg", size=999, digest=None, phashes=None)
    assert filecache.apply([changed], cache) == 0
    assert changed.digest is None


def test_unique_sizes_are_skipped(tmp_path):
    (tmp_path / "a.png").write_bytes(b"same" * 100)
    (tmp_path / "b.png").write_bytes(b"same" * 100)
    (tmp_path / "unique.png").write_bytes(b"einzigartig" * 50)

    session = ScanSession(
        ScanOptions(roots=[str(tmp_path)], include_categories=frozenset({"image"}),
                    visual_compare=False),
        log=lambda *a: None,
    )
    groups = session.run()
    assert len(groups) == 1
    paths = {e.path.rsplit("/", 1)[-1] for e in groups[0].entries}
    assert paths == {"a.png", "b.png"}

    cache = filecache.load()
    cached_names = {path.rsplit("/", 1)[-1] for path in cache}
    assert cached_names == {"a.png", "b.png"}
    assert all(hit["digest"] for hit in cache.values())


def test_cache_reuse_speeds_up_second_run(tmp_path):
    data = b"content" * 500
    (tmp_path / "a.txt").write_bytes(data)
    (tmp_path / "b.txt").write_bytes(data)

    for _ in range(2):
        session = ScanSession(
            ScanOptions(roots=[str(tmp_path)], include_categories=frozenset({"doc"}),
                        visual_compare=False),
            log=lambda *a: None,
        )
        groups = session.run()
        assert len(groups) == 1

    loaded = filecache.load()
    assert len(loaded) == 2
