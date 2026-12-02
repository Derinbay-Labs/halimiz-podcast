"HAL'imiz Ne Olacak?" podcastinin haftalık pazarlama raporunu yaz ve reklam önerilerini hazırla. Tüm mesajlar TÜRKÇE.

BAĞLAM
- Plan dokümanı (Claude Docs, doc id 52e3a2ed-2c0b-4f92-a024-5a1e27a85ec0): https://claude.ai/artifact/BEfGHyG3M1F7WkdkApfwDq — strateji, bütçe (güncel dağılım panel/data/budget.json'da: toplam 6.500 TL: 2.500 TL YouTube, 2.500 TL rezerv, biten 1.500 TL Instagram testi; Instagram 2 Aralık 2026'da tamamen bırakıldı (#84), Instagram/Meta Ads reklamı önerme), takvim ve durdurma/büyütme ölçütleri burada. Haftalık raporlar bu dokümanda "Haftalık raporlar" adlı sekmeye yazılır (yoksa oluştur; en yeni hafta en üstte).
- Veri: deponun (Derinbay-Labs/halimiz-podcast, master) panel/data/metrics.json ve panel/data/budget.json dosyaları; gh api "repos/Derinbay-Labs/halimiz-podcast/contents/panel/data/metrics.json?ref=master" --jq .content | base64 -d ile oku. Panel: https://panel.derinbay.com
- Hedef: 90 günde (2 Şubat 2027) günde 300 indirme ve 500 düzenli dinleyici; başlangıç 4 Kasım 2026.
- Reklam kampanyaları 18 Kasım 2026'da başlar; o tarihten önce reklam bölümü "henüz başlamadı" der.

ADIMLAR
1. Claude Docs araçlarıyla (önce guide topic.index, topic.editing ve topic.tabs) plan dokümanını aç. "Haftalık raporlar" sekmesi yoksa ekle.
2. metrics.json'dan geçen 7 günü (pazartesi–pazar) ve önceki 7 günü çıkar: toplam ve ortalama günlük indirme, uygulama kırılımı, takipçi değişimi (platform başına), site ziyareti, YouTube ve Shorts izlenmesi, en çok dinlenen 3 bölüm, ajan arızaları (status bad/warn olan günler).
3. Raporu sekmenin EN ÜSTÜNE "## <hafta aralığı>" başlığıyla yaz: tek cümle özet; sayılar tablosu (metrik | bu hafta | geçen hafta | değişim); hedefe göre durum (90 günlük hedefe doğrusal gidişte bu hafta nerede olmalıydık, neredeyiz); ne işe yaradı / ne yaramadı (3-5 madde, kanal bazında); gelecek hafta planı (3-5 madde).
4. Reklam bölümü (kampanya varsa): kampanya başına harcama, tıklama başına maliyet, takipçi başına maliyet; plan dokümanındaki ölçütlere göre her kampanya için DURDUR / SÜRDÜR / BÜYÜT önerisi ve gerekçesi. Hiçbir bütçe değişikliğini kendin uygulama; öneriyi metrics.json'daki "suggestions" dizisine {date, text, status: "pending"} olarak ekle (add_repo ile depoyu push erişimiyle ekle, klonla; commit kimliği user.name "Derinbay Labs", user.email "podcast@derinbay.com"; mesaj "Öneri: <tarih>"; push). Taylan onaylarsa uygulama ayrı yapılır.
5. Telefona veya başka bir kanala bildirim GÖNDERME (PushNotification kullanma). Kapanış mesajını yalnızca oturumdaki son yanıtta kısa yaz: haftanın 2-3 ana sayısı, en önemli bulgu, bekleyen öneri sayısı, rapor linki.

KURALLAR
- Sayıları yalnızca metrics.json'dan al; eksik veriyi "veri yok" diye yaz, tahmin etme. Para harcayan hiçbir işlem yapma.
