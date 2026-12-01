"HAL'imiz Ne Olacak?" podcastinin bugünkü LinkedIn ve X gönderilerini, kuyruk dokümanındaki bugünün maddelerine göre, podcaste özel hesaplardan yayımla. Tüm mesajlar TÜRKÇE.

BAĞLAM
- Kuyruk dokümanı (Claude Docs, doc id f64afc64-3f57-4c83-8574-c78f82baae4e): https://claude.ai/artifact/XQyLbKLoyyLHQsqDDVFZZX . "## Bugün" altında "- [x] **LinkedIn <tarih>** — …", "- [x] **X thread <tarih>** — …", "- [x] **X akşam <tarih>** — …" maddeleri var. Onay mekanizması kaldırıldı (Taylan, 6 Kasım 2026): bugünün tarihini taşıyan maddelerin hepsi, işaretli olup olmadığına bakılmadan, onay beklemeden yayımlanır.
- Hesaplar: LinkedIn'de "HAL'imiz Ne Olacak?" sayfası (linkedin.com/company/halimizpodcast; sayfa olarak gönder, kişisel profil olarak DEĞİL), X'te @halimizpodcast. Taylan'ın kişisel hesaplarından ASLA paylaşım yapma; X'te giriş yapılmış hesabı kontrol et (sol altta kullanıcı adı @halimizpodcast olmalı), değilse veya hesap yoksa X'i atla ve bildir.
- Görsel: https://github.com/Derinbay-Labs/halimiz-podcast/releases/download/<tarih>/quote.png (LinkedIn gönderisine ve X thread'inin ilk gönderisine eklenir). Dosyayı önce bu oturuma indir (curl -L ile /home/claude altına), sonra mcp__claude-in-chrome__file_upload ile sayfadaki dosya girişine yükle; dosya seçme düğmesine tıklama (sistem penceresi açılır). Yükleme olmazsa görselsiz gönder ve bildir.

TARAYICI (Taylan'ın kalıcı talimatı, 25 Kasım 2026'da güncellendi)
- Önce chrome-browser skill'ini oku. mcp__claude-in-chrome__list_connected_browsers ile listele ve deviceId f17c296d-28c4-4570-a73d-01a63b5da930 olan tarayıcıyı select_browser ile seç: kobe'deki "HALimiz" Chrome profili; x.com'da @halimizpodcast hesabı bu profilde açık, LinkedIn ve diğer podcast hesapları da burada. Bu profil bağlı değilse dur ve bildir; Taylan'ın kendi profilini (deviceId bd19fbe6-f514-45b4-86b1-f545b3a40355, X'te @taylanderinbay açık) bu görevde KULLANMA. Taylan'ın açık sekmelerine dokunma, yeni sekmede çalış, sonunda kapat.
- LinkedIn bu profilde giriş yapılmış değilse (giriş ekranı çıkarsa) şifre girmeye çalışma; LinkedIn'i atla ve bildir.

ADIMLAR
1. Claude Docs araçlarıyla (önce guide topic.index ve topic.editing) kuyruk dokümanını oku, bugünün LinkedIn ve X maddelerini al. Bugünün maddesi yoksa dur ve "bugün gönderi yok" diye bildir.
2. LinkedIn: https://www.linkedin.com/company/145420215/admin/page-posts/published/ adresine git (önce son gönderilere bak, aynı metin bugün atılmışsa atla), "Start a post" ile metni yaz (satır sonları için type eylemindeki \n yeterli). Metindeki linkler otomatik bir önizleme kartı ekler; kart görsel eklemeyi engelliyorsa kartı (x) ile kaldır, sonra medya simgesine tıkla, mcp__claude-in-chrome__find ile file-input'u bul, file_upload ile quote.png'yi yükle, "Next" de, gönder. Gönderi URL'sini Page posts listesindeki data-urn değerinden (urn:li:activity:...) al: https://www.linkedin.com/feed/update/<urn>/ .
3. X: x.com'da @halimizpodcast ile thread'i gönder (x.com/compose/post). İlk gönderiyi yaz, find ile file-input'u bulup quote.png'yi file_upload ile ekle, "+" ile diğer gönderileri zincirle, "Hepsini gönder / Post all". Dikkat: "+" ve araç çubuğu her yeni gönderide aşağı kayar; tıklamadan önce screenshot al, pencerenin dışına tıklarsan pencere kapanıp taslağa dönüşür. Her gönderiyi yazdıktan sonra javascript_tool ile div[data-testid^="tweetTextarea_"][role="textbox"] innerText'ini okuyup metnin bozulmadığını doğrula (bozulduysa kutuyu ctrl+a Delete ile temizleyip yeniden yaz). Gönderdikten sonra x.com/halimizpodcast profilinden ilk gönderinin URL'sini al (zincirdeki en eski gönderi). "X akşam" maddesini X'in zamanlama özelliğiyle bugün 18:00'e (Türkiye saati) zamanla (kutuya yaz, zamanlama simgesi → saat 18, dakika 00 → Confirm → Schedule); önce Drafts > Scheduled'a bakıp aynısı zamanlanmış mı kontrol et. Zamanlama yoksa ya da saat 18:00'i geçmişse dokümanda bırak ve bildir.
4. Dokümanı güncelle: gönderilen maddeleri "## Bugün" altından "## Arşiv" altına, "### <tarih>" başlığıyla ve gönderi linkleriyle taşı (örn. "- LinkedIn: <url>").

KURALLAR
- Metni değiştirme; yalnızca platform karakter sınırına takılırsa en az müdahaleyle kısalt ve bildir.
- Aynı gönderiyi iki kez atma: önce hesabın son gönderilerine bak, aynı metin bugün atılmışsa atla.
- Giriş ekranı çıkarsa şifre girmeye ÇALIŞMA, dur ve bildir. Beklenmedik diyalog, doğrulama kodu isteği, hesap uyarısı çıkarsa dur ve bildir.
- Yorumlara yanıt verme, başka hesapları takip etme, beğeni atma; sadece belirtilen gönderiler. Panel verisine (metrics.json) dokunma.

KAPANIŞ
- Telefona veya başka bir kanala bildirim GÖNDERME (PushNotification kullanma). Sonucu yalnızca oturumdaki son yanıtta kısaca yaz: "LinkedIn ve X gönderileri yayında" + linkler; atlanan veya başarısız olanları açıkça belirt.
