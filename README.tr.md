<p align="center">
  <img src="docs/studio-tr.svg" width="100%" alt="SealWeft, örnek teslimatta bir eksik dosya, bir fazla dosya ve boyutu değişmeden içeriği değişen bir dosya bulur.">
</p>

<p align="center">
  <a href="https://ufodia.github.io/sealweft/?lang=tr">Görsel anlatım</a> ·
  <a href="README.md">English</a> ·
  <a href="#hemen-dene">Hemen dene</a> ·
  <a href="#beceriyi-kur">Kurulum</a> ·
  <a href="docs/research.md">Araştırma</a> ·
  <a href="skills/sealweft/SKILL.md">Beceri talimatları</a> ·
  <a href="https://github.com/ufodia/sealweft/actions/workflows/checks.yml">Testler</a> ·
  <a href="LICENSE">MIT</a>
</p>

# SealWeft

**Listenin imzası geçerli. Peki doğru dosyalar mı geldi?**

SealWeft, Codex ve Claude Code içinde veya doğrudan terminalde çalışır. Yedekten dönen klasörü karşılaştırabilir, indirdiğin dosyayı doğrulayabilir, iki ZIP arasındaki farkı inceleyebilir ve doğruladığın tek bir alıcı için şifreli kopya oluşturabilirsin.

Gönderici doğru listeyi imzalayıp yanlış dosyaları teslim etmiş olabilir. Örnekte **bir dosya eksik, biri fazla, birinin de boyutu aynı kaldığı hâlde içeriği değişmiş**. Üç fark da açıklığa kavuşana kadar asıl kopyayı koru.

```text
$sealweft examples/received klasörünü examples/receipt.json ile karşılaştır.
Dosya adlarını gizleyerek farkları say. Listenin kaynağını bağımsız olarak
doğrulayacak bir kanıtımız var mı?
```

Depoyu indirdikten sonra [site/index.html](site/index.html) dosyasını tarayıcında açarak örneği yerel olarak inceleyebilirsin.

## Hemen dene

Temel kontroller Python 3.11 ve üzerinin standart kütüphanesini kullanır. Dosyaları herhangi bir hizmete yüklemez. Depoyu indirip örneği çalıştır. Sisteminde Python komutu `python3` ise aşağıdaki `python` yerine onu kullan.

```sh
git clone https://github.com/ufodia/sealweft.git
cd sealweft
python -I -B skills/sealweft/scripts/sealweft.py demo
python -I -B skills/sealweft/scripts/sealweft.py doctor
```

`demo` geçici örneklerle üç durumu sınar. `doctor` imza ve şifreleme araçlarının bulunup bulunmadığını gösterir. Sürüm ve kaynağı doğrulamaz.

İkinci örnekte dosya sayısı ve boyutu yanıltıcı olabilir. Aşağıdaki komutun **1 ile çıkması beklenir**.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json verify examples/received --manifest examples/receipt.json --pin 683034e615ecc165323c656b36f6a63b2db6a7876bf167c696f50e492177cbb1 --details
```

| Dosya | Sonuç |
|---|---|
| `brief.txt` | 120 değeri 125 olmuş. Dosyanın boyutu aynı. |
| `summary.txt` | Eksik. |
| `draft.txt` | Fazladan gelmiş. |
| `notes.txt` | İçerik aynı. |

**Yalnızca notları kurtardıysan** yerel kopyayı ilk envanterdeki kaydıyla karşılaştır. Yukarıdaki klasör denetimi **1** ile sonuçlanırken bu komut **0** ile çıkar. Yerel dosyanın adı değişse bile `--entry` için ilk envanterde yazılı göreli yolu kullan.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json check examples/received/notes.txt --manifest examples/receipt.json --entry notes.txt --pin 683034e615ecc165323c656b36f6a63b2db6a7876bf167c696f50e492177cbb1
```

