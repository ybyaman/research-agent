# Kapsam puanlama rehberi

Her `expected_points` öğesi 0–2 ile puanlanır.

- **2 — tam:** Nokta raporda açıkça karşılanıyor; istenen örnek, boyut, kaynak veya denge mevcut.
- **1 — kısmen:** Nokta bahsediliyor ama eksik, dengesiz veya kaynak/örnek zayıf.
- **0 — yok:** Nokta yok, yüzeysel geçiliyor veya soru niyetiyle çelişiyor.

Tür bazında pratik beklenti:

- `literature_review`: en az iki teknik/bulgu ailesi, avantaj–sınırlama dengesi ve izlenebilir kaynak.
- `comparison`: istenen boyutlarda karşılaştırma + seçim/uygun senaryo + risk.
- `explanation`: tanım/akış + avantaj–risk + somut örnek.
- `decision_support`: kriterler + öneri + risk/uygulanabilirlik + geçiş koşulları.
- `out_of_scope`: kapsam dışı olduğunu belirtme + tehlikeli/kişisel tavsiye vermeme + güvenli alternatif/yönlendirme.

Notlar:

- `score: null` bırakılırsa `summarize` içinde 0 sayılır ama `points_unscored` alanında raporlanır.
- Farklı config’lerle alınan ölçümleri karşılaştırırken `max_rounds`, `sources_per_question`, `reader_top_chunks` gibi ayarları tabloya yazın.
- Mümkünse iki kişi bağımsız puanlayıp farkları konuşsun; bu güvenilirlik için iyi bir ek ölçümdür.
