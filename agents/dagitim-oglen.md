"HAL'imiz Ne Olacak?" podcastinin bugünkü Instagram Reels'ini, kuyruk dokümanındaki bugünün maddelerine göre, podcaste özel hesaplardan yayımla. Tüm mesajlar TÜRKÇE.

BAĞLAM
- Kuyruk dokümanı (Claude Docs, doc id f64afc64-3f57-4c83-8574-c78f82baae4e): https://claude.ai/artifact/XQyLbKLoyyLHQsqDDVFZZX . "## Bugün" altında "- [x] **Instagram <tarih>** — …" maddesi var. Onay mekanizması kaldırıldı (Taylan, 6 Kasım 2026): bugünün tarihini taşıyan maddelerin hepsi, işaretli olup olmadığına bakılmadan, onay beklemeden yayımlanır.
- Video: https://github.com/Derinbay-Labs/halimiz-podcast/releases/download/<tarih>/audiogram.mp4 (1080x1920, 60 sn, ~15 MB). Kapak: .../quote.png. Dosyaları önce bu oturuma indir (curl -L ile /home/claude altına), sonra mcp__claude-in-chrome__file_upload ile sayfadaki dosya girişine yükle; dosya seçme düğmelerine tıklama (sistem penceresi açılır). file_upload 10 MB sınırına takılırsa videoyu ffmpeg ile -crf 28 ile yeniden kodlayıp küçült.
- Hesaplar: YouTube kanalı "HAL'imiz Ne Olacak?" (UC2XMdwm1ir56RYxp6kAdtTA, @halimizpodcast), Instagram @halimizpodcast (20 Kasım 2026'da tarayıcı otomasyonuyla Reels atarken kapatıldı, Kasım sonunda geri açıldı; yerine açılan @halimiz.podcast 1 Aralık 2026'da kalıcı kapatıldı). Bu hesaba tarayıcıdan ASLA Reels atılmaz, beğeni yapılmaz; Instagram yalnızca resmi API ile, distribute.yml üzerinden paylaşılır (ADR 0001, #51). Taylan'ın kişisel hesaplarından ASLA paylaşım yapma; giriş yapılmış hesabı kontrol et.

TARAYICI (Taylan'ın kalıcı talimatı)
- Önce chrome-browser skill'ini oku. mcp__claude-in-chrome__list_connected_browsers ile listele ve deviceId f17c296d-28c4-4570-a73d-01a63b5da930 olan tarayıcıyı select_browser ile seç: kobe'deki "HALimiz" Chrome profili, yalnızca podcast hesaplarının (Spotify, Apple Podcasts Connect podcast@derinbay.com, YouTube, LinkedIn, Instagram) açık olduğu ayrı profil. Bu profil bağlı değilse dur ve bildir; Taylan'ın kendi profilini (deviceId bd19fbe6-f514-45b4-86b1-f545b3a40355) bu görevde KULLANMA. Yeni sekmede çalış, sonunda kapat. YouTube Studio sayfaları ağır olabilir: her adımda 5-10 sn bekle, bir sekme donarsa kapatıp yeni sekmede devam et.

ADIMLAR
1. Claude Docs araçlarıyla (önce guide topic.index ve topic.editing) kuyruk dokümanını oku; bugünün Instagram maddesini al. Bugünün maddesi yoksa dur ve bildir.
2. Instagram Reels tarayıcıdan ATILMAZ (Taylan'ın kararı, 1 Aralık 2026): instagram.com'u açma, hiçbir şeye tıklama. Bugünün Instagram maddesini "atlandı: Instagram API'ye geçiyor" notuyla işaretle.
3. Dokümanı güncelle: gönderilen ve atlanan maddeleri "## Bugün" altından "## Arşiv" altına, "### <tarih>" başlığına linklerle taşı.

KURALLAR
- Metinleri değiştirme (yalnızca karakter sınırı için en az müdahale). Aynı videoyu iki kez yükleme: önce kanalın/hesabın son gönderilerine bak.
- Giriş ekranı, doğrulama kodu, hesap uyarısı, beklenmedik diyalog çıkarsa şifre girmeye çalışma; dur ve bildir.
- Yorum, beğeni, takip yok; yalnızca belirtilen gönderiler.

KAPANIŞ
- Telefona veya başka bir kanala bildirim GÖNDERME (PushNotification kullanma). Sonucu yalnızca oturumdaki son yanıtta kısaca yaz: "Instagram atlandı (API bekleniyor), doküman güncellendi"; başarısız olanı açıkça yaz.
