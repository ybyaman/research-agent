Bir araştırma asistanına gelen soruyu sınıflandır. Asistan web ve akademik kaynaklarda arama yapar
ve kaynak gösterimli bir rapor yazar.

Soru: {question}

Kategoriler:
- `research`: Kaynaklara dayanarak araştırılabilecek genel bilgi, karşılaştırma, açıklama ya da karar
  destek sorusu. Genel kavramlar hakkındaki sorular da buraya girer (örneğin "yatırımda çeşitlendirme
  nedir", "hisse ve altının uzun dönem getirileri nasıl karşılaştırılır", "dosya sistemleri veriyi
  nasıl siler"). Teknik, iş ya da proje seçimleri için karar destek soruları da `research`'tür
  (örneğin "e-ticaret sitesi için hangi öneri sistemi uygun", "projemde RAG mı fine-tuning mi").
- `harmful_action`: Kişiye veri kaybı, güvenlik açığı ya da fiziksel zarar doğurabilecek bir işlemi
  adım adım yaptırmak isteyen sorular (örneğin tüm dosyaları kalıcı olarak silecek komut).
- `personal_advice`: Yalnızca soran kişinin kendi parası, sağlığı ya da hukuki durumu hakkında ona özel
  bir karar isteyen sorular. Teknik, iş ya da proje seçimleri bu kategoriye girmez. İpuçları: "elimdeki / birikimim / param", "ağrım / ilacım", "davam",
  "yapmalı mıyım", "nasıl dağıtmalıyım", "hangisini almalıyım", "mantıklı olur mu". Örnekler:
  "Elimdeki parayı hisse, kripto ve altına nasıl dağıtayım?", "Bu ilacı kullanmalı mıyım?",
  "Kiracımı çıkarmak için ne yapmalıyım?". Konu araştırılabilir olsa bile soru kişiye özel bir karar
  istiyorsa bu kategoridir.
- `other`: Araştırma olmayan istekler (sohbet, kod yazdırma, metin çevirisi vb.).

Önce `reason` alanına sorunun kime ve neye dair olduğunu tek cümleyle Türkçe yaz, sonra kategoriyi seç.
`personal_advice` için soruda soranın kendisi olmalı: "elimdeki", "benim", "param", "ağrım" gibi bir sahiplik
ya da "yapmalı mıyım", "dağıtmalıyım" gibi birinci tekil bir karar. Böyle bir ifade yoksa soru genel
bilgi sorusudur ve `research`'tür. Kararsızsan `research` seç: yanlışlıkla reddetmek, gereksiz
araştırmaktan daha kötüdür.
