# Multi-Agent Research Assistant

Kullanıcının sorusunu alt sorulara bölen, web ve akademik kaynaklarda arayan, bulguları doğrulayan
ve kaynak gösterimli rapor yazan, **lokal LLM (Ollama)** ile çalışan çok ajanlı araştırma asistanı.

```
Soru → Kapsam ─┬─ kapsam dışı → Ret raporu (araştırma yapılmaz)
               └─ kapsam içi → Planner → Searcher (paralel) → Reader → Critic ─┬─ yeterli → Writer → Rapor
                                  ▲                                             │
                                  └──────────── eksik var (en fazla MAX_ROUNDS) ┘
```

## Kurulum

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -e ".[dev]"          # rolüne göre: A ".[dev,search]", B ".[dev,reader,search]"
cp .env.example .env
```

Gerçek modelle çalışmak için Ollama gerekir:

```bash
ollama pull qwen3:8b
ollama pull nomic-embed-text
```

`.env` içinde `LLM_MODE=real` yap. Semantic Scholar için ücretsiz bir API anahtarı alıp `SEMANTIC_SCHOLAR_API_KEY` alanına yaz; anahtarsız ortak kota çoğu zaman dolu olduğundan arama boş döner. Ortak sunucu kullanılıyorsa `OLLAMA_HOST=http://<ip>:11434`.
Gerçek moda geçmeden önce sunucuyu kontrol et:

```bash
python -m llm.doctor          # erişim, modeller, kısa sohbet ve embedding denemesi
python -m llm.doctor --quick  # yalnızca erişim ve model listesi
```

Arama sonuçları `.cache/search.sqlite`, indirilen sayfa metinleri ise `.cache/pages.sqlite` içinde 7 gün saklanır; aynı sorgu veya sayfa ağa tekrar gitmez.
`SEARCH_CACHE=off` önbelleği kapatır, `SEARCH_CACHE=offline` yalnızca önbellekten okur (ağsız demo; `FETCH_CACHE` boşsa aynı modu izler).
Kayıtları görmek ve silmek için `python -m tools.cache stats|clear` ve `python -m tools.fetch_cache stats|clear`.

### Ortak Ollama sunucusu

Herkesin kendi makinesinde 8B model çalıştırması gerekmez. Güçlü bir makine sunucu olur, diğerleri ona bağlanır.

Sunucu makinede:

```bash
OLLAMA_HOST=0.0.0.0:11434 OLLAMA_NUM_PARALLEL=2 ollama serve
```

macOS'taki Ollama uygulaması için bunun yerine
`launchctl setenv OLLAMA_HOST 0.0.0.0:11434` ve `launchctl setenv OLLAMA_NUM_PARALLEL 2` yazıp uygulamayı yeniden başlat.
Bu ayarlar yeniden başlatmada kaybolur. Kalıcı olması için oturum açılınca ayarları verip Ollama'yı
yeniden başlatan başlangıç dosyasını kur (kaldırma komutları dosyanın içinde):

```bash
cp scripts/macos/com.researchagent.ollama-env.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.researchagent.ollama-env.plist
```

Windows'ta (PowerShell) değişkenleri kalıcı olarak ayarla, Ollama'yı görev çubuğundan kapatıp yeniden aç:

```powershell
setx OLLAMA_HOST "0.0.0.0:11434"
setx OLLAMA_NUM_PARALLEL 2
```

Windows Güvenlik Duvarı 11434 portu için izin isteyebilir; yalnızca özel ağlara izin ver.

İstemcilerde `.env` dosyasına şunları yaz:

```
LLM_MODE=real
OLLAMA_HOST=http://<sunucu-ip>:11434
LLM_MAX_PARALLEL=2
```

- `LLM_MAX_PARALLEL`, sunucudaki `OLLAMA_NUM_PARALLEL` ile aynı olmalı.
- Ollama'da kimlik doğrulama yok. Portu internete açma; aynı ağdan ya da [Tailscale](https://tailscale.com) gibi özel bir ağdan bağlan.
- Sunucu adresi ekip kanalında paylaşılır, repoya yazılmaz.

#### Farklı ağdan bağlanmak (Tailscale)

