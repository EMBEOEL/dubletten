import pytest

from dubletten import filecache


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(filecache, "CACHE_PATH", tmp_path / "dubletten-cache.json")
