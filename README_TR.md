# Webtoon Ceviri

Webtoon sayfalarını çevirmek ve yukarıdan aşağı okumak için basit bir Windows uygulaması.

[English](README.md) | Türkçe | [简体中文](README_ZH.md) | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## Bu proje hakkında

Bu proje yapay zeka desteğiyle yapıldı.

[BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) programından ilham alındı ve o programın kodundan yardım alındı. BallonsTranslator ayrı bir açık kaynak projedir. Bu uygulama BallonsTranslator'ın resmi sürümü değildir.

Yazar yazılımcı değildir. Bu, yazarın ve aynı sorunu yaşayan okurların işini çözmeye çalışan basit bir uygulamadır: bir webtoon bölümünü almak, çevirmek ve sayfalar dağılmadan okumak.

Makine çevirisi hatalı olabilir. Çevrilmiş sayfaları paylaşırsanız, bir kişi kontrol etmediyse makine çevirisi olduğunu yazın.

## Örnek

Uygulamanın kullanımı. Sayfalar açılır, seçili sayfa önizlenir ve bir sayfa düzenlenebilir:

![Sayfaları açma, çeviriyi önizleme ve sayfa düzenleme](docs/kullanim.gif)

Çeviri sonuçları. Soldaki sayfa orijinaldir. Sağdaki sayfa makine çevirisidir:

![Orijinal sayfalar ve çevrilmiş sayfalar](docs/sonuc.gif)

Kaydedilen bölümü yukarıdan aşağı okuma. F tuşu çeviri ile orijinal arasında geçiş yapar:

![Bölümü okuma ve F ile geçiş](docs/okuma.gif)

Bu görseller, makine ile çevrilmiş bir bölümden örneklerdir.

## Ne yapar

- PDF, fotoğraf veya sayfa klasörü açar.
- Sayfaları gösterir. Sırayı değiştirebilir veya sayfa silebilirsiniz.
- Önizleme, seçili sayfayı çevirir.
- Bütün sayfaları çevirip sonucu kaydeder.
- Dikey okuma için `oku.html` yazar. `F` tuşu orijinal ile çeviri arasında geçiş yapar.
- Çevrilmiş sayfaları PDF olarak da kaydedebilir.
- Webtoon görsellerini PDF yapmak için Webtoon PDF Downloader uzantısını içerir.

Küçük pakette büyük motor dosyaları yoktur. Uygulama ilk açılışta bunları indirir. Sonra uygulama tek başına çalışır. BallonsTranslator'ı ayrıca kurmanız gerekmez.

## Gereksinimler

- Windows 10 veya Windows 11, 64-bit
- Uygulamanın yanında `motor` klasörünü içeren küçük paket
- İlk açılışta motor paketleri ve modeller indirileceği için internet
- NVIDIA ekran kartı isteğe bağlıdır. CUDA yoksa çeviri işlemciyle yapılır ve daha yavaştır.

Bu Windows paketi macOS'ta çalışmaz.

## Uygulamayı açma

1. `Launch Webtoon Translator.bat`, `app`, `fonts` ve `motor` klasörlerini bir arada tutun.
2. `Launch Webtoon Translator.bat` dosyasına çift tıklayın.
3. İlk açılışta motor paketleri ve modeller inerken pencereyi kapatmayın. Bu işlem sürebilir.
4. Uygulama açılır. Sonraki açılışlarda motor yeniden indirilmez. Ayrıca başka bir çeviri programı gerekmez.

Küçük paket, motor çalışma dosyaları ve modeller ilk açılışta indirildiği için küçük kalır. GitHub, 100 MB'tan büyük dosyaları normal depoda tutamaz. Bu depodaki kaynak; uygulama, tarayıcı uzantısı, yazı tipleri ve değiştirilmiş motor kodudur. Çalışır Windows paketini [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases) sayfasından indirebilirsiniz.

## Bölümü PDF olarak alma

Elinizde PDF varsa onu kullanabilirsiniz.

Tarayıcıdaki webtoon sayfasını kaydetmek için birlikte gelen uzantıyı veya herhangi bir web to PDF ya da Save as PDF uzantısını kullanabilirsiniz.

### Birlikte gelen uzantı: Webtoon PDF Downloader

1. Chrome'da `chrome://extensions`, Edge'de `edge://extensions` adresini açın.
2. Geliştirici modunu açın.
3. Paketlenmemiş öğe yükle deyin.
4. `Webtoon PDF Downloader` klasörünü seçin.
5. Webtoon bölümünü açın.
6. Uzantıya tıklayın.
7. Görselleri bul, sonra Seçilen görselleri PDF kaydet.
8. Bu sayfayı PDF kaydet de kullanılabilir. Webtoon görseli bulunursa her PDF sayfası görselin kendi boyutunda olur.

PDF, İndirilenler klasörüne sayfa başlığıyla kaydedilir.

### Başka bir PDF uzantısı

İsterseniz herhangi bir web to PDF, Save as PDF veya yazdırarak PDF kaydetme uzantısını kullanın. Bölümü PDF olarak kaydedin, sonra bu PDF'yi Webtoon Ceviri içinde açın. Birlikte gelen uzantı zorunlu değildir.

## Çeviri

1. PDF seç, fotoğraf seç veya klasör seç.
2. Sayfa sırasını kontrol edin. Sırayı değiştirmek için sayfa numarasına tıklayın. Sayfayı silmek için çöp kutusunu kullanın.
3. Bir sayfa seçip Önizleme'ye basın. Yalnızca o sayfa çevrilir.
4. Önizleme uygunsa Çevir ve kaydet'e basın.
5. Uygulama bitene kadar bekleyin. İlk açılışta motorun hazırlanması daha uzun sürebilir.

Ayarlar:

- Uygulama dilini ve çeviri dilini seçin.
- Yazı tipini seçin. Örnek metin seçilen yazı tipiyle görünür.
- Yandex API anahtarı isteğe bağlıdır. Anahtar boşsa uygulama anahtarsız Yandex çevirisini kullanır.
- ChatGPT ve Gemini için kendi API anahtarınız gerekir.
- Sözlük isteğe bağlıdır. Her satıra şunu yazın: `kaynak->çeviri`

## Sonucu okuma

1. Çıktı klasörünü açın.
2. Bölümü yukarıdan aşağı okumak için `oku.html` dosyasını açın.
3. Çeviri ile orijinal arasında geçmek için `F` tuşuna basın veya düğmeyi kullanın.
4. PDF istendiyse aynı klasörde çevrilmiş PDF de bulunur.

Bir sayfa bozuk görünüyorsa Sayfaları düzenle ekranını açın, düzeltin ve o sayfayı yeniden kaydedin.

## Lisans

BallonsTranslator, GNU Genel Kamu Lisansı v3 ile lisanslıdır. Bu uygulama o motoru içerdiği ve değiştirdiği için aynı lisansla yayınlanır. Bakınız [LICENSE](LICENSE).

## Teşekkür

- Bu uygulamanın dayandığı çizgi roman çeviri motoru için dmMaze'in [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) projesi.
- Birlikte gelen yazı tipleri çeviri yazısı içindir. Yeniden dağıtırken her yazı tipini kendi lisansıyla birlikte tutun.
