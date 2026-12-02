import dataclasses

import pytest

from config import settings
from tools import cache


@pytest.fixture(autouse=True)
def _no_search_cache(monkeypatch):
    """Testler diskteki arama önbelleğini görmez; önbelleği deneyen testler `search_cache` kullanır."""
    monkeypatch.setattr(cache, "settings", dataclasses.replace(settings, search_cache="off"))


@pytest.fixture
def search_cache(monkeypatch, tmp_path):
    def use(mode="on", ttl_hours=168):
        monkeypatch.setattr(cache, "settings", dataclasses.replace(
            settings, search_cache=mode, search_cache_path=str(tmp_path / "s.sqlite"),
            search_cache_ttl_hours=ttl_hours))

    yield use
    cache.close()  # Windows'ta tmp_path silinirken açık SQLite dosyası PermissionError verir
