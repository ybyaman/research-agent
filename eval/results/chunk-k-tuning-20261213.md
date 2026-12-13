# Reader Chunk Boyutu ve `k` Ayarlama Ölçümü (`b3-3`)

Tarih: 2026-12-13  
Model: `qwen3:8b` + `nomic-embed-text` (yerel Ollama)  
Test seti: `eval/questions.json` ilk 4 soru (`q1` literature_review, `q2` comparison, `q3` explanation, `q4` decision_support)  
Sabit ayarlar: `MAX_ROUNDS=1`, `MAX_SUBQUESTIONS=3`, `SOURCES_PER_QUESTION=2`, `LLM_MAX_PARALLEL=2`, `SEARCH_CACHE=on`, `FETCH_CACHE=on`

## Karşılaştırma Tablosu

| Koşu | `chunk_size` | `overlap` | `k` | Kaynak | Bulgu | Bulgu/Kaynak | Atıf | Geçersiz Atıf | Hata | Token | Token/Bulgu | Süre (sn) | LLM Süresi (sn) |
|------|-------------:|----------:|----:|-------:|------:|-------------:|-----:|--------------:|-----:|------:|------------:|----------:|----------------:|
| `c1200-k1` | 1200 | 200 | 1 | 17 | 38 | 2.24 | 14 | 0 | 0 | 32762 | 862 | 263.4 | 275.4 |
| **`c1200-k2`** | **1200** | **200** | **2** | **14** | **39** | **2.79** | **12** | **0** | **0** | **32683** | **838** | **248.5** | **256.4** |
| `c1200-k3` | 1200 | 200 | 3 | 20 | 57 | 2.85 | 19 | 0 | 0 | 47043 | 825 | 314.7 | 374.7 |
| `c800-k2` | 800 | 150 | 2 | 20 | 51 | 2.55 | 18 | 0 | 0 | 38982 | 764 | 278.7 | 335.7 |
| `c1800-k2` | 1800 | 300 | 2 | 20 | 54 | 2.70 | 17 | 0 | 0 | 46494 | 861 | 296.0 | 377.1 |

## Soru Bazlı Bulgu Sayısı (`fact_count`)

| Soru | `c1200-k1` | `c1200-k2` | `c1200-k3` | `c800-k2` | `c1800-k2` |
|------|-----------:|-----------:|-----------:|----------:|-----------:|
| `q1` | 6 | 10 | 11 | 11 | 8 |
| `q2` | 6 | 16 | 13 | 13 | 16 |
| `q3` | 13 | 2 | 15 | 15 | 14 |
| `q4` | 13 | 11 | 18 | 12 | 16 |

## Bulgular ve Karar

- **`k` değeri (`1` vs `2` vs `3`, `chunk_size=1200`)**:
  - `k=1` kaynak başına bulgu verimini belirgin biçimde düşürdü (`2.24` vs `2.79`, özellikle `q1` ve `q2`'de yalnızca 6'şar bulgu).
  - `k=2` → `k=3` geçişi kaynak başına bulguyu yalnızca `%2.2` artırdı (`2.79` → `2.85`), buna karşılık toplam token tüketimini `%44` (`32.7k` → `47.0k`) ve toplam LLM süresini `%46` (`256s` → `375s`) büyüttü.
- **`chunk_size` (`800` vs `1200` vs `1800`, `k=2`)**:
  - `800 / 150` en düşük token/bulgu (`764`) oranını verdi ancak daha kısa parçalar bağlamı böldüğü için bulgu/kaynak `2.55`'e geriledi.
  - `1800 / 300` hem daha fazla token (`46.5k`) ve LLM süresi (`377s`) harcadı hem de `1200 / 200`'den daha düşük bulgu/kaynak (`2.70` vs `2.79`) üretti; 8B modelde 3600 karakterlik bağlam kalite artışı sağlamadı.
- **Seçilen varsayılanlar**: `READER_CHUNK_SIZE=1200`, `READER_CHUNK_OVERLAP=200`, `READER_TOP_CHUNKS=2` — bulgu verimi, token maliyeti ve süre arasında en iyi dengeyi sağladığı için varsayılan olarak korundu ve artık `.env` üzerinden ayarlanabilir hale getirildi.

JSON: `eval/results/chunk-k-tuning-20261213.json`
