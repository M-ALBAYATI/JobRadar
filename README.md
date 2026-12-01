# JobRadar

**Canlı demo:** [panelin bütün sayfaları ve güncel ilanlar](https://m-albayati.github.io/JobRadar/ilanlar/) (örnek kişiyle, başvuru göndermez) · [proje tanıtımı](https://m-albayati.github.io/JobRadar/)

Türkiye'deki banka, sigorta/emeklilik/reasürans şirketleri, teknoloji iştirakleri ve yazılımda önde gelen sektörlerin (savunma, fintech, e-ticaret, telekom / global teknoloji, oyun) **yazılımla ilgili** iş ilanlarını toplayıp tek panelde "yeni / güncellendi / kaldırıldı" olarak gösteren kişisel araç. Ayrıntılı plan: `docs/PLAN.md`. Yeni kaynak eklemek: `docs/yeni-kaynak-ekleme.md`.

Yığın: Python 3.12 + httpx (+ Playwright yalnız probe betiklerinde, sistemdeki Edge ile) + SQLite (SQLAlchemy 2.0, Alembic, FTS5) + Streamlit. Tek paket (`jobwatch/`), tek veritabanı dosyası (`jobwatch.db`), tek Windows makinesi.

## Kurulum

```powershell
py -3.12 -m pip install uv
uv sync --system-certs                 # şirket ağı TLS denetimi nedeniyle Windows sertifika deposu
copy .env.example .env                  # aşağıdaki anahtarlar doldurulur
uv run jobwatch init-db                 # tablolar + job_fts + data/*.json seed'i + varsayılan kaydedilmiş aramalar
powershell -ExecutionPolicy Bypass -File scripts\install_tasks.ps1   # Görev Zamanlayıcı görevleri
```

`.env` anahtarları (boş olan özellik sessizce atlanır):

| Anahtar | Ne için |
|---|---|
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_TO` | Sabah özeti, haftalık rapor, sağlık uyarısı e-postası |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Tur sonunda yeni çekirdek ilan mesajı, kaydedilmiş arama özetleri, operasyon uyarıları |
| `ANTHROPIC_API_KEY` | Emin olunmayan ilanlarda Claude Haiku ikinci görüşü (Console'dan alınan `sk-ant-api03-...` anahtarı; tur başına en çok 40 ilan) |
| `JOOBLE_API_KEY` | Jooble yedek kaynağı (anahtar yoksa kaynak pasif kalır) |
| `TEAMS_WEBHOOK_URL` | İsteğe bağlı: Power Automate "Teams webhook isteği alındığında" akışının URL'si; sabah özetiyle birlikte Adaptive Card |

`data/companies.json`, `data/sources.json` ve `data/taxonomy.json` olmadan `init-db` ve sınıflandırma açık hata verir.

## Komutlar

| Komut | Ne yapar |
|---|---|
| `uv run jobwatch init-db` | Alembic migration'ları uygular, FTS5 `job_fts` tablosunu ve seed'i kurar (tekrar çalıştırılabilir; panelden yapılan izleme listesi/not değişikliklerini ezmez) |
| `uv run jobwatch run` | Bir tarama turu: aktif kaynaklar, kapanış doğrulaması, LLM ikinci görüşü, Telegram, sağlık kaydı |
| `uv run jobwatch run --source <key>` | Tek kaynak (sabah-yalnız kaynaklar da öğleden sonra bu şekilde çalışır) |
| `uv run jobwatch probe <key>` | Tek kaynakta erişim + şema probe'u; CrawlRun açmaz |
| `uv run jobwatch digest [--send]` | Sabah özeti `reports/ozet-YYYYMMDD.html`; `--send` ile e-posta + Teams kartı + vadesi gelen kaydedilmiş aramalar |
| `uv run jobwatch report [--days 90] [--send]` | Şirket / ilan ömrü / kategori-kıdem / teknoloji trendi raporu `reports/rapor-YYYYMMDD.html` |
| `uv run jobwatch saved-searches [--send] [--force]` | Kaydedilmiş aramaların eşleşmeleri; `--send` vadesi gelenleri gönderir |
| `uv run jobwatch reclassify` | Taksonomi değişince tüm ilanları yeniden sınıflandırır (elle etiketler korunur) |
| `uv run jobwatch retag` | `data/taxonomy.json` içindeki `tech_tags` değişince bütün ilanların teknoloji etiketlerini başlık ve açıklamadan yeniden çıkarır (ilanı "güncellendi" saymaz) |
| `uv run jobwatch dedup-scan` | Olası mükerrer ilanları işaretler (panel › İlan detayı'nda birleştir/ayır) |
| `uv run jobwatch llm-review [--limit 40]` | Gözden geçir kuyruğunu Claude Haiku'ya sorar |
| `uv run jobwatch apply-status <ilan no> filled\|submitted [--note ...]` | Başvuru paketinin durumunu yazar (`/basvur` skill'i kullanır); `submitted` ilanı "Başvurdum" yapar |
| `uv run jobwatch health [--notify]` | Son 26 saatte başarılı tur yoksa çıkış kodu 1 (`--notify` ile e-posta + Telegram) |
| `uv run jobwatch backup` | `VACUUM INTO backups/jobwatch-YYYYMMDD.db` (14 kopya) |
| `uv run jobwatch export-site` | Herkese açık canlı demoyu `docs/ilanlar/` klasörüne yazar (`listings.json` + `panel.json`); yalnız şirket kariyer sitesi ve başvuru platformu ilanları, açıklama ve kişisel veri olmadan, kişisel sayfalar uydurma örnek kişiyle (ilan siteleri `.env`'de `SITE_INCLUDE_BOARDS=true` ile açılır) |
| `uv run jobwatch publish-site` | `export-site` + yalnız `docs/ilanlar/` için `Site - İlanlar güncellendi` commit'i ve push; gönderilmemiş başka commit varsa push etmez |
| `uv run pytest` | Testler (ağsız, kaydedilmiş gerçek sayfalarla) |
| `panel.cmd` (çift tıkla) | Panel (localhost:8501). `uv run streamlit` şirket politikası exe engellediği için çalışmaz; panel `python -m streamlit` ile açılır |

Açık tur kilidi: `run` başlangıçta kısa bir `BEGIN IMMEDIATE` ile açık CrawlRun'a bakar; 3 saatten yeni açık tur varsa "tur zaten çalışıyor" der ve çıkar (çıkış kodu 2); daha eski açık tur `aborted` olarak kapatılır.

## Panel

Bugün · Tüm ilanlar (filtre + tam metin arama) · İlan detayı (kaynaklar, değişiklik geçmişi, elle etiket, birleştir/ayır) · Sınavlı alımlar (sınavla kadroya alan kurumların — TCMB, BDDK, SPK, kamu bankaları, Borsa İstanbul — BT ilanları; başvuru ve sınav takvimi, sıradaki aşama; veri `data/sinavli_alimlar.json`, web taramasıyla elle güncellenir) · Gözden geçir (J/K/Y/N/C kısayolları) · Şirketler (aktif ilan, 90 gün trend, medyan ömür, izleme listesi, listede olmayan şirketler için "listeye ekle") · Kaydedilmiş aramalar · Piyasa analizi · Raporlar · Kaynak sağlığı (Şimdi tara / Probe, 7 günlük başarı, model sağlığı) · Profil · Başvuru.

Piyasa analizi: kayıtlı ilanlardan, yeni tarama yapmadan, bir arama ve süre (son 24 saat / 1 hafta / 1 ay / 6 ay) için ilan sayısını önceki döneme göre, birlikte istenen teknolojileri, en sık başlıkları, kıdem, şehir ve çalışma şekli dağılımını gösterir (`jobwatch/market.py`). Tarih olarak yayın tarihi, yoksa ilk görülme kullanılır; veri seçilen süre kadar geriye gitmiyorsa bu belirtilir. Maaş yalnız kaç ilanda yazdığıyla gösterilir. Arama yapınca Kariyer.net ve LinkedIn (Jooble, `JOOBLE_API_KEY` varsa) o kelimeyle taranır (`jobwatch/market_crawl.py`; kaynak başına en çok 3 sayfa / 60 ilan). Yalnız başlığında ya da açıklamasında sorgu geçen ilanlar "piyasa" kapsamıyla kaydedilir; bunlar Bugün, Tüm ilanlar ve bildirimlere girmez. Aynı sorgu aynı kaynakta 6 saat dolmadan yeniden taranmaz (`market_query` tablosu; yeni kurulumda `init-db` ile migration 0005 uygulanır). SecretCV'nin arama sorgusu sonuç döndürmediği için taranmaz.

Başvuru asistanı: Profil sayfasındaki bilgiler `data/profile.json`, CV `data/cv/` altında durur (ikisi de .gitignore'da). Kartlardaki ve ilan detayındaki "Başvur" Başvuru sayfasını açar: 1 Taslak (Claude Opus ilan metnini, profili ve CV'yi okuyup TR/EN ön yazı ve form cevabı taslağı yazar; `ANTHROPIC_API_KEY` varsa Claude API, yoksa bu bilgisayardaki Claude Code `claude -p` ile kullanıcının Claude hesabı kullanılır, MCP sunucuları kapalı, yalnız CV için Read aracı açık) → 2 Form → 3 Onay. Onaylanan taslak `data/applications/<ilan no>.json` paketine yazılır. Portal formunu bir Claude sohbetinde `/basvur <ilan no>` doldurur (`.claude/skills/basvur`): şifre, doğrulama kodu ve CAPTCHA kullanıcıdadır, portal hesabı her portal için sorularak açılır, her gönderim ayrı onayla yapılır. LinkedIn'de form otomasyonu yoktur; yalnız taslak hazırlanır.

Yan çubuğun üstünde JobRadar logosu durur (`jobwatch/ui/logo.svg`; yan çubuk kapalıyken `logo-icon.svg`); sayfa menüsü İlanlar / Takip / Sistem gruplarına ayrılır. Bugün ve Tüm ilanlar sayfalarında başlık, sayılar (yeni, bildiklerine uyan, full stack'e uygun ya da ilan sayısı), sıralama ve görünüm seçimi tek satırdadır; sayfa açıklaması başlığın yanındaki bilgi ikonundadır.

Bugün ve Tüm ilanlar sayfalarının filtreleri yan çubuktadır: arama kutusunun altında tek panelde ikonlu, açılır-kapanır gruplar halinde Bildiğim teknolojiler, Konum (şehir, uzaktan/hibrit), Sektör ve şirket, Pozisyon (kapsam, alan, kıdem, stack, full stack, genç yetenek) ve Diğer filtreler (durum, kaynak, ilk görülme, maaş, gizlenenler). Seçili filtresi olan grubun başlığında sayısı yeşil rozetle yazar ve grup açık gelir; "Filtreler" başlığındaki "Temizle" hepsini sıfırlar. Filtreler sayfalar arasında korunur. İlanlar üç görünümde listelenir: Liste (varsayılan; her ilan tek satır, eylemler sağda ikon), Kart (3 sütun) ve Tablo (İlan, Şirket, Yer, Alan, Kıdem, Teknoloji, Yayın, detay ikonu; Teknoloji sütununda bildiklerin yeşil ve önde; 1920x1080 ekranda yatay kaydırmasız sığar). Kartlarda ve satırlarda şirket adının yanında logosu durur: `companies.json` içindeki `domain` alanından tarayıcı Google favicon servisinden çeker; logo bulunamayan şirkette (alan adı boş) baş harfler yazar. "Bildiğim teknolojiler" ile sıralama seçimi `data/preferences.json` dosyasına yazılır. Aynı bölmede, bilinmeyen teknolojilerden açık yazılım ilanlarında en çok istenen 8'i yüzdesiyle listelenir. Varsayılan sıralama "Bildiklerim önce"dir. Puan şöyle hesaplanır: bilinen her dil ya da çatı (ör. .NET, Angular) 10 puan, her veritabanı 3 puan, her araç (Docker, Azure …) 1 puan getirir. İlanın istediği ama bilinmeyen her backend ya da mobil dil (ör. Java) 10 puan düşürür. Puanı eşit ilanlarda yeni yayın öndedir. Kartın yeşil kenarı, bilinen bir dil ya da çatı istendiğini gösterir. Kartlarda yayın tarihi (gün, kısa ay, yıl; saat ve ilk/son görülme üzerine gelince), ne kadar önce yayınlandığı ve ilan daha önce yayınlandıysa kaç kez yayınlandığı yazar. Tekrar sayısının kuralı şöyledir: aynı şirket, başlık ve şehirle daha önceki bir günde açılmış ilanlar ve ilanın kaldırılıp yeniden açılması sayılır. Aynı gün açılan aynı başlıklı ilanlar ayrı pozisyon kabul edilir. Sektör şirketin `companies.json` kategorisinden gelir (teknoloji iştirakleri üst şirketin sektörüne sayılır).

## Görev Zamanlayıcı

28.11.2026 itibarıyla görevler bu makinede kurulu değil; turlar elle (`jobwatch run`) çalıştırılıyor. Sabah özeti (Ozet 0700) kullanıcı "başla" diyene kadar kurulmaz ve gönderilmez.

`scripts\install_tasks.ps1` `\JobWatch\` klasörüne şu görevleri kurar (`-Remove` ile siler). Başlangıç yeri proje kökü; "zaten çalışıyorsa yeni örnek başlatma" ve "kaçırılan başlangıçtan sonra en kısa sürede çalıştır" açık.

| Görev | Komut | Zaman |
|---|---|---|
| Tur 0630 | `uv run --frozen jobwatch run` | her gün 06:30 |
| Ozet 0700 | `uv run --frozen jobwatch digest --send` | her gün 07:00 |
| Rapor Pazartesi | `uv run --frozen jobwatch report --days 90 --send` | pazartesi 07:15 |
| Saglik 0730 | `uv run --frozen jobwatch health --notify` | her gün 07:30 |
| Tur 2200 | `uv run --frozen jobwatch run` | her gün 22:00 |
| Panel | `.venv\Scripts\pythonw.exe -m streamlit run jobwatch/ui/app.py ...` | oturum açılışında |

Kariyer.net sektör taraması, LinkedIn guest ve Jooble yalnız sabah turunda (saat 12'den önce) çalışır.

## Kaynak durumu (28.11.2026)

24 aktif kaynak: Workday (ING, Citi), Oracle HCM (Bupa Acıbadem), iCIMS (AXA), IBTech, Garanti BBVA gömülü JSON (banka, teknoloji, emeklilik), Katılbize (Kuveyt Türk), HRPeak (Architecht, Ziraat Teknoloji, Albaraka, Vakıf Katılım, Emlak Katılım), İş Bankası, Kariyer.net sektör sayfaları (bankacılık + sigortacılık), Secretcv sektör sayfaları, LinkedIn guest (şirket sorguları; 28.11.2026'dan beri ilan açıklamasıyla), Allianz Türkiye (Phenom portalı, 28.11.2026), teknoloji sektörleri (28.11.2026): LinkedIn guest teknoloji sorguları (22 şirket), Lever (iyzico, Midas, Dream Games), HRPeak (Roketsan).

Pasif kalanlar ve nedeni `data/sources.json` içindeki `notes` alanında. 28.11.2026'da yeniden denendi: Dünya Katılım (403), Yapı Kredi Teknoloji / Koç Kariyerim (502), TEB ve BNP Paribas Cardif (Akamai 403), QNB (403) hâlâ kapalı; Mapfre'nin portalında Türkiye ilanı yok; HSBC RSS beslemesi boş. Akbank'ın portalı ilanları reCAPTCHA anahtarlı kendi API'sinden alıyor, bağlayıcı yazılmadı. Teknoloji şirketlerinden kendi portalı bağlanamayanlar (Trendyol 403, Udemy ve Dream Games sitesi Cloudflare, Huawei Kariyer.net 403, Turkcell giriş duvarı, Microsoft SSL, EPAM reCAPTCHA, Havelsan kendi uygulaması, diğerleri 404) LinkedIn sorgusuyla izlenir; ayrıntı `companies.json` içindeki `platform` alanında. Diğerleri: Softtech SuccessFactors (ilan yok, LinkedIn ile izleniyor), Colendi (CMS'te yalnız genel başvuru), techcareer (ilan değil tanıtım sayfası), kamu bankası PageHash sayfaları (tam URL girilince açılır; Halkbank SSL zinciri hatalı), Jooble (anahtar yok).

## Dizin yapısı

```
jobwatch/
  cli.py            typer komutları
  config.py         pydantic-settings (.env), PROJECT_ROOT
  report.py         raporlar (panel Raporlar + jobwatch report)
  core/             text (Türkçe katlama), models (RawJob...), polite_client, crawl (tur, durum makinesi, kapanış doğrulama)
  connectors/       REGISTRY + JobSourceConnector Protocol; workday, oracle_hcm, icims, ibtech, garanti, katilbize,
                    hrpeak, isbank, kariyernet, secretcv, linkedin, jooble, pagehash, phenom, lever, null
  pipeline/         normalize, classify (taxonomy.json kural motoru), dedup (simhash), company_match, llm (Claude Haiku)
  db/               engine (WAL pragma), models, fts (job_fts), seed, backup
  notify/           email, digest, telegram, saved_search, teams
  ui/               Streamlit paneli: app.py (giriş, menü), common.py, views/ (sayfalar), style.css
  apply.py          başvuru asistanı: profil, CV, Claude taslağı, başvuru paketi
alembic/            migration'lar (0001_initial, 0002_posting_company_name, 0003_source_page_hash)
data/               companies.json, sources.json, taxonomy.json
docs/               PLAN.md, yeni-kaynak-ekleme.md
scripts/            install_tasks.ps1, fetch_sample.py (örnek sayfa indirme), playwright_probe.py (JS sayfaların iç uçları)
tests/              pytest (+ respx); tests/fixtures/<connector>/ kaydedilmiş gerçek yanıtlar
logs/ backups/ reports/   çalışma zamanında oluşur (.gitignore)
```
