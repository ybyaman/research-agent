# Kaynak gösteren çok ajanlı araştırma asistanı

## 1. Araştırma problemi

Birden fazla kaynaktan araştırma yaparken hangi iddianın hangi kaynağa dayandığını izlemek zaman alır. Sistem soruyu alt sorulara böler, kaynakları inceler ve numaralı atıflarla bir rapor üretir.

**Konuşma notu.** Bir RAG sorusuyla başlayın. Sonuç raporundaki bir iddiayı atfı üzerinden kaynağına kadar takip edeceğinizi söyleyin.

## 2. Mimari

Kapsam kontrolü → Planner → paralel Searcher → Reader → Critic → Writer. Eksik bulgu varsa Critic ek araştırma turu ister. Streamlit her tamamlanan adımı gösterir.

**Konuşma notu.** A'nın hazırladığı üç ayrıntılı mimari slaytını kullanın. [Mimari bölümü](sunum-mimari.md)

## 3. Canlı demo

RAG sistemlerinde alıntı doğrulama sorusunu gönderin. Kaynak kartını açın, araştırma turlarını gösterin ve sonuçtan PDF indirin. Ardından Geçmiş çalışmalar bölümünden bir ajan çıktısını ve süresini gösterin.

**Konuşma notu.** Model ve Reader çalışırken bekleme mesajını gösterin. Sunucu ya da ağ erişimi kesilirse önceden kaydedilmiş çalışmaya geçin. [Demo ve prova akışı](demo-e.md)

## 4. İlk gerçek mod denemesi

| 6 Aralık 2026 · RAG ve alıntı doğrulama | Sonuç |
| --- | ---: |
| Toplam süre | 775 sn |
| Araştırma turu | 2 |
| Toplanan kaynak | 19 |
| Çıkarılan bulgu | 57 |
| Raporda kullanılan kaynak | 10 |
| Ajan hatası | 0 |

**Konuşma notu.** Kaynak ekipteki 6 Aralık durum belgesidir. Bu sayılar tek bir çalışmaya aittir. Reader iki turda yaklaşık 9 dakika sürdü. F'nin final değerlendirmesi yayımlandığında 12 soruluk setin kapsam, geçersiz atıf, süre ve token sonuçlarını burada verin.

## 5. Öğrenilen dersler

- Her adımdan sonra olay yayınlamak uzun araştırmalarda ilerlemeyi görünür kılıyor.
- Kaynak alıntılarını doğrulamak ve rapordaki atıfları ayrı kontrol etmek, izlenebilirliği koruyor.
- Demo hazırlığında raporu ve çalışma kaydını önceden saklamak, bağlantı kesildiğinde aynı örneğin gösterilmesini sağlıyor.