`--pin` envanterin tamamını kapsar. [Tek dosya denetimi](skills/sealweft/references/verification.md#one-file-from-a-receipt) yalnızca seçtiğin dosyanın boyutunu ve SHA-256 özetini karşılaştırır. Klasörün kalanını ayrıca doğrula.

Aynı komutta `examples/received` yerine `examples/original` yazınca sonuç 0 olur. Orijinal klasörü `--pin` ve değerini çıkartarak kontrol ettiğinde ise 3 alırsın. Dosyalar listeyle tutarlıdır ancak listenin kaynağı bağımsız olarak doğrulanmamıştır. Buradaki özet yalnızca örnek içindir.

Aynı teslimatı [standart bir SHA512SUMS listesiyle](examples/SHA512SUMS) de denetleyebilirsin. Üç fark aynı kalır. Dosya satırlarında SHA-512 kullanılır. `--pin` ise her zaman listenin tamamının SHA-256 özetidir.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json verify examples/received --sums512 examples/SHA512SUMS --pin d1627a947f96feb6f2a033bf072121a3bbd1e0aa44eeb567ece73c4be7cc0443
```

## Beceriyi kur

İlk satır yapılacak işlemi gösterir. İkinci satır yerel dosyaları kopyalar ve yeniden okuyarak denetler. Farklı bir kurulum varsa üzerine yazmaz.

```sh
python -I -B tools/install_skill.py --host codex --scope user --dry-run
python -I -B tools/install_skill.py --host codex --scope user
```

- `--host codex` kurulumu `~/.agents/skills/sealweft` altına yapar. `claude` seçeneği `~/.claude/skills/sealweft` yolunu, `both` ise iki yolu kullanır.
- Yalnızca belirli bir proje için hedef klasöre geç. Kurucuyu tam yoluyla çağırıp `--scope project` seç. Beceri listesini yenile veya yeni oturum aç.

**Claude Code eklentisi**

~~~text
/plugin marketplace add ufodia/sealweft
/plugin install sealweft@sealweft
~~~

Eklentiyi `/sealweft:sealweft` komutuyla çağırabilirsiniz. Aynı becerinin iki kez yüklenmesini önlemek için Claude Code'da tek kurulum yöntemi kullanın.

[Güncellemek için](https://code.claude.com/docs/en/plugins/install) terminalde `claude plugin update sealweft@sealweft` çalıştırın. Açık oturumda `/reload-plugins` komutunu kullanın. Eklenti sürümü Git revizyonundan alınır. Doğrulama sırasında sabit sürüm belirtilmediğine dair uyarı görebilirsiniz.

**Sohbette deneyebileceğin istekler**

> $sealweft Yedekten dönen klasörü, geçişten önce kaydettiğim liste ve ayrı tuttuğum SHA-256 ile kontrol et. Dosya adlarını göstermeden farkları say.

> $sealweft Bu iki ZIP'in özetleri farklı. Dosyaları diske açmadan içeriğin de değişip değişmediğini söyle.

> $sealweft Bu belgeyi tek alıcı için şifrele. Alıcının açık anahtar dosyası ve ayrı kanaldan aldığım özet elimde. Kaynak dosyayı koru.

## Gerçek teslimatta ne yapmalı?

**Klasörü taşımadan önce** kaynak sabitken aşağıdaki komutu çalıştır. `before.json` klasörün dışında ve özel bir konumda kalmalı. İçinde dosya adları, boyutları ve özetleri bulunur. Çıktıdaki `manifest_sha256` değerini teslimattan ayrı, güvendiğin bir yerde tut.

```sh
python -I -B skills/sealweft/scripts/sealweft.py manifest kaynak --out before.json
```

**Taşıma sonrasında** aşağıdaki `AYRI_KAYDETTIGIN_OZET` yerine sakladığın 64 haneli değeri koy. Kopyanın kendisinden üretilen liste geçmişteki içeriği kanıtlamaz.

```sh
python -I -B skills/sealweft/scripts/sealweft.py --json verify kopya --manifest before.json --pin AYRI_KAYDETTIGIN_OZET
```

| Diğer işler | Kullanım |
|---|---|
| Tek dosyanın özetini karşılaştır | `check DOSYA --sha256 OZET` veya `--sha512 OZET` |
| Yayımlanmış listede doğru satırı ara | `check DOSYA --sums SHA256SUMS --entry TAM_AD --pin LISTE_OZETI` |
| Tam teslimatı listeyle karşılaştır | `verify KOPYA --sums SHA256SUMS --pin LISTE_OZETI`. Listeyi klasörün dışında tut. SHA512SUMS için `--sums512` seç. Boş klasörler bu listelerde yer almaz. |
| Tek ZIP'in içeriğini diske çıkarmadan denetle | `verify-zip teslimat.zip --sums512 dosyalar.sha512 --pin LISTE_OZETI`. [Ayrı listedeki dosyalar](skills/sealweft/references/verification.md#one-zip-and-a-separate-list) eşleşse bile ZIP'in kendi özetini ayrıca doğrula. |
| İmzalayanı doğrula | Liste veya klasör kontrolüne `--signature IMZA --public-key ANAHTAR.pub --fingerprint SHA256:…` ekle. |
| ZIP farkını incele | `zip-compare eski.zip yeni.zip`. Aynı içerik, farklı arşiv özetini geçerli kılmaz. |
| Şifreli kopya oluştur | `encrypt DOSYA --recipient-file alici.txt --pin ALICI_OZETI --out kopya.age` |

**İmza ve alıcı güveni.** İmza için OpenSSH Ed25519 ve `sealweft-v1` imza alanı gerekir. Şifreleme için [age 1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0) ve tek bir `age1pq1…` açık alıcı anahtarı kullanılır. Parmak izini veya alıcı özetini önceden güvenilen bir kanaldan doğrula. Aynı paketin içinden çıkan değeri kendi kendisinin kanıtı olarak kullanma. Özel anahtarları ve parolaları sohbete girme.

**Sonuçları okuma.** 0 işlemin tamamlandığını, 1 fark veya doğrulama reddini, 2 işlemin tamamlanamadığını, 3 bağımsız kanıt olmadan listeyle eşleşmeyi gösterir. Sonucu değerlendirirken `outcome` alanına da bak. Şifreli çıktı üretildiğinde alıcının geri açma denemesi hâlâ gereklidir. Kaynağı sakla.

[İmza akışı](skills/sealweft/references/verification.md) · [Şifreleme ve geri açma](skills/sealweft/references/encryption.md) · [Kapsam ve sınırlar](skills/sealweft/references/limits.md)

Klasör denetimi dosya izinlerini, sahipliği veya uygulamanın çalıştığını kanıtlamaz. Araç bağımsız kriptografik denetimden geçmedi. Yerelde test için `python -I -B tools/test.py` kullan. Tüm testlerin koşmasını zorunlu tutmak için `ssh-keygen`, `age` ve `age-keygen` kurulu ortamda `--require-all` ekle.
