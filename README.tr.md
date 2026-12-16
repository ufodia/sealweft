<img src="docs/cover.svg" width="100%" alt="SealWeft, aktarılan dosyalarda aynı kalanları, değişenleri, eksilenleri ve eklenenleri ayırır.">

[English](README.md) · [Araştırma ve plan](docs/research.md) · [Beceri talimatları](skills/sealweft/SKILL.md) · [Testler](https://github.com/ufodia/sealweft/actions/workflows/checks.yml) · [MIT](LICENSE)

# SealWeft

**Göndericinin imzası geçerli olsa bile teslim edilen dosyalar eksik olabilir.** SealWeft imzalayan anahtarı, teslimat listesini ve eline ulaşan dosyaları ayrı ayrı kontrol eder. Yedekten dönen klasörü karşılaştırabilir, iki ZIP'in neden farklı göründüğünü araştırabilir ve doğruladığın tek bir alıcı için şifreli kopya oluşturabilirsin.

Codex ve Claude Code için taşınabilir bir beceri olarak veya doğrudan terminalde çalışır. Temel kontroller Python 3.11 ve üzerinin standart kütüphanesini kullanır. Dosyaları bir hizmete yüklemez.

## İlk deneme

Depoyu indirip örnek verilerle çalıştır. Sisteminde Python komutu `python3` ise aşağıdaki `python` yerine onu kullan.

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

Aynı komutta `examples/received` yerine `examples/original` yazınca sonuç 0 olur. Orijinal klasörü `--pin` ve değerini çıkartarak kontrol ettiğinde ise 3 alırsın. Dosyalar listeyle tutarlıdır ancak listenin kaynağı bağımsız olarak doğrulanmamıştır. Buradaki özet yalnızca örnek içindir.

## Beceriyi kur

İlk satır yapılacak işlemi gösterir. İkinci satır yerel dosyaları kopyalar ve yeniden okuyarak denetler. Farklı bir kurulum varsa üzerine yazmaz.

```sh
python -I -B tools/install_skill.py --host codex --scope user --dry-run
python -I -B tools/install_skill.py --host codex --scope user
```

- `--host codex` kurulumu `~/.agents/skills/sealweft` altına yapar. `claude` seçeneği `~/.claude/skills/sealweft` yolunu, `both` ise iki yolu kullanır.
- Yalnızca belirli bir proje için hedef klasöre geç. Kurucuyu tam yoluyla çağırıp `--scope project` seç. Beceri listesini yenile veya yeni oturum aç.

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
| İmzalayanı doğrula | Liste veya klasör kontrolüne `--signature IMZA --public-key ANAHTAR.pub --fingerprint SHA256:…` ekle. |
| ZIP farkını incele | `zip-compare eski.zip yeni.zip`. Aynı içerik, farklı arşiv özetini geçerli kılmaz. |
| Şifreli kopya oluştur | `encrypt DOSYA --recipient-file alici.txt --pin ALICI_OZETI --out kopya.age` |

**İmza ve alıcı güveni.** İmza için OpenSSH Ed25519 ve `sealweft-v1` imza alanı gerekir. Şifreleme için [age 1.4.0](https://github.com/FiloSottile/age/releases/tag/v1.4.0) ve tek bir `age1pq1…` açık alıcı anahtarı kullanılır. Parmak izini veya alıcı özetini önceden güvenilen bir kanaldan doğrula. Aynı paketin içinden çıkan değeri kendi kendisinin kanıtı olarak kullanma. Özel anahtarları ve parolaları sohbete girme.

**Sonuçları okuma.** 0 işlemin tamamlandığını, 1 fark veya doğrulama reddini, 2 işlemin tamamlanamadığını, 3 bağımsız kanıt olmadan listeyle eşleşmeyi gösterir. Sonucu değerlendirirken `outcome` alanına da bak. Şifreli çıktı üretildiğinde alıcının geri açma denemesi hâlâ gereklidir. Kaynağı sakla.

[İmza akışı](skills/sealweft/references/verification.md) · [Şifreleme ve geri açma](skills/sealweft/references/encryption.md) · [Kapsam ve sınırlar](skills/sealweft/references/limits.md)

Klasör denetimi dosya izinlerini, sahipliği veya uygulamanın çalıştığını kanıtlamaz. Araç bağımsız kriptografik denetimden geçmedi. Yerelde test için `python -I -B tools/test.py` kullan. Tüm testlerin koşmasını zorunlu tutmak için `ssh-keygen`, `age` ve `age-keygen` kurulu ortamda `--require-all` ekle.