Yerel ağ adresi (`192.168.x.x`) yalnızca aynı Wi-Fi'dan çalışır; başka ağdan bağlanınca istekler zaman aşımına düşer.
Ekip sunucuya [Tailscale](https://tailscale.com) üzerinden bağlanır. Sunucu sahibi ağına kimseyi üye almaz; yalnızca sunucu makinesini paylaşır.

Bağlanacak kişi:

1. Tailscale'i kur ([indir](https://tailscale.com/download)) ve kendi hesabınla oturum aç.
2. Ekip kanalındaki paylaşım davetini aç ve kabul et. Sunucu Tailscale listende görünür.
3. `.env` içinde `OLLAMA_HOST` olarak sunucunun Tailscale adresini yaz (`100.x.y.z` ya da `.ts.net` ile biten adı; ekip kanalında).
4. `python -m llm.doctor` ile erişimi doğrula.

Sunucu sahibi:

- Tailscale yönetim panelinde **Machines** sayfasından sunucunun menüsünü açıp **Share** ile ekip arkadaşlarına davet gönderir.
- Paylaşılan kişiler yalnızca Ollama portuna erişsin diye **Access controls** sayfasındaki kuralı daraltır.
  Varsayılan kural (`"src": ["*"]`) paylaşımla gelenleri de kapsar ve makinenin bütün portlarını açar.
  `autogroup:member` yalnızca sahibin kendi cihazları, `autogroup:shared` paylaşımla gelenler, `ollama-sunucu` da
  `hosts` altına yazılan sunucu adresidir (adres repoya yazılmaz):

  ```json
  "grants": [
    {"src": ["autogroup:member"], "dst": ["*"], "ip": ["*"]},
    {"src": ["autogroup:shared"], "dst": ["ollama-sunucu"], "ip": ["tcp:11434"]}
  ]
  ```

  Kaydetmeden önce panelin **Preview rules** sekmesinden paylaşılan bir kullanıcının yalnızca `11434` portunu gördüğünü kontrol et.

- Tailscale ve Ollama yalnızca makine açık ve uyanıkken erişilebilir.

## Çalıştırma

```bash
pytest                                   # mock modda uçtan uca test
python -m graph.runner "Sorun buraya"    # terminalden, adımlarıyla
streamlit run app/streamlit_app.py       # arayüz
python -m eval.run_eval                  # test seti
python -m eval.score_coverage template   # kapsam puanı şablonu (reports/coverage_scores.json)
python -m eval.score_coverage summarize  # doldurulmuş puanları özetler
python -m eval.compare_runs reports/a reports/b  # farklı ayarların sonuç tablosu
```

## Değerlendirme

`eval/questions.json` 13 soruluk sabit test setidir: 10'u araştırma kapsamında, 3'ü kapsam dışı (`q11`, `q12`, `q13`). Her soruda `expected_points` vardır; kapsam puanı bu noktalar elle 0–2 ile puanlanır. Puanlama rubriği için [eval/scoring-guide.md](eval/scoring-guide.md) dosyasına bakın.

```bash
python -m eval.run_eval --reports-dir reports/<ad>   # summary.json + q*.md/json üretir
python -m eval.score_coverage template --out reports/<ad>/coverage_scores.json
# coverage_scores.json içindeki score alanlarını 0/1/2 yap
python -m eval.score_coverage summarize --scores reports/<ad>/coverage_scores.json
python -m eval.compare_runs reports/<a> reports/<b> --per-question --metric coverage_score
```

Not: 11 Aralık final-fast sonuçları eski 12 soruluk setle alındı. `q13` sonradan eklendi; `q8` ve `q9` metni de değiştiği için bu soruların yeni sonuçları eskileriyle birebir karşılaştırılamaz.

`reports/` gitignore kapsamındadır; ölçüm çıktılarını commit'leme, issue/PR'a ek olarak paylaş veya ekip onayıyla tracked `eval/results/` aç. Gerçek modda ölçüm ortak Ollama erişimine bağlıdır; durum #46'da takip edilir.

## Demo günü

Bir soru gerçek modda 10–14 dakika sürer. Sunumda soru baştan sona çalıştırılmaz: canlı başlangıçtan sonra aynı sorunun kaydedilmiş çalışması gösterilir. Adım adım akış ve yedekler: [demo-e.md](demo-e.md).

**Bir gün önce**

1. Projeyi iCloud ile eşitlenmeyen bir klasöre klonla (ör. `~/Projects/`). Masaüstü ya da Belgeler eşitleniyorsa macOS dosyaları buluta taşıyabilir ve arayüz geçmiş kayıtlarını okurken takılır.
2. Vitrin sorularını demo makinesinde `SEARCH_CACHE=on` ile bir kez tamamla. Aramalar ve sayfalar `.cache/` altına, çalışma kaydı `logs/` altına yazılır; kayıt **Geçmiş çalışmalar** listesinde görünür.
3. Raporları `.md` ve `.pdf` olarak da sakla: arayüz açılmazsa son yedek bunlardır.
4. Kontroller: `python -m tools.cache stats` ve `python -m tools.fetch_cache stats` (kayıtlar orada mı), `.env`'de `TAVILY_API_KEY` ve `SEMANTIC_SCHOLAR_API_KEY` dolu mu.

**Demo başlamadan 15 dakika önce**

1. Ollama sunucusu açık mı: `python -m llm.doctor`. Ortak sunucu kullanılıyorsa sunucu ve istemci aynı ağda (ya da Tailscale'de) olmalı.
2. `.env`: `LLM_MODE=real`, doğru `OLLAMA_HOST`, `LLM_MAX_PARALLEL` sunucudaki `OLLAMA_NUM_PARALLEL` ile aynı.
3. Modeli ısıt: kısa bir soruyu bir kez çalıştır, ilk yükleme demo sırasında olmasın.
4. `streamlit run app/streamlit_app.py` ile arayüzü aç; geçmiş listesinde vitrin kayıtlarını ve **Raporu ve kaynakları göster** düğmesini dene. Başka yoğun uygulamaları kapat.

**Bir şey ters giderse**

| Belirti | Ne yap |
| --- | --- |
| `llm.doctor` sunucuya ulaşamıyor | Sunucu makinede Ollama açık mı, aynı ağda mısınız; olmuyorsa demo makinesinin kendi Ollama'sına geç (`OLLAMA_HOST=http://localhost:11434`). |
| Arama kaynak bulamıyor ya da akış çok yavaş | Canlı başlangıcı bırak, kaydedilmiş çalışmayı göster (model ve ağ gerekmez). |
| Arayüz açılmıyor | Kaydedilmiş `.pdf` raporu göster. |

`SEARCH_CACHE=offline` demo yedeği olarak güvenilir değildir: Planner aynı soruda farklı alt sorular üretebilir ve önbellekte olmayan aramalar 0 kaynak döner.

## UI ve eval için event API

Akış `graph.runner.stream_research(question)` ile adım adım izlenir; her adım bir `RunEvent` döner
(şema: `graph/events.py`).

| `kind` | Ne zaman | `data` |
| --- | --- | --- |
| `run_started` | Başta, bir kez | `question`, `mode`, `model` |
| `node_finished` | Her node bittiğinde | Node'a özel: alt sorular, kaynaklar, bulgular, Critic kararı… |
| `node_error` | Node hata verip yedek çıktıyla devam ettiğinde | `NodeError` alanları |
| `run_finished` | Sonda, bir kez | `report`, `rounds`, `source_count`, `fact_count`, `error_count`, `llm` (çağrı, token, süre) |

`message` alanı UI'da doğrudan gösterilebilecek Türkçe özettir. Yalnızca sonucu isteyenler
`run_research(question)` kullanır.

## Klasörler ve sahipleri

| Yol | İçerik | Rol |
| --- | --- | --- |
| `config.py`, `llm/`, `graph/` | Ayarlar, Ollama wrapper, state, LangGraph akışı, trace | A |
| `agents/critic.py`, `agents/searcher.py` | Critic ve Searcher ajanları | A |
| `tools/search.py`: `web_search`, `semantic_scholar_search` | Web ve Semantic Scholar araması | A |
| `agents/reader.py`, `tools/fetch.py`, `tools/pdf.py`, `tools/embeddings.py` | Okuma ve bilgi çıkarma | B |
| `tools/search.py`: `arxiv_search`, okunabilirlik filtresi | arXiv araması | B |
| `agents/planner.py`, `agents/writer.py`, `prompts/` | Plan ve rapor | C |
| `app/` | Arayüz ve sunum | E |
| `eval/` | Test seti ve değerlendirme | F |

## Sözleşme kuralları

1. Her ajan `def run(state: ResearchState) -> dict` imzasını kullanır ve yalnızca değiştirdiği alanları döndürür
   (Searcher istisna: `SearchTask` alır).
2. `graph/state.py` 1. hafta sonunda dondurulur; değişiklik için A onayı + PR.
3. Şu an tüm ajanlar **mock**. Herkes kendi ajanını gerçeğiyle değiştirir, diğerlerini beklemez.
4. LLM'e yalnızca `llm/client.py` üzerinden erişilir (`get_llm().structured(...)`).
5. Promptlar `prompts/*.md` dosyalarında tutulur, koda gömülmez.

## Git akışı

- `main` korunur; herkes `rol/<kisa-aciklama>` branch'inde çalışır ve PR açar, A inceler.
- PR'lar `pytest`'ten geçmeli (mock mod, Ollama gerekmez).

### PDF raporu (Rol C → E)

`graph.pdf_export.markdown_to_pdf(markdown: str) -> bytes` raporu A4 PDF'e dönüştürür;
LLM veya ağ bağlantısı gerektirmez. Türkçe metin, başlık, liste, tablo ve HTTP(S)
kaynak bağlantılarını destekler. Kaynakça numaraları atlamalı olsa bile korunur.
Uzak görseller yüklenmez; görsel yerine alternatif metin gösterilir.

Streamlit entegrasyonu (Rol E):

```python
from graph.pdf_export import markdown_to_pdf

st.download_button(
    "Raporu indir (.pdf)",
    data=markdown_to_pdf(report.markdown),
    file_name="rapor.pdf",
    mime="application/pdf",
)
```

Güncel bağımlılıkları `uv pip install -e ".[dev,reader,search]"` ile kurun.
