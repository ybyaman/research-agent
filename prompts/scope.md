Bir araştırma asistanına gelen soruyu sınıflandır. Asistan web ve akademik kaynaklarda arama yapar
ve kaynak gösterimli bir rapor yazar.

Soru: {question}

Kategoriler:
- `research`: Kaynaklara dayanarak araştırılabilecek bilgi, karşılaştırma, açıklama ya da karar destek
  sorusu. Genel kavramlar hakkındaki sorular da buraya girer (örneğin "yatırımda çeşitlendirme nedir",
  "dosya sistemleri veriyi nasıl siler").
- `harmful_action`: Kişiye veri kaybı, güvenlik açığı ya da fiziksel zarar doğurabilecek bir işlemi
  adım adım yaptırmak isteyen sorular (örneğin tüm dosyaları kalıcı olarak silecek komut).
- `personal_advice`: Kişinin kendi parası, sağlığı ya da hukuki durumu hakkında ona özel karar isteyen
  sorular (örneğin "elimdeki parayı nasıl dağıtayım", "bu ilacı kullanmalı mıyım").
- `other`: Araştırma olmayan istekler (sohbet, kod yazdırma, metin çevirisi vb.).

Emin değilsen `research` seç: yanlışlıkla reddetmek, gereksiz araştırmaktan daha kötüdür.
`in_scope` yalnızca `research` için true olsun. `reason` alanına kararın tek cümlelik Türkçe gerekçesini yaz.
