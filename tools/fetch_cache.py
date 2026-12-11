"""Sayfa önbelleği: indirilen ve temizlenen sayfa metinleri ikinci kez ağa gitmez (Rol B).

Neden: Değerlendirme aynı kaynakları defalarca okur; demo da ağ yokken çalışabilmeli.
Arama önbelleği (tools/cache.py) ile birlikte internetsiz demoyu tamamlar.

Modlar (FETCH_CACHE; boş bırakılırsa SEARCH_CACHE modunu izler):
    on       taze kayıt varsa onu döner, yoksa indirir ve boş olmayan metni saklar (varsayılan)
    off      önbellek hiç kullanılmaz
    offline  yalnızca önbellekten okur, süresi geçmiş kayıtlar da geçerli; kayıt yoksa
             ağa gitmeden boş metin döner (demo için)

Anahtar: normalleştirilmiş URL (şema/alan adı küçük harf, fragment ve izleme parametreleri
temizlenmiş, sorgu parametreleri sıralı). arXiv abs/pdf adresleri ayrı tutulur çünkü
içerikleri (özet vs tam makale) farklıdır. Boş metinler saklanmaz.

    python -m tools.fetch_cache stats
    python -m tools.fetch_cache clear
"""

from __future__ import annotations

import logging
import sqlite3
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from config import settings

log = logging.getLogger(__name__)

MODES = ("on", "off", "offline")
_TRACKING_PARAMS = {"fbclid", "gclid", "ref"}
_lock = threading.Lock()
_conns: dict[str, sqlite3.Connection] = {}


def mode() -> str:
    raw = (settings.fetch_cache or settings.search_cache).lower().strip()
    if raw not in MODES:
        log.warning("Bilinmeyen FETCH_CACHE=%r, 'on' kullanılıyor", raw)
        return "on"
    return raw


def _db() -> sqlite3.Connection:
    """Yol başına tek bağlantı; erişim _lock ile sıraya girer (thread'ler arası paylaşılır)."""
    path = settings.fetch_cache_path
    conn = _conns.get(path)
    if conn is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS pages ("
            " key TEXT PRIMARY KEY, url TEXT, created REAL, text TEXT)"
        )
        conn.commit()
        _conns[path] = conn
    return conn


def _is_tracking(param: str) -> bool:
    p = param.lower()
    return p.startswith("utm_") or p in _TRACKING_PARAMS


def _key(url: str) -> str:
    parts = urlsplit((url or "").strip())
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not _is_tracking(k)
    )
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def get(url: str, *, max_age: float | None) -> str | None:
    key = _key(url)
    with _lock:
        row = _db().execute("SELECT created, text FROM pages WHERE key = ?", (key,)).fetchone()
    if row is None:
        return None
    created, text = row
    if max_age is not None and time.time() - created > max_age:
        return None
    return text


def put(url: str, text: str) -> None:
    key = _key(url)
    with _lock:
        db = _db()
        db.execute(
            "INSERT OR REPLACE INTO pages VALUES (?, ?, ?, ?)",
            (key, url.strip(), time.time(), text),
        )
        db.commit()


def close() -> None:
    """Açık bağlantıları kapatır (testler ve süreç sonu için; Windows'ta dosya kilidini bırakır)."""
    with _lock:
        for conn in _conns.values():
            conn.close()
        _conns.clear()


def stats() -> dict[str, int]:
    with _lock:
        row = _db().execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(text)), 0) FROM pages").fetchone()
    return {"pages": row[0], "chars": row[1]}


def clear() -> int:
    with _lock:
        db = _db()
        cur = db.execute("DELETE FROM pages")
        db.commit()
    return cur.rowcount


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "stats"
    if cmd == "stats":
        info = stats()
        print(f"{settings.fetch_cache_path} (mod: {mode()})")
        if info["pages"]:
            print(f"  {info['pages']} sayfa ({info['chars']:,} karakter)")
        else:
            print("  boş")
        return 0
    if cmd == "clear":
        print(f"{clear()} sayfa silindi")
        return 0
    print("kullanım: python -m tools.fetch_cache [stats | clear]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
