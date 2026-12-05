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
- Metinde açıkça yer almayan hiçbir bilgiyi ekleme veya tahmin etme.
