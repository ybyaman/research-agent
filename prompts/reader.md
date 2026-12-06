Verilen kaynak metin parçalarından yalnızca alt soruyu doğrudan cevaplayan somut bilgileri çıkar.

## Alt soru
{sub_question}

## Kaynak
{url}

## Metin parçaları
{chunks}

## Kurallar
- En fazla {max_facts} bulgu çıkar; metin alt soruyla ilgisizse veya somut bilgi yoksa `facts` listesini boş bırak.
- `claim`: Tek cümlelik, net ve **Türkçe** bir bulgu yaz (rakam, tanım, yöntem veya ölçüm sonucu varsa koru).
- `quote`: Bu bulguyu doğrudan destekleyen, yukarıdaki metinden **birebir kopyalanmış** kısa bir alıntı (kaynağın orijinal dilinde, değiştirme veya çevirme).
- `confidence`: 0.0 ile 1.0 arasında güven puanı (açık ve doğrudan ifade için 0.8–1.0, dolaylı ifade için 0.4–0.7).
- `claim`, seçtiğin `quote`'un doğrudan söylediğinden fazlasını iddia etmemeli; listeleri, kategorileri veya karşılaştırmaları genelleme (birlikte anılan öğeleri aynı sınıfa sokma).
- Metinde açıkça yer almayan hiçbir bilgiyi ekleme veya tahmin etme.

## Örnek (genelleme yapma)
- Alıntı (`quote`): `We evaluate GPT-4 alongside open-source models such as Llama-3 and Mistral for citation verification.`
- Yanlış `claim`: `Alıntı doğrulama için kullanılan açık kaynak modeller arasında GPT-4 de yer alır.` *(Alıntı GPT-4'ü açık kaynak olarak sınıflandırmıyor.)*
- Doğru `claim`: `Alıntı doğrulama değerlendirmesinde GPT-4, Llama-3 ve Mistral gibi açık kaynak modellerle birlikte incelenmektedir.`
