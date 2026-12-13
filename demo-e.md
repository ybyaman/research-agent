# Demo ve prova akışı

## Vitrin soruları

F, [değerlendirme setinden](eval/questions.json) seçilen q1'i canlı demo, q3 ve q10'u yedek soru olarak teyit etti. [F'nin teyidi](https://github.com/ybyaman/research-agent/issues/46#issuecomment-7522662182)

| Soru | Gösterilecek özellik |
| --- | --- |
| q1 · RAG sistemlerinde alıntı doğrulama ve halüsinasyon azaltma teknikleri | Kaynak kartları, bulgular ve atıflı PDF |
| q3 · Çok ajanlı sistemlerde orkestratör-worker mimarisi | Paralel aramalar ve ajan adımlarının izlenmesi |
| q10 · GraphRAG ile standart dense retrieval karşılaştırması | Birden fazla ölçüte göre araştırma ve kaynaklı karşılaştırma |

Canlı demoda q1'i kullanın. Diğer iki soru alternatif olarak hazır dursun. Tutarlı sonuç ve önbellek eşleşmesi için soruyu JSON'daki tam haliyle girin.

## Demo akışı

Sunum yaklaşık 10 dakika, demoya ayrılan süre 2–3 dakika. Bir soru gerçek modda 10–14 dakika sürdüğü için soru baştan sona canlı çalıştırılmaz: canlı başlangıç gösterilir, ardından aynı sorunun önceden kaydedilmiş çalışmasına geçilir.

1. **Canlı başlangıç (~1 dk):** q1'i JSON'daki tam hâliyle yazıp **Araştır**'a basın. Kapsam kontrolü yaklaşık 10 saniyede, Planner'ın alt soruları ve Searcher'ların kaynak kartları yaklaşık 50 saniyede gelir. Kartlar gelince durun.
2. **Kaydedilmiş çalışma (~1 dk):** Kenar çubuğundaki **Çalışma kaydı** listesinden q1'in kaydını seçip **Raporu ve kaynakları göster**'e basın. Ana alanda soru, kaynak listesi ve rapor açılır. Bu adım canlı çalışmayı durdurur; bu beklenen davranıştır.
3. **Atıf takibi ve PDF (~1 dk):** Rapordaki bir `[n]` atfını kaynaklar listesinde gösterin, **Kaynağı aç** ile sayfayı açın, **Raporu indir (.pdf)** ile PDF'i indirin.

Canlı başlangıç kesildiği için geçmiş listesine raporu olmayan yarım bir kayıt eklenir. Seçilirse "rapor yok" mesajı görünür; sunumdan sonra `logs/` altından silinebilir.

## Hazırlık

- Proje klasörü iCloud ile eşitlenen bir yerde (Masaüstü, Belgeler) olmamalı. macOS bu klasörlerdeki dosyaları buluta taşıyabilir; geçmiş çalışmalar listesi her kaydı okuduğu için arayüz açılırken takılır. Projeyi örneğin `~/Projects/` altına klonlayın.
- Vitrin sorularını demo makinesinde gerçek modda bir kez tamamlayın. Kayıtlar `logs/<run_id>.jsonl` olarak kalır ve **Geçmiş çalışmalar** listesinde soru metniyle görünür. Gösterilecek kayıtlar dışındaki eski kayıtları başka bir klasöre taşıyarak listeyi sade tutun.
- Her vitrin sorusunun raporunu `.md` ve `.pdf` olarak da saklayın (ör. `reports/demo/`). Arayüz hiç açılmazsa son yedek bu dosyalardır.

## Yedekler

| Durum | Ne yapılır |
| --- | --- |
| Model sunucusuna ya da internete ulaşılamıyor | Canlı başlangıcı atlayıp doğrudan 2. adımdan başlayın; kaydedilmiş çalışma ağ ve model gerektirmez. |
| Arayüz açılmıyor | `reports/demo/q1.pdf` dosyasını açıp raporu ve kaynakçayı oradan gösterin. |

Çevrimdışı gerçek mod (`SEARCH_CACHE=offline`) demo yedeği olarak önerilmez. Planner her çalıştırmada aynı alt soruları üretmeyebilir; önbellekte olmayan aramalar 0 kaynak döner ve rapor zayıflar. 13 Aralık denemesinde q1 bu yüzden 2. tura girip 5 kaynakla bitti.

## Ekip provası

- **A:** Demo makinesini ve modelleri `python -m llm.doctor` ile doğrular, arayüzü açar ve geçmiş listesinde vitrin kayıtlarının göründüğünü kontrol eder.
- **E:** Yukarıdaki üç adımlık demoyu sunar, süreyi 3 dakikanın altında tutar.
- **F:** Değerlendirme sonuçlarını açıklar.
- **Kabul ölçütü:** Canlı başlangıçta kaynak kartları gelir, kaydedilmiş çalışmada rapor ve kaynaklar açılır, PDF indirilir; tüm sunum 10 dakikayı geçmez. Prova tarihi, katılanlar, aksaklıklar ve sorumluları görüşme sonunda kaydedilir.
