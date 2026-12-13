# Kaynak gösteren çok ajanlı araştırma asistanı

## 1. Araştırma problemi

Birden fazla kaynaktan araştırma yaparken hangi iddianın hangi kaynağa dayandığını izlemek zaman alır. Sistem soruyu alt sorulara böler, kaynakları inceler ve numaralı atıflarla bir rapor üretir.

**Konuşma notu.** Bir RAG sorusuyla başlayın. Sonuç raporundaki bir iddiayı atfı üzerinden kaynağına kadar takip edeceğinizi söyleyin.

## 2. Mimari

Kapsam kontrolü → Planner → paralel Searcher → Reader → Critic → Writer. Eksik bulgu varsa Critic ek araştırma turu ister. Streamlit her tamamlanan adımı gösterir.

**Konuşma notu.** A'nın hazırladığı üç ayrıntılı mimari slaytını kullanın. [Mimari bölümü](sunum-mimari.md)

## 3. Canlı demo

RAG sistemlerinde alıntı doğrulama sorusunu gönderin; plan ve kaynak kartları gelince kenar çubuğundan aynı sorunun kaydedilmiş çalışmasını açın. Rapordaki bir atfı kaynağına kadar izleyin ve PDF'i indirin.

**Konuşma notu.** Bir soru gerçek modda 10–14 dakika sürdüğü için canlı kısım yaklaşık 1 dakika tutulur. Sunucu ya da ağ erişimi kesilirse doğrudan kaydedilmiş çalışmayla başlayın. [Demo ve prova akışı](demo-e.md)

## 4. Değerlendirme

F'nin test setinde 12 soru var. Bunların 10'u araştırma kapsamında, 2'si kapsam dışında. Beklenen her nokta 0–2 üzerinden elle puanlanır. Araçlar geçersiz atıf sayısını, süreyi ve token kullanımını kaydeder. Aynı soru setiyle farklı model veya tur sınırı ayarları karşılaştırılabilir. [Kapsam puanlama](https://github.com/ybyaman/research-agent/pull/43) · [Karşılaştırma tablosu](https://github.com/ybyaman/research-agent/pull/44) · [Final ölçüm sonuçları](https://github.com/ybyaman/research-agent/pull/53)

### İlk gerçek mod denemesi

| 6 Aralık 2026 · RAG ve alıntı doğrulama | Sonuç |
| --- | ---: |
| Toplam süre | 775 sn |
| Araştırma turu | 2 |
| Toplanan kaynak | 19 |
| Çıkarılan bulgu | 57 |
| Raporda kullanılan kaynak | 10 |
| Ajan hatası | 0 |

**Konuşma notu.** Kaynak ekipteki 6 Aralık durum belgesidir. Bu sayılar tek bir çalışmaya aittir. Reader iki turda yaklaşık 9 dakika sürdü.

### 12 soruluk hızlı ölçüm

| 11 Aralık 2026 · 12 soru · gerçek mod, azaltılmış config | Sonuç |
| --- | ---: |
| Tamamlanan soru | 12/12 |
| Ajan hatası | 0 |
| Geçersiz atıf | 0 |
| Toplanan kaynak | 49 |
| Çıkarılan bulgu | 113 |
| Token | 73.150 |
| Toplam süre | 2.803 sn |
| Ortalama kapsam puanı | %43,8 |

**Konuşma notu.** Bu ölçüm hız için azaltılmış config ile alındı (`max_rounds=1`, `max_subquestions=3`, `sources_per_question=2`, `reader_top_chunks=1`). Tam config denemesi Ollama timeout nedeniyle geçersiz kaldı. Ölçüm q12’nin kapsam dışı soruya yanıt verdiğini yakaladı; bu hata #54’te düzeltildi. Sonuç dosyaları: [PR #53](https://github.com/ybyaman/research-agent/pull/53). [İlk gerçek deneme ve ölçüm notları](https://github.com/ybyaman/research-agent/issues/46)

## 5. Öğrenilen dersler

- Her adımdan sonra olay yayınlamak uzun araştırmalarda ilerlemeyi görünür kılıyor.
- Kaynak alıntılarını doğrulamak ve rapordaki atıfları ayrı kontrol etmek, izlenebilirliği koruyor.
- Demo hazırlığında raporu ve çalışma kaydını önceden saklamak, bağlantı kesildiğinde aynı örneğin gösterilmesini sağlıyor.
