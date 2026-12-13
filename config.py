"""Tüm ayarların tek kaynağı. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

load_dotenv()


def _env(name: str, default: str) -> str:
    return os.getenv(name, default)


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def _ollama_host(value: str) -> str:
    """Ollama sunucusunun OLLAMA_HOST biçimini (0.0.0.0:11434) istemci adresine çevirir."""
    value = value.strip().rstrip("/")
    if "://" not in value:
        value = "http://" + value
    scheme, rest = value.split("://", 1)
    if rest == "0.0.0.0" or rest.startswith("0.0.0.0:"):
        rest = "localhost" + rest[len("0.0.0.0"):]
    return f"{scheme}://{rest}"


@dataclass(frozen=True)
class Settings:
    llm_mode: str = field(default_factory=lambda: _env("LLM_MODE", "mock"))  # "mock" | "real"
    # Sunucu makinede OLLAMA_HOST=0.0.0.0:11434 gibi dinleme ayarı .env'i ezebilir; istemci adresine çevrilir
    ollama_host: str = field(default_factory=lambda: _ollama_host(_env("OLLAMA_HOST", "http://localhost:11434")))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "qwen3:8b"))
    embed_model: str = field(default_factory=lambda: _env("EMBED_MODEL", "nomic-embed-text"))
    llm_timeout: int = field(default_factory=lambda: _int("LLM_TIMEOUT", 120))
    max_concurrency: int = field(default_factory=lambda: _int("MAX_CONCURRENCY", 4))  # graf node'ları
    llm_max_parallel: int = field(default_factory=lambda: _int("LLM_MAX_PARALLEL", 2))  # Ollama'ya eşzamanlı istek
    reader_top_chunks: int = field(default_factory=lambda: _int("READER_TOP_CHUNKS", 2))  # kaynak başına LLM parçası
    reader_chunk_size: int = field(default_factory=lambda: _int("READER_CHUNK_SIZE", 1200))  # parça boyutu (karakter)
    reader_chunk_overlap: int = field(default_factory=lambda: _int("READER_CHUNK_OVERLAP", 200))  # parça örtüşmesi
    llm_http_retries: int = field(default_factory=lambda: _int("LLM_HTTP_RETRIES", 2))
    max_rounds: int = field(default_factory=lambda: _int("MAX_ROUNDS", 2))
    max_subquestions: int = field(default_factory=lambda: _int("MAX_SUBQUESTIONS", 5))
    sources_per_question: int = field(default_factory=lambda: _int("SOURCES_PER_QUESTION", 4))
    tavily_api_key: str = field(default_factory=lambda: _env("TAVILY_API_KEY", ""))
    # İsteğe bağlı: anahtarsız da çalışır ama ortak hız sınırı yüzünden sık 429 döner
    semantic_scholar_api_key: str = field(default_factory=lambda: _env("SEMANTIC_SCHOLAR_API_KEY", ""))
    search_cache: str = field(default_factory=lambda: _env("SEARCH_CACHE", "on"))  # on | off | offline
    search_cache_path: str = field(default_factory=lambda: _env("SEARCH_CACHE_PATH", ".cache/search.sqlite"))
    search_cache_ttl_hours: int = field(default_factory=lambda: _int("SEARCH_CACHE_TTL_HOURS", 168))
    # Sayfa önbelleği: FETCH_CACHE verilmezse SEARCH_CACHE modunu izler (offline demo tek ayarla çalışır)
    fetch_cache: str = field(default_factory=lambda: _env("FETCH_CACHE", ""))  # on | off | offline | ""
    fetch_cache_path: str = field(default_factory=lambda: _env("FETCH_CACHE_PATH", ".cache/pages.sqlite"))
    fetch_cache_ttl_hours: int = field(default_factory=lambda: _int("FETCH_CACHE_TTL_HOURS", 168))
    log_dir: str = field(default_factory=lambda: _env("LOG_DIR", "logs"))

    @property
    def is_mock(self) -> bool:
        return self.llm_mode.lower() != "real"


settings = Settings()
