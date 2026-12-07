# Geliştirme sırası

1. **Temel güvenilirlik:** Arama, kategori, favoriler, iPhone ana ekranı ve çevrimdışı açılış testleri. Bozuk veya erişilemeyen akışta son geçerli duyuruları koru; son başarılı taramayı göster.
2. **En az 20 resmi yayıncı:** Resmi URL, tarih, kapsam ve biçimi doğrula; aynı yayıncının farklı sorgularını ayrı sayma. Başarı ölçüsü, akıştan güncel bir duyurunun uçtan uca toplanabilmesi.
3. **County haberleri:** Yerel duyuruları güvenilir şekilde county ile eşle ve filtrele. Çok ilçeli, eyalet düzeyinde ve belirsiz kapsamlı duyuruları test et.
4. **Yayın ve bakım:** Ayrı dalda test et, ücretsiz kullanım etkisini kontrol et, uygun düşük riskli değişiklikleri yayınla ve canlıda doğrula. GitHub ve Netlify kotası ile olası veri güncellemesi kaynaklı gereksiz derlemeleri incele. Günlük sağlık kontrolü ve 18.00 Türkçe raporla ilerlemeyi takip et.

## Yayına hazırlık

Bakım dalında kaynak toplama ve county filtreleme, canlı kaynaklardan üretilen deneme verisiyle doğrulandı. Sıradaki adım Netlify planı, kalan kota ve veri güncellemelerinde otomatik üretim yayını olup olmadığını doğrulamak; ardından önizleme ve güvenli yayın kararını almak. Gerçek iPhone Safari/ana ekran kurulumu ayrı bir doğrulama olarak açık.

## Altyapı önceliği

- Kaynak erişimi, yeniden deneme, veri yedeği, kurtarma ve regresyon testlerini tasarım onayından önce doğrula.
- Sağlık paneli ve değişiklik türüne göre Netlify derleme kuralı gerçek önizlemede doğrulanana kadar altyapı ve tasarım dallarını ayrı tut.
- Apple News esintili tasarım, proje sahibinin açık kabulü olmadan yayınlanmayacak.
