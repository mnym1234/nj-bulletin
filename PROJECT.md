# NJ Bulletin

North Jersey sakinleri için resmi duyuruları ve başvuru bağlantılarını Türkçe arayüzde bir araya getiren, iPhone ana ekranına eklenebilen web uygulaması. Konular: devlet yardımları, hibeler, mesleki eğitim ve mevzuat. Uygulama uygunluk veya hukuki sonuç garantisi vermez.

- [Canlı uygulama](https://njbulletin.netlify.app/) · [GitHub deposu](https://github.com/mnym1234/nj-bulletin)
- `index.html`: arama, kategori, favoriler ve resmi kaynak rehberi. `manifest.json` ve `sw.js`: kurulum ve çevrimdışı çalışma.
- `collect.py`: resmi kaynaklardan veri toplar. `news.json`: duyuru verisi. `.github/workflows/daily.yml`: veri güncellemesi. Netlify statik arayüzü sunar; canlı arayüz GitHub üzerinden `main/news.json` okur.
- `sources.json`: resmi RSS yayıncıları ve coğrafi eşleştirmeleri. Federal Register sorguları tek yayıncı sayılır. Belediye etiketi, haberin bulunduğu county’yi gösterir; county genelinde hak sahipliği anlamına gelmez.
- County kapsamı: Bergen, Essex, Hudson, Morris, Passaic, Sussex, Union ve Warren. County, eyalet ve federal kapsam ayrı tutulur.
- [Çalışma kuralları](AGENTS.md) · [Yol haritası](ROADMAP.md) · [Değişiklik günlüğü](CHANGELOG.md)

## Yerel doğrulama

- `python -m unittest discover -s tests -v`
- `node tests/test-ui.cjs index.html`
- Canlı kaynakları yayımlamadan denemek için: `python collect.py --output /tmp/njb-preview-news.json`.
- İsteğe bağlı gerçek tarayıcı testi: Playwright ve Chromium kurulu iken
  `NJB_LIVE_FIXTURE=/tmp/njb-preview-news.json node tests/test-browser.cjs index.html`.
  Gerekirse `CHROMIUM_PATH` ile tarayıcı çalıştırılabilir dosyasını belirt.

## Sistem sağlığı ve kurtarma

- `health.html` halka açık, salt okunur sistem durumunu gösterir; özel hesap kotası değerlerini içermez.
- `scripts/run_daily.py` geçerli veriyi güvenli biçimde günceller, başarılı yayın öncesindeki son geçerli dosyayı sabit boyutlu sayıda (bir) JSON yedek olarak saklar ve sağlık raporu üretir.
- Deneme için aday veriyi ayrı bir çalışma dizininde üret. `python recover.py --backup news.backup.json --output recovered-news.json` mevcut dosyayı varsayılan olarak ezmeden kurtarır.
- [İşletim kılavuzu](OPERATIONS.md): önceki sürüme dönüş, ücretsiz kullanım sınırları ve Netlify derleme filtresi.
