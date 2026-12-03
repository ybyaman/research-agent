"""Ollama sunucusu sağlık kontrolü: `python -m llm.doctor`.

Ortak sunucuya bağlanan herkes gerçek moda geçmeden önce bunu çalıştırır. Sırayla:
sunucuya erişim, gerekli modellerin yüklü olması, kısa bir sohbet ve embedding denemesi.
Hepsi geçerse çıkış kodu 0, biri bile başarısızsa 1.

    python -m llm.doctor                 # .env'deki OLLAMA_HOST
    python -m llm.doctor --host http://192.168.1.20:11434
    python -m llm.doctor --quick         # model çağırmadan, yalnızca erişim ve model listesi
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from config import settings


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def _has_model(installed: list[str], wanted: str) -> bool:
    """`qwen3:8b` hem `qwen3:8b` hem de etiketsiz ad için `nomic-embed-text:latest` ile eşleşir."""
    wanted_full = wanted if ":" in wanted else f"{wanted}:latest"
    return wanted in installed or wanted_full in installed


def _timed(fn: Callable[[], str]) -> tuple[bool, str]:
    t0 = time.perf_counter()
    try:
        detail = fn()
    except httpx.HTTPStatusError as e:
        return False, f"HTTP {e.response.status_code}: {e.response.text[:150]}"
    except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
        return False, f"{type(e).__name__}: {e}"[:200]
    return True, f"{detail} ({time.perf_counter() - t0:.1f} sn)"


def run_checks(http: httpx.Client, model: str, embed_model: str, *, quick: bool = False) -> list[Check]:
    checks: list[Check] = []

    def version() -> str:
        r = http.get("/api/version")
        r.raise_for_status()
        return f"Ollama {r.json().get('version', '?')}"

    ok, detail = _timed(version)
    checks.append(Check("Sunucuya erişim", ok, detail))
    if not ok:
        return checks  # sunucu yoksa diğer adımlar anlamsız

    installed: list[str] = []

    def tags() -> str:
        r = http.get("/api/tags")
        r.raise_for_status()
        installed.extend(m["name"] for m in r.json().get("models", []))
        return f"{len(installed)} model yüklü"

    ok, detail = _timed(tags)
    checks.append(Check("Model listesi", ok, detail))
    for wanted in (model, embed_model):
        present = _has_model(installed, wanted)
        checks.append(Check(f"Model: {wanted}", present,
                            "yüklü" if present else f"yok, sunucuda çalıştır: ollama pull {wanted}"))

    if quick or not all(c.ok for c in checks):
        return checks

    def chat() -> str:
        r = http.post("/api/chat", json={
            "model": model, "stream": False, "think": False,
            "options": {"temperature": 0, "num_predict": 8},
            "messages": [{"role": "user", "content": "Yalnızca OK yaz."}],
        })
        r.raise_for_status()
        data = r.json()
        return f"cevap {data['message']['content'].strip()[:20]!r}, {data.get('eval_count', '?')} token"

    ok, detail = _timed(chat)
    checks.append(Check("Sohbet denemesi", ok, detail))

    def embed() -> str:
        r = http.post("/api/embed", json={"model": embed_model, "input": ["deneme"]})
        r.raise_for_status()
        return f"{len(r.json()['embeddings'][0])} boyutlu vektör"

    ok, detail = _timed(embed)
    checks.append(Check("Embedding denemesi", ok, detail))
    return checks


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m llm.doctor", description=__doc__.splitlines()[0])
    p.add_argument("--host", default=settings.ollama_host)
    p.add_argument("--model", default=settings.llm_model)
    p.add_argument("--embed-model", default=settings.embed_model)
    p.add_argument("--quick", action="store_true", help="model çağırmadan yalnızca erişim ve liste")
    p.add_argument("--timeout", type=float, default=float(settings.llm_timeout))
    args = p.parse_args(argv)

    print(f"Ollama: {args.host}")
    with httpx.Client(base_url=args.host, timeout=args.timeout) as http:
        checks = run_checks(http, args.model, args.embed_model, quick=args.quick)

    for c in checks:
        print(f"  [{'OK ' if c.ok else 'HATA'}] {c.name}: {c.detail}")

    if all(c.ok for c in checks):
        print("Hazır: .env içinde LLM_MODE=real ile çalışabilirsin.")
        return 0
    if not checks[0].ok:
        print("Sunucuya ulaşılamadı. Adres doğru mu, sunucu OLLAMA_HOST=0.0.0.0 ile mi açıldı,"
              " aynı ağda (ya da Tailscale'de) mısın?")
    return 1


if __name__ == "__main__":
    sys.exit(main())
