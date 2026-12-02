"""Arama önbelleği: aynı sorgu ikinci kez ağa gitmez.

Neden: Semantic Scholar'ın kotası dar, Tavily'nin aylık sınırı var. Değerlendirme aynı
soruları defalarca çalıştırır; demo da ağ yokken çalışabilmeli.

Modlar (SEARCH_CACHE):
    on       taze kayıt varsa onu döner, yoksa arar ve boş olmayan sonucu saklar (varsayılan)
    off      önbellek hiç kullanılmaz
    offline  yalnızca önbellekten okur, süresi geçmiş kayıtlar da geçerli; kayıt yoksa
             ağa gitmeden boş liste döner (demo için)

Anahtar: araç adı + küçük harfe indirilmiş, boşlukları sadeleştirilmiş sorgu + k.
sub_question_id anahtara girmez: aynı sorgu farklı alt sorulardan gelirse kayıt paylaşılır,
okurken çağıranın kimliği yazılır. Boş sonuçlar saklanmaz (çoğu zaman geçici bir hatadır).

    python -m tools.cache stats
    python -m tools.cache clear
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import re
import sqlite3
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from config import settings
from graph.state import Source

log = logging.getLogger(__name__)

MODES = ("on", "off", "offline")
_WS = re.compile(r"\s+")
_lock = threading.Lock()
_conns: dict[str, sqlite3.Connection] = {}

SearchFn = Callable[..., list[Source]]


def _mode() -> str:
    mode = settings.search_cache.lower().strip()
    if mode not in MODES:
        log.warning("Bilinmeyen SEARCH_CACHE=%r, 'on' kullanılıyor", mode)
        return "on"
    return mode


def _db() -> sqlite3.Connection:
    """Yol başına tek bağlantı; erişim _lock ile sıraya girer (thread'ler arası paylaşılır)."""
    path = settings.search_cache_path
    conn = _conns.get(path)
    if conn is None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS search ("
            " key TEXT PRIMARY KEY, tool TEXT, query TEXT, k INTEGER,"
            " created REAL, sources TEXT)"
        )
        conn.commit()
        _conns[path] = conn
    return conn


def _key(tool: str, query: str, k: int) -> tuple[str, str]:
    # "İ".lower() == "i" + U+0307 (birleşik nokta); onu atınca "NEDİR" ile "nedir" aynı anahtar olur
    q = _WS.sub(" ", query or "").strip().lower().replace("\u0307", "")
    return f"{tool}|{k}|{q}", q


def get(tool: str, query: str, k: int, *, max_age: float | None) -> list[dict] | None:
    key, _ = _key(tool, query, k)
    with _lock:
        row = _db().execute("SELECT created, sources FROM search WHERE key = ?", (key,)).fetchone()
    if row is None:
        return None
    created, payload = row
    if max_age is not None and time.time() - created > max_age:
        return None
    return json.loads(payload)


def put(tool: str, query: str, k: int, sources: list[Source]) -> None:
    key, q = _key(tool, query, k)
    payload = json.dumps([s.model_dump(exclude={"sub_question_id"}) for s in sources],
                         ensure_ascii=False)
    with _lock:
        db = _db()
        db.execute("INSERT OR REPLACE INTO search VALUES (?, ?, ?, ?, ?, ?)",
                   (key, tool, q, k, time.time(), payload))
        db.commit()


def cached(tool: str) -> Callable[[SearchFn], SearchFn]:
    """`fn(query, sub_question_id, k=...) -> list[Source]` biçimindeki aramaları önbelleğe alır.

    Önbellek hatası aramayı asla kırmaz: okuma/yazma başarısızsa doğrudan arama yapılır.
    """

    def decorator(fn: SearchFn) -> SearchFn:
        default_k = inspect.signature(fn).parameters["k"].default

        @functools.wraps(fn)
        def wrapper(query: str, sub_question_id: str, k: int = default_k) -> list[Source]:
            def call() -> list[Source]:
                return fn(query, sub_question_id, k)

            mode = _mode()
            if mode == "off":
                return call()
            max_age = None if mode == "offline" else settings.search_cache_ttl_hours * 3600
            try:
                hit = get(tool, query, k, max_age=max_age)
            except Exception as e:
                log.warning("Önbellek okunamadı (%s), doğrudan aranıyor", e)
                return call()
            if hit is not None:
                log.info("Önbellekten: %s %r", tool, query)
                return [Source(**s, sub_question_id=sub_question_id) for s in hit]
            if mode == "offline":
                log.warning("Offline mod, önbellekte yok: %s %r", tool, query)
                return []
            sources = call()
            if sources:
                try:
                    put(tool, query, k, sources)
                except Exception as e:
                    log.warning("Önbelleğe yazılamadı: %s", e)
            return sources

        return wrapper

    return decorator


def close() -> None:
    """Açık bağlantıları kapatır (testler ve süreç sonu için; Windows'ta dosya kilidini bırakır)."""
    with _lock:
        for conn in _conns.values():
            conn.close()
        _conns.clear()


def stats() -> dict[str, int]:
    with _lock:
        rows = _db().execute("SELECT tool, COUNT(*) FROM search GROUP BY tool").fetchall()
    return dict(rows)


def clear(tool: str | None = None) -> int:
    with _lock:
        db = _db()
        cur = (db.execute("DELETE FROM search WHERE tool = ?", (tool,)) if tool
               else db.execute("DELETE FROM search"))
        db.commit()
    return cur.rowcount


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else "stats"
    if cmd == "stats":
        counts = stats()
        print(f"{settings.search_cache_path} (mod: {_mode()})")
        for tool, n in sorted(counts.items()):
            print(f"  {tool}: {n} kayıt")
        if not counts:
            print("  boş")
        return 0
    if cmd == "clear":
        print(f"{clear(argv[1] if len(argv) > 1 else None)} kayıt silindi")
        return 0
    print("kullanım: python -m tools.cache [stats | clear [araç]]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
