# Sunum: mimari bölümü

Sunum iskeletindeki 2. bölümün (Mimari) içeriği. Üç slayt olarak düşünüldü; her slaytın altında konuşma notu var.

## Slayt 2.1 — Akış

```mermaid
flowchart LR
    Q([Soru]) --> P[Planner]
    P -->|her alt soru için| S1[Searcher]
    P --> S2[Searcher]
    P --> S3[Searcher]
    S1 & S2 & S3 --> R[Reader]
    R --> C{Critic}
    C -->|eksik var, tur < MAX_ROUNDS| P
    C -->|yeterli| W[Writer]
    W --> Rap([Kaynak gösterimli rapor])
```

| Ajan | Girdi | Çıktı |
| --- | --- | --- |
| Planner | Soru, 2. turda Critic'in eksikleri | Alt sorular: Türkçe metin + İngilizce arama sorgusu |
| Searcher | Tek bir alt soru | Kaynaklar: 2 web + 2 akademik (Semantic Scholar, arXiv) |
| Reader | Kaynaklar | Bulgular: Türkçe iddia + kaynaktan birebir alıntı |
| Critic | Alt sorular ve bulgular | "Yeterli" ya da eksik konular listesi |
| Writer | Bulgular | Numaralı atıflı Markdown rapor |

Konuşma notu: Her alt soru için ayrı bir Searcher paralel çalışır. Critic eksik bulursa Planner yalnızca o eksiklere odaklanan yeni bir tur açar; tur sayısı `MAX_ROUNDS` (varsayılan 2) ile sınırlı, döngü sonsuza gitmez.

## Slayt 2.2 — Ajanlar arası sözleşme

- **Ortak state (`graph/state.py`):** Ajanlar birbirini çağırmaz; her biri `run(state) -> dict` imzasıyla yalnızca değiştirdiği alanları döndürür. Şema Pydantic modelleri (`SubQuestion`, `Source`, `Fact`, `Critique`, `Report`), birleştirme kuralları reducer'lar.
- **Tekrarsız kaynak:** Paralel Searcher'lar aynı adresi bulursa reducer URL'yi normalize edip (izleme parametreleri, sıra) tek kayıt tutar.
- **Yapılandırılmış LLM çıktısı:** Modele tek erişim `llm/client.py`; her çağrı bir Pydantic şemasına göre JSON döner, şemaya uymazsa yeniden denenir.
- **Dil stratejisi:** Kullanıcıya görünen her şey Türkçe (alt soru, iddia, rapor). Akademik dizinler İngilizce olduğu için aramada İngilizce sorgu (`query_en`) kullanılır; alıntılar doğrulanabilsin diye kaynağın dilinde kalır.

Konuşma notu: Sözleşme sayesinde beş kişi kendi ajanını diğerlerini beklemeden mock modda geliştirdi ve test etti; gerçek ajanlar aynı imzayla yerine takıldı.

## Slayt 2.3 — Dayanıklılık ve hız

- **Lokal model:** Ollama (`qwen3:8b`, embedding için `nomic-embed-text`). İstemci eşzamanlı istekleri sınırlar (`LLM_MAX_PARALLEL`), geçici hatalarda yeniden dener.
- **Hata toleransı:** Her node bir korumayla sarılı. Bir ajan hata verirse güvenli bir varsayılanla devam edilir (örneğin Searcher boş liste döner) ve hata state'teki `errors` alanına yazılır; araştırma durmaz, arayüz uyarı gösterir.
- **Arama yedekleri:** Tavily → DuckDuckGo → Bing. Semantic Scholar'da 429'da üstel bekleme; arXiv ve Semantic Scholar için süreç genelinde hız sınırı.
- **Önbellek:** Arama sonuçları SQLite'ta tutulur. `SEARCH_CACHE=offline` ile demo internet olmadan aynı sonuçlarla çalışır.
- **Gözlemlenebilirlik:** Akış `RunEvent` olayları yayar (`run_started`, `node_finished`, `node_error`, `run_finished`). Arayüz ve değerlendirme betiği aynı olayları okur; her çalışma `logs/` altına kaydedilir.

Konuşma notu: Demo ağ ya da model hatasına karşı korumalı. Önbellekli modda dış servis olmadan aynı demo tekrar oynatılabilir.
