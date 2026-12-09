# Demo ve prova akışı

## Vitrin soruları

F, [değerlendirme setinden](eval/questions.json) seçilen q1'i canlı demo, q3 ve q10'u yedek soru olarak teyit etti. [F'nin teyidi](https://github.com/ybyaman/research-agent/issues/46#issuecomment-7522662182)

| Soru | Gösterilecek özellik |
| --- | --- |
| q1 · RAG sistemlerinde alıntı doğrulama ve halüsinasyon azaltma teknikleri | Kaynak kartları, bulgular ve atıflı PDF |
| q3 · Çok ajanlı sistemlerde orkestratör-worker mimarisi | Paralel aramalar ve ajan adımlarının izlenmesi |
| q10 · GraphRAG ile standart dense retrieval karşılaştırması | Birden fazla ölçüte göre araştırma ve kaynaklı karşılaştırma |

Canlı demoda q1'i kullanın. Diğer iki soru alternatif olarak hazır dursun. Tutarlı sonuç ve önbellek eşleşmesi için soruyu JSON'daki tam haliyle girin.

## Çevrimdışı yedek

1. Bağlantı varken demo makinesinde q1'i gerçek modda tamamlayın. Markdown ve PDF raporlarını indirin. Geçmiş çalışmalar listesinden q1'i soru metniyle bulun ve karşılık gelen `logs/<run_id>.jsonl` dosyasını raporlarla birlikte saklayın. Eski kayıtlar çalışma kimliğiyle listelenir.
2. Kaydı başka makineye taşımak için JSONL dosyasını o makinenin `LOG_DIR` klasörüne kopyalayın. Streamlit'te **Geçmiş çalışmalar** bölümünden kaydı seçin, ajan adımlarını sırayla açın ve kaydedilmiş PDF'i gösterin. Bu gösterim sırasında yeni araştırma başlatmak gerekmez.
3. Gerçek kayıt hazır değilse uygulamayı `LLM_MODE=mock` ve `SEARCH_CACHE=offline` ile açın. q1'i çalıştırıp akışı ve indirme düğmelerini gösterin. Örnek çıktının mock modda üretildiğini belirtin.

`SEARCH_CACHE=offline` yalnızca arama önbelleğini kullanır. Bağlantısız gerçek mod denemesi için Reader'ın sayfa önbelleğinin de doldurulması gerekir. Kayıt ve rapor üzerinden gösterim bu bileşenlere ihtiyaç duymaz.

## Ekip provası

- **A:** Demo makinesini ve modelleri `python -m llm.doctor` ile doğrular. q1 gerçek akışını başlatır.
- **E:** Bekleme mesajını, kaynak kartlarını, geçmiş çalışmaları ve PDF indirmeyi gösterir. Canlı akış kesilirse kaydedilmiş gösterime geçer.
- **F:** Final değerlendirme sonuçlarını açıklar.
- **Kabul ölçütü:** Gerçek akışta rapor oluşur, PDF açılır, internet bağlantısı olmadan kayıt ve rapor gösterilebilir. Prova tarihi, katılanlar, herhangi bir aksaklık ve sorumlusu görüşme sonunda kaydedilir.
