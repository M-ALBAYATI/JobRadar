# Banka ve Sigorta Şirketleri Yazılım İş İlanı Tarayıcısı — Proje Planı

Tarih: 2026-10-14
Revizyon 2026-11-27: tek kullanıcı kararı — güvenlik, KVKK ve hukuki uyum mekanizmaları çıkarıldı; ToS gerekçeli kaynak dışlamaları gevşetildi (Secretcv doğrudan, LinkedIn guest ve Kariyer.net deneme), yalnızca teknik engeller kaldı. (3. revizyonda Kariyer.net P0 kaynak oldu)
Revizyon 2026-11-27 (2): yığın kararı — kullanıcının mevcut yığınından bağımsız olarak Python 3.12 + httpx/Playwright + SQLite + Streamlit seçildi; mimari, kaynak tablosu ve fazlar değişmedi.
Revizyon 2026-11-28: açık sorular karara bağlandı (Bölüm 15): kullanıcının kendi bilgisayarı, mevcut Claude API anahtarı, fintech kapsamı sabit, Kariyer.net elle giriş yedeği kabul.
Revizyon 2026-11-28 (2): erişim testi — 24/24 hedef kullanıcının makinesinden ulaşılabilir, "kurumsal proxy" riski kapandı (engel geliştirme sandbox'ının filtresiydi); Kariyer.net düz HTTP GET ile gerçek liste döndürüyor (önce httpx, Playwright yedek); Kariyer.net tarih filtresi "Bugünün ilanları" ("son 24 saat" seçeneği yok).
Revizyon 2026-11-28 (3): Kariyer.net yöntemi — anahtar kelime araması (`?kw=`) PerimeterX tetikliyor; yerine sektör sayfaları `/is-ilanlari/bankacilik` ve `/is-ilanlari/sigortacilik` (düz HTTP 200, `?cp=N` sayfalama, ~50 ilan/sayfa) taranır, yazılım ilanları başlık taksonomisiyle ayıklanır.
Revizyon 2026-11-28 (4): uygulama durumu — Faz 0-5 kodlandı. Faz 4 probe sonuçları: İş Bankası ve LinkedIn guest aktif; Dünya Katılım (Cloudflare 403), Softtech SF (ilan yok, LinkedIn ile izleniyor), Colendi (CMS'te yalnız genel başvuru), Allianz/Mapfre (sitemap'te Türkiye ilanı yok), HSBC (RSS boş), Koç Kariyerim (502), techcareer (tanıtım sayfası) pasif; PageHash sayfaları tam URL girilince açılır. Faz 5: Raporlar (panel + `jobwatch report`, haftalık görev), Teams Workflows kartı (isteğe bağlı), `docs/yeni-kaynak-ekleme.md`. Embedding sınıflandırıcı ≥ 1k elle etiket birikince değerlendirilecek.
Revizyon 2026-11-27 (3): maliyet kararı — SERP API çıkarıldı, ek ücretli servis yok (Claude API kullanıcının mevcut anahtarıyla kalır); Kariyer.net günlük 'yazılım + son 24 saat' araması Playwright ile P0 kaynak oldu (Faz 2), Jooble yedeğe indi.

> Nihai plan. Temel: "MVP-önce" planı. Üzerine jüri notlarından işlenen fikirler (fixture testleri, Probe + SchemaGuard, devre kesici, TitleLabelCache, SourceHealthDaily, üç kademeli güven, JobPostingSource, Genç Yetenek etiketi, klavye kısayolları, Şirketler/Model sağlığı ekranları) işlendi. Araştırma verisindeki tutarsız veya doğrulanamayan iddialar ya çıkarıldı ya da "(doğrulanacak)" olarak işaretlendi. Çalışma adı: **JobWatch**.

---

## 1. Amaç ve Kapsam

**Amaç:** Türkiye'de faaliyet gösteren banka, katılım bankası, sigorta/emeklilik/reasürans şirketleri ve bunların teknoloji iştiraklerinin yayımladığı **yazılımla ilgili** iş ilanlarını otomatik toplayıp tek panelde "yeni / güncellendi / kaldırıldı" olarak göstermek ve her sabah özetini iletmek. Üç hafta sonunda her sabah gerçekten bakılan bir liste; connector arayüzü ilk günden sabit ki yeni kaynak eklemek "bir sınıf + bir Source satırı" olsun.

**Varsayımlar (karar verildi — varsayılan böyle, itiraz yoksa değişmez; Bölüm 15'te yeniden sorulmaz):**
- **Coğrafya:** Türkiye. Yabancı grup portallarında (ING, Citi, AXA, HSBC, Allianz) yalnızca Türkiye/İstanbul lokasyon filtresi. Şehir kapsamı tüm Türkiye (IBTech Ankara/Gebze, Sompo Teknoloji İzmir ilanları var); panelde şehir filtresi varsayılan olarak "İstanbul + uzaktan/hibrit" ön ayarlı gelir, tek tıkla "tüm Türkiye".
- **"Yazılımla ilgili" tanımı — iki halka + bir etiket:**
  - *Çekirdek (varsayılan görünüm):* yazılım geliştirme (backend/frontend/full stack/mobil), yazılım mimarisi/teknik liderlik, DevOps/SRE/platform/bulut, veri mühendisliği, veri bilimi/ML/AI, QA/test otomasyon, uygulama/siber güvenlik mühendisliği, DBA/veritabanı geliştirme, ERP/BI/RPA geliştirici, yazılım yönetimi (müdür/CTO).
  - *BT-yakın (panelde açılıp kapanan filtre, varsayılan kapalı):* sistem/ağ yöneticisi, BT iş analisti, sistem analisti, teknik ürün yöneticisi/product owner, scrum master, BT müfettişi/denetçisi, BT destek.
  - *Genç Yetenek (etiket, varsayılan açık):* stajyer/yeni mezun yazılım programları (Tekno Kampüs, StartTech, Ziraat Teknoloji Kampüsü, Neova Kampüs BT). Kapsam dışı bırakılmaz; Kuveyt Türk ve Architecht'teki tek BT ilanları bu türden.
  - *Kapsam dışı:* şube/satış/gişe, çağrı merkezi, hasar, underwriting, aktüerya (yazılım içermeyen), yazılım satış mühendisi, L1 helpdesk (donanım), grafik tasarım, dijital pazarlama, veri giriş.
- **Kullanım:** Tek kullanıcı, kişisel araç; güvenlik ve KVKK önlemi uygulanmaz.
- **Veri saklama ilkesi:** İlan tam metni ve geçmişi kalıcı saklanır. `JobPosting.Description` (tam metin) ve `JobChange` (değişiklik geçmişi) süresiz tutulur; kapanmış ilanlar silinmez; panelde başlık/şirket/şehir/tarih/kaynak linki/etiketler/≤2 cümlelik özet ve ilan tam metni gösterilir.
- **Sınıflandırma ve bildirim kanalı:** MVP'de kural motoru; belirsiz ilanlar için Claude Haiku Faz 3'te açılır (tahmini < $2/ay, Bölüm 5 ve 8). Bildirim: MVP'de sabah e-postası, Faz 3'te Telegram, Faz 5'te Teams Workflows (isteğe bağlı) (Bölüm 11). LinkedIn-only şirketler için LinkedIn guest arama (P2 deneme, Faz 4) + Jooble şirket adı (Faz 2'den itibaren); başarısızsa manuel izleme listesi + haftalık hatırlatma (Faz 4). Kariyer.net-only şirketler Kariyer.net günlük aramasıyla (Playwright, P0, Faz 2; Bölüm 3 ve 7.2) izlenir, Jooble yedek. Kamu bankaları ve BDDK toplu alım duyuruları için PageHash uyarısı P2.
- **Çalışma ortamı:** Kullanıcının kendi Windows bilgisayarı (karar 28.11.2026, Bölüm 15). Erişim testi (28.11.2026, `scripts/access_test.py`) bu makineden 24 hedefin tamamına ulaştı; araştırmadaki "kurumsal proxy" engeli geliştirme ortamının sandbox filtresiymiş, kullanıcının makinesinde engel yok.
- **Yığın:** Kullanıcının mevcut yığınından bağımsız, bu iş için en uygun araçlar seçildi (27.11.2026): Python 3.12 + httpx/Playwright + SQLite + Streamlit (Bölüm 5).
- **Maliyet:** Ek ücretli servis veya abonelik yok (SERP API kapsam dışı). Tek ücretli kalem kullanıcının zaten sahip olduğu Claude API anahtarı (Haiku, tahmini < $2/ay); diğer her şey ücretsiz (Jooble API, Telegram Bot API, SMTP, Playwright, SQLite, Streamlit).
- **Ölçek beklentisi:** Çoğu portal bugün 0 yazılım ilanı veriyor; gerçek hacim haftada 5-20 ilan. Hedef "onlarca kaynak" değil, doğru 12-15 kaynak.

**Kapsam dışı (bilinçli):** Indeed, Glassdoor ve Yenibiriş kazıma (bot koruması / tüm isteklere 403 — teknik); otomatik başvuru; otomatik CAPTCHA çözme / proxy-IP rotasyonu (bakım maliyeti); para gerektiren ek servisler (Maliyet varsayımı). LinkedIn guest arama (Faz 4) ve Youthall probe (Faz 4) kapsam dışı değil, P2 denemedir. Kariyer.net doğrudan HTTP ile taranmaz (PerimeterX) ama günlük Playwright araması P0 kaynaktır (Bölüm 3).

---

## 2. Hedef Kaynaklar

Öncelik: **P0** = MVP (hafta 1-3), **P1** = hafta 2-7 (Kariyer.net günlük aramasıyla izlenen şirketler Faz 2, Jooble yedek Faz 2, Secretcv Faz 3, diğer P1'ler Faz 4), **P2** = hafta 6+ veya dolaylı/manuel. Güven = araştırma verisindeki güven seviyesi; **(doğrulanacak)** satırlar ilgili fazın ilk gününde `probe()` ile test edilir, doğrulanamazsa otomatik olarak bir alt önceliğe iner. Parantez içi sayılar 14.10.2026 gözlemi.

**Toplama yöntemi sütunundaki kısaltmalar (şirketin kendi sitesi taranmayan satırlar için):**
- **"Jooble şirket adı"** = şirket, Bölüm 7.2'deki sınırlı şirket adı sorgu listesindedir (13 şirket; yalnızca ilan verdiği bilinenler).
- **"+ Jooble"** = ayrı sorgu yok; şirket yalnızca Jooble anahtar kelime sorgularında (yazılım × banka/sigorta) `company` alanıyla çıkarsa yakalanır.
- **"Kariyer.net günlük arama + Jooble yedek"** = Kariyer.net kurumsal portalı olan şirketler; Bölüm 7.2'deki **Kariyer.net günlük arama** connector'ı (P0, Faz 2) "yazılım/software/developer" + "bugünün ilanları" sonuçlarını şirket adı listesiyle (CanonicalName + fuzzy) eşleştirir; Kariyer.net araması engellenirse Jooble anahtar kelime/şirket adı sorguları yedektir.
- **"Jooble dolaylı"** = kariyer portalı bilinmeyen veya kendi sitesi taranamayan, Kariyer.net kurumsal portalı görülmeyen şirketler; yalnızca Jooble anahtar kelime sorgularıyla; Kariyer.net aramasında şirket adıyla eşleşirse otomatik yakalanır (listede olduğu için).
- **"LinkedIn guest arama (P2 deneme)"** = giriş gerektirmeyen jobs-guest arama ucu (Bölüm 7.2), Faz 4; günde 1 tur, az sayıda sorgu; 429 alırsa sıklık düşürülür ya da bırakılır. Başarısızsa satırdaki şirket manuel izlemeye düşer.
- **"Manuel izleme"** = Bölüm 11'deki izleme listesi (profil linki, haftalık hatırlatma); LinkedIn guest aramanın yedeği; Kariyer.net araması ve Jooble yedeği birlikte engellenirse son çare.
- Jooble Faz 0'da doğrulanamazsa (Bölüm 3) yedek yoktur: Kariyer.net tabanlı şirketler için Kariyer.net araması tek yol kalır; yalnızca Jooble'a bağlı olanlar ("Jooble dolaylı" ve "+ Jooble" satırları) otomatik olarak manuel izleme listesine düşer; LinkedIn guest arama çalışıyorsa LinkedIn-only şirketler onunla izlenmeye devam eder.

### 2.1 Bankalar, fintech ve teknoloji iştirakleri (38)

| Şirket | Kategori | Kariyer URL | Platform | Toplama yöntemi | Öncelik | Güven |
|---|---|---|---|---|---|---|
| ING Türkiye | yabancı banka | ing.wd3.myworkdayjobs.com/ICSGBLCOR | Workday | JSON: `POST /wday/cxs/ing/ICSGBLCOR/jobs`, searchText=Istanbul, facet jobFamilyGroup=Tech/Data (38 ilan, ~29 teknoloji/veri); yedek **(doğrulanacak)**: careers.ing.com Radancy ilan sayfasında JSON-LD — Faz 1'de `script[type=application/ld+json]` varlığı fixture olarak kaydedilir, yoksa yedek = manuel izleme + Jooble şirket adı | P0 | yüksek |
| Citi Türkiye | yabancı banka | citi.wd5.myworkdayjobs.com/2 | Workday | Aynı Workday connector, facet Country=Türkiye (2 ilan, 0 yazılım) | P0 | yüksek |
| IBTech (QNB) | teknoloji iştiraki | ibtech.com.tr/career | özel site + açık JSON | `GET /api/HRApplication/GetJobOpportunityList` + `GetJobOpportunityDetail?oid=` (4 ilan, hepsi BT) | P0 | yüksek |
| Garanti BBVA | özel banka | kariyer.garantibbva.com.tr/tum-kariyer-firsatlari | özel site (.NET+React SSR) | HTML'e gömülü hydrate JSON parse (id, referenceId, companyId, name, workType); 20 ilan | P0 | yüksek |
| Garanti BBVA Teknoloji | teknoloji iştiraki | aynı portal, companyId=04 | aynı | Garanti connector, şirket filtresi (2 ilan, 2 yazılım/güvenlik) | P0 | yüksek |
| Kuveyt Türk | katılım bankası | katilbize.com/w/kt/ilan/site.aspx | özel site (WebForms) | Sunucu HTML: liste `?p=N`, detay `/w/kt/ilan/{ID}.JOB` (~24 ilan, 1 BT genç yetenek) | P0 | yüksek |
| Architecht (Kuveyt Türk) | teknoloji iştiraki | join.architecht.com/jobs | HRPeak | HRPeak connector: `/jobs` + `/{id}.job` (2 ilan: öğrenci programı + operasyon) | P0 | yüksek |
| Ziraat Teknoloji | teknoloji iştiraki | ziraatteknoloji.hrpeak.com/jobs | HRPeak | HRPeak connector (0 ilan; "yeni ilan çıktı" sinyali için değerli) | P0 | yüksek |
| Albaraka Türk | katılım bankası | albaraka.hrpeak.com/jobs | HRPeak | HRPeak connector (1 ilan) | P0 | orta |
| Vakıf Katılım | katılım bankası | vakifkatilim.bizdekariyer.com/jobs | HRPeak (Cloudflare) | HRPeak connector; challenge dönerse pasif (0 ilan) | P0 | yüksek |
| Emlak Katılım | katılım bankası | kariyer.aynicatialtinda.com.tr/jobs | HRPeak | HRPeak connector (0 ilan) | P0 | yüksek |
| Türkiye İş Bankası | özel banka | ik.isbank.com.tr/is-ilanlari-listesi | özel site (ASP.NET Core) | Sunucu HTML seçici; liste boş görüldü, yazılım ilanları Softtech'te | P1 | yüksek |
| Softtech (İş Bankası) | teknoloji iştiraki | career2.successfactors.eu/career?company=softtechya | SAP SuccessFactors (eski Career Portal) | **Üç katmanlı yedek** (kapsamdaki en büyük yazılım işvereni; Faz 2'den itibaren Kariyer.net günlük araması Softtech ilanlarını şirket adıyla yakalar): (1) Faz 4'te Playwright liste + detay (SF sitemap/JSON-LD varsa o tercih edilir); (2) Jooble şirket adı sorgusu "Softtech" (Faz 4'te LinkedIn guest arama aynı sorguyu dener); (3) manuel izleme listesinde haftalık hatırlatma (linkedin.com/company/softtech, Kariyer.net fpi=20630). (1) teknik olarak çalışmazsa kaynak (2)+(3) ile yaşar | P1 (doğrulanacak) | yüksek |
| Akbank | özel banka | kariyer.akbank.com/shared/advert-list | Angular SPA + api.akbank.com candidateportal (reCAPTCHA, LinkedIn OAuth) | **Tek yol:** `POST /advert/list` gövde şeması DevTools ile 1 saatte çıkarılır; reCAPTCHA olmadan çalışıyorsa JSON connector. reCAPTCHA/OAuth zorunlu görülürse veya gövde çıkarılamazsa kaynak P2'ye düşer, "+ Jooble" ile izlenir; **Playwright yolu yoktur** (reCAPTCHA) | P1 (doğrulanacak) | orta |
| Dünya Katılım | katılım bankası | bidunyakariyer.com/jobs | muhtemelen HRPeak | HRPeak connector ile probe | P1 (doğrulanacak) | düşük |
| Colendi | dijital banka/fintech | colendi.com/career | Next.js + headless CMS (cms.colendilabs.com 403) | Önce cms.colendilabs.com JSON ucuna doğrudan istek (gerekiyorsa sayfanın gönderdiği Origin/Referer başlıklarıyla); çalışırsa Playwright gerekmez. Çalışmazsa Playwright ile colendi.com/career sayfasının **kendi render'ı** | P2 (Faz 4, doğrulanacak) | orta |
| HSBC Türkiye | yabancı banka | mycareer.hsbc.com/en_GB/external | Avature | RSS `/SearchJobs/feed/` + Turkey filtresi (0 Türkiye yazılım ilanı); Faz 4 probe'unda RSS şeması fixture olarak kaydedilir | P2 | orta |
| Yapı Kredi Teknoloji | teknoloji iştiraki | kockariyerim.com/jobAd/list | Koç Kariyerim (ASP.NET) | Sunucu HTML, şirket=YKT filtresi (18 ilan, 0 YKT); seçiciler Faz 4 probe'unda; + Jooble şirket adı sorgusu "Yapı Kredi Teknoloji" | P2 | orta |
| VakıfBank | kamu bankası | vakifbank.com.tr/.../kariyer/bilgi-teknolojileri-pozisyonlari | özel CMS | Pozisyon tanımı sayfaları canlı ilan değil; "Bankacılık İlanları" sınav duyurusu PageHash takibi | P2 | yüksek |
| Ziraat Bankası | kamu bankası | ziraatbank.com.tr/.../acik-pozisyonlar | özel site (SharePoint) | PageHash duyuru takibi (canlı ilan yok, dönemsel toplu alım) | P2 | yüksek |
| Halkbank | kamu bankası | kariyer.halkbank.com.tr (AEM) → basvuru portalı | giriş duvarı | Portal taranmaz; tanıtım sitesi PageHash duyuru takibi | P2 | orta |
| Ziraat Katılım | katılım bankası | ziraatkatilim.com.tr/.../ziraat-katilimda-kariyer | özel site | PageHash duyuru takibi | P2 | orta |
| TEB | özel banka | group.bnpparibas/en/careers/all-job-offers/turkey; başvuru Oracle APEX giriş | BNP grup portalı (Akamai 403) | Ev IP'den probe; Akamai 403 ev IP'den de dönerse Jooble dolaylı | P2 (doğrulanacak) | orta |
| QNB | özel banka | qnbkariyer.com | bilinmiyor (proxy engelledi) | Ev IP'den probe; HTML/JSON-LD; BT ilanları IBTech'te | P2 (doğrulanacak) | orta |
| Yapı Kredi | özel banka | kariyerim.yapikredi.com.tr | JS + WAF (503) | P2, taranmaz (WAF challenge; aşılmaya çalışılmaz, bakım maliyeti); YKT satırı + Jooble | P2 | düşük |
| DenizBank | özel banka | basvuru.denizbank.com (login.aspx) | giriş duvarı | Taranmaz; Jooble dolaylı; BT Intertech'te | P2 | orta |
| Şekerbank | özel banka | kariyer.sekerbank.com.tr/ords (APEX giriş) | giriş duvarı | Taranmaz; Jooble dolaylı | P2 | orta |
| Anadolubank | özel banka | Kariyer.net | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Burgan Bank | yabancı banka | kariyer.net/firma-profil/burgan-bank-turkiye | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| ICBC Turkey | yabancı banka | Kariyer.net + Yenibiriş | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | yüksek |
| Fibabanka | özel banka | linkedin.com/company/fibabanka/jobs | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble şirket adı; başarısızsa manuel izleme | P2 | orta |
| Odeabank | özel banka | LinkedIn / Kariyer.net | LinkedIn-only | Kariyer.net günlük arama (şirket adı eşlemesi) + LinkedIn guest arama (P2 deneme) + Jooble; başarısızsa manuel izleme | P2 | orta |
| Türkiye Finans | katılım bankası | linkedin.com/company/turkiyefinans/jobs | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble şirket adı; başarısızsa manuel izleme | P2 | orta |
| Intertech (DenizBank) | teknoloji iştiraki | linkedin.com/company/intertechteyasam/jobs | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble şirket adı; başarısızsa manuel izleme | P2 | orta |
| Hayat Finans | dijital banka/fintech (Notes: katılım) | tr.linkedin.com/company/hayatfinanstr/jobs | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble; başarısızsa manuel izleme | P2 | yüksek |
| Enpara | dijital banka/fintech | yenibiris.com/is-ilanlari?q=enpara | Yenibiriş-only | Manuel izleme + Jooble (Yenibiriş 403, taranmaz) | P2 | orta |
| Papara | dijital banka/fintech | kariyer sayfası yok | bilinmiyor | Jooble dolaylı (işe alım durumu belirsiz) | P2 (doğrulanacak) | düşük |
| Getir Finans | dijital banka/fintech | kariyer sayfası bulunamadı | bilinmiyor | Jooble dolaylı | P2 (doğrulanacak) | düşük |

### 2.2 Sigorta, emeklilik, reasürans ve insurtech (41)

| Şirket | Kategori | Kariyer URL | Platform | Toplama yöntemi | Öncelik | Güven |
|---|---|---|---|---|---|---|
| AXA Sigorta | hayat dışı | careers.axa.com/careers-home/jobs?lang=tr-TR | iCIMS Attract | JSON: `GET /api/jobs?location=Türkiye&page=N`, `categories[].name` ile BT ipucu (22 ilan, 2 BT) | P0 | yüksek |
| AXA Hayat ve Emeklilik | hayat ve emeklilik | aynı portal | iCIMS Attract | Aynı connector; hayat tarafına özel ayrım API'de görülmedi | P0 | orta |
| Bupa Acıbadem Sigorta | sağlık sigortası | elvh.fa.em2.oraclecloud.com/.../sites/CX_2001 | Oracle Recruiting Cloud | JSON: `recruitingCEJobRequisitions?finder=findReqs;siteNumber=CX_2001` (1 ilan; LinkedIn'de Veri Ambarı Uzmanı + Agentic AI Engineer görüldü → ikinci siteNumber araştırılacak); yedek **(doğrulanacak)**: CandidateExperience ilan sayfasında JSON-LD — Faz 1'de `script[type=application/ld+json]` varlığı fixture olarak kaydedilir, yoksa yedek = manuel izleme + Jooble şirket adı | P0 (doğrulanacak) | yüksek |
| Garanti BBVA Emeklilik | hayat ve emeklilik | kariyer.garantibbva.com.tr (grup portalı) | Garanti gömülü JSON | Garanti connector, companyId filtresi (1 ilan) | P0 | orta |
| Allianz Sigorta | hayat dışı (yabancı sermayeli) | careers.allianz.com | SAP SF Career Site Builder (URL kalıbından) | sitemap.xml + `/job/...` detay JSON-LD, Istanbul filtresi | P1 (doğrulanacak) | orta |
| Allianz Yaşam ve Emeklilik | hayat ve emeklilik | aynı portal | SAP SF CSB | Aynı connector, işveren alanı filtresi | P1 (doğrulanacak) | orta |
| Mapfre Sigorta | hayat dışı | jobs.mapfre.com/?locale=en_US | SuccessFactors (URL kalıbından, tahmin) | SF-sitemap connector probe | P2 (doğrulanacak) | orta |
| Sompo Teknoloji | teknoloji iştiraki (sigorta) | LinkedIn | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble şirket adı; başarısızsa manuel izleme (4 BT ilanı LinkedIn'de) | P2 | orta |
| MetLife Emeklilik ve Hayat | hayat ve emeklilik | jobs.metlife.com | bilinmiyor (proxy engelledi) | Ev IP'den ATS tespiti; LinkedIn guest arama (P2 deneme) + Jooble şirket adı; başarısızsa manuel izleme (~3-4 BT ilanı LinkedIn'de) | P2 (doğrulanacak) | düşük |
| AgeSA | hayat ve emeklilik | agesa.com.tr (doğrulanamadı) | Kariyer.net + LinkedIn | Kariyer.net günlük arama + Jooble yedek; LinkedIn guest arama (P2 deneme) ek yol (~2 BT) | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| Anadolu Hayat Emeklilik | hayat ve emeklilik | anadoluhayat.com.tr | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble şirket adı; başarısızsa manuel izleme (1 yazılım ilanı) | P2 | orta |
| Eureko Sigorta | hayat dışı | eurekosigorta.com.tr | Kariyer.net + LinkedIn | Kariyer.net günlük arama + Jooble yedek; LinkedIn guest arama (P2 deneme) ek yol (2 data governance) | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Türkiye Sigorta | hayat dışı | turkiyesigorta.com.tr/hakkimizda/insan-kaynaklari | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| Türkiye Hayat Emeklilik | hayat ve emeklilik | ortak İK sayfası | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| Anadolu Sigorta | hayat dışı | anadolusigorta.com.tr/insan-kaynaklari/is-basvurulari | Kariyer.net + Youthall | Kariyer.net günlük arama + Jooble yedek; Youthall probe (Faz 4) başarılıysa Youthall | P1 (Kariyer.net connector'ıyla, Faz 2) | yüksek |
| Aksigorta | hayat dışı | aksigorta.com.tr/hakkimizda/insan-kaynaklari | Kariyer.net + LinkedIn | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | yüksek |
| Sompo Sigorta | hayat dışı | somposigorta.com.tr/insan-kaynaklari | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| HDI Sigorta | hayat dışı | hdisigorta.com.tr (yol doğrulanamadı) | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Ray Sigorta | hayat dışı | raysigorta.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek (şirket adı sorgusu; 1 BI ilanı LinkedIn'de) | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Zurich Sigorta | hayat dışı | zurichsigorta.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Groupama Sigorta | hayat dışı | groupama.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Unico Sigorta | hayat dışı | unicosigorta.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| QNB Sigorta | hayat ve emeklilik | qnbsigorta.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| Türk Reasürans | reasürans | turkre.com | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| Sigortam.net | insurtech | sigortam.net/is-basvurusu | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek (şirket adı sorgusu; 1 data ilanı) | P1 (Kariyer.net connector'ıyla, Faz 2) | orta |
| Neova Katılım Sigorta | katılım sigortası | neova.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek (Neova Kampüs BT stajı Genç Yetenek) | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Katılım Emeklilik | katılım sigortası | katilimemeklilik.com.tr/en/about-us/human-resources | bilinmiyor | Ev IP'den probe; Jooble | P2 (doğrulanacak) | düşük |
| Bereket Sigorta | katılım sigortası | bereket.com.tr | bilinmiyor | Jooble dolaylı | P2 (doğrulanacak) | düşük |
| BNP Paribas Cardif | hayat ve emeklilik | group.bnpparibas/en/careers | BNP grup portalı (Akamai) | TEB ile aynı koşullu connector | P2 (doğrulanacak) | düşük |
| HDI Fiba Emeklilik | hayat ve emeklilik | fibaemeklilik.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Milli Reasürans | reasürans | millire.com | LinkedIn-only | LinkedIn guest arama (P2 deneme) + Jooble; başarısızsa manuel izleme | P2 (doğrulanacak) | düşük |
| Doğa Sigorta | hayat dışı | dogasigorta.com | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Quick Sigorta | hayat dışı | quicksigorta.com | bilinmiyor | Jooble dolaylı | P2 (doğrulanacak) | düşük |
| Türk Nippon Sigorta | hayat dışı | turknippon.com | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Ankara Sigorta | hayat dışı | ankarasigorta.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Magdeburger Sigorta | hayat dışı | magdeburger.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Koru Sigorta | hayat dışı | korusigorta.com.tr | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Orient Sigorta | hayat dışı | orientsigorta.com.tr | Kariyer.net + Secretcv profili | Kariyer.net günlük arama + Jooble yedek + Secretcv (P1) | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Ethica Sigorta | hayat dışı | ethicasigorta.com | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Koalay.com | insurtech | koalay.com | Kariyer.net kurumsal portal | Kariyer.net günlük arama + Jooble yedek | P1 (Kariyer.net connector'ıyla, Faz 2) | düşük |
| Tamamlıyo | insurtech | tamamliyo.com | bilinmiyor | Jooble dolaylı | P2 (doğrulanacak) | düşük |

### 2.3 Toplayıcı ve dolaylı kaynaklar

| Kaynak | Platform | Toplama yöntemi | Öncelik | Güven |
|---|---|---|---|---|
| Jooble | resmi REST API (orta güven: resmi sayfa açılamadı, ikincil kaynaklar) | `POST https://jooble.org/api/<key>`, gövde yalnızca `keywords` + `location` (şirket/sektör filtresi yok, açıklamalar kısaltılmış, link kaynak sayfaya); sorgu matrisi 16 anahtar kelime + 13 şirket adı = **29 sorgu/gün** (Bölüm 7.2), yalnızca sabah turu | P1 yedek (Kariyer.net araması engellenirse veya Kariyer.net'te olmayan ilanlar için) — **Faz 0'da API anahtarı + örnek sorgu ile doğrulanacak** | orta |
| Secretcv | kendi sitesi, JSON-LD var, robots açık | Sektör/pozisyon landing ve arama sayfaları (banka/sigorta + yazılım sorguları) → ilan linkleri → detay JSON-LD; 1 istek/3 sn | P1 (Faz 3) | yüksek |
| LinkedIn (jobs-guest arama) | giriş gerektirmeyen HTML uç | `GET linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=&location=`; günde 1 tur, az sayıda sorgu (LinkedIn-only şirket adları); 429 alırsa sıklık düşürülür ya da bırakılır | P2 deneme (Faz 4; teknik risk: 429) | düşük |
| Kariyer.net | Araştırmada (sandbox'tan) PerimeterX 403; 28.11.2026 erişim testinde kullanıcı makinesinden düz GET 200 ve gerçek liste (53 ilan linki) → önce httpx, engellenirse Playwright | Playwright + kalıcı Chromium profili (giriş gerekmez; engellenirse kullanıcı bir kez elle giriş yapar): sabah turunda "yazılım/software/developer" + "bugünün ilanları" araması (3 sayfa yüklemesi), şirket listesi/sektör regex filtresi, yalnızca eşleşen ilanların detayı (JSON-LD varsa oradan), ≤ 15 sayfa/gün (Bölüm 7.2) | P0 (Faz 2, doğrulanacak) | orta (Faz 2 ilk gününde doğrulanacak) |
| Youthall | bilinmiyor | Genç Yetenek ilanları için ev IP'den probe (HTML/JSON-LD); bot koruması dönerse bırakılır | P2 (Faz 4, doğrulanacak) | düşük |
| techcareer.net | Next.js (Kariyer.net grubu) | Ev IP'den sitemap-jobs.xml/JSON-LD/bot koruması probe'u sonrası karar | P2 (doğrulanacak) | düşük |

**Araştırma verisinde düzeltilen/işaretlenen noktalar:**
- Allianz Sigorta "yabancı banka" etiketliydi → yabancı sermayeli hayat dışı sigorta. Sompo Teknoloji "dijital banka/fintech" → teknoloji iştiraki. Neova, Bereket, Katılım Emeklilik "katılım bankası" → katılım sigortası. Planda düzeltildi.
- İlan siteleri araştırması "Albaraka Tech Global" adını anıyor; banka listesinde böyle bir iştirak yok → **doğrulanacak**, doğrulanamazsa kaynak listesine girmez.
- Sigorta araştırmasındaki LinkedIn jobs-guest sorguları araştırma anlık görüntüsüdür; aynı uç üründe P2 deneme olarak kullanılır (Bölüm 3, Faz 4).
- Architecht "tüm ilanlar BT" değildir (mevcut ilanlar öğrenci programı + operasyon); kaynak bonusu almaz.
- Bupa Acıbadem Oracle ucu 1 ilan dönerken LinkedIn'de 2 yazılım/veri ilanı var → ikinci siteNumber veya doğrudan LinkedIn yayını olabilir; fark izleme notuna yazılır.

---

## 3. İlan Sitelerinin Rolü

**Karar: Şirketlerin kendi kariyer sayfaları/ATS'leri birincil kaynaktır (en güncel, en yapılandırılmış). Kendi sitesi taranamayan, Kariyer.net kurumsal portalı olan şirketler için Kariyer.net günlük araması birincil, Jooble yedektir; diğer ilan siteleri tamamlayıcıdır.**

| Site | Karar | Gerekçe |
|---|---|---|
| **Jooble** | **Kullanılacak (P1 yedek, orta güven — Faz 0'da doğrulanacak)** | Araştırmada ilan dışa veren tek resmi, ücretsiz API olarak görünüyor; ancak resmi sayfa açılamadı, API bilgisi ikincil kaynaklardan (POST `/api/<key>`, yalnızca `keywords`+`location`, şirket/sektör filtresi yok, açıklamalar kısaltılmış). **Rolü:** Kariyer.net araması engellenirse veya Kariyer.net'te olmayan ilanlar için yedek; LinkedIn-only şirketleri `source/link` ile dolaylı getirir. **Doğrulama:** Faz 0 erişim testinde (Bölüm 16, iş 1) anahtar alınır, "yazılım banka" ve "Softtech" örnek sorguları çalıştırılır, `company/source/link` alanlarının geldiği fixture olarak kaydedilir. **Doğrulanamazsa veya anahtar 2 hafta içinde gelmezse:** yedek yok; Kariyer.net araması tek yol kalır. Yalnızca Jooble'a bağlı "Jooble dolaylı"/"+ Jooble" satırları manuel izleme listesine düşer (LinkedIn-only olanlar LinkedIn guest arama çalışıyorsa onunla izlenmeye devam eder). |
| **Kariyer.net** | **Kullanılacak (P0, Faz 2)** | Günlük sektör taraması: `/is-ilanlari/bankacilik` ve `/is-ilanlari/sigortacilik` sayfaları `?cp=N` ile sayfalanarak (sektör başına ≤ 8 sayfa) önce httpx ile çekilir (28.11.2026 testi: düz GET 200, PerimeterX yok; `?kw=` anahtar kelime araması ise PerimeterX tetikliyor, kullanılmaz), engellenirse Playwright + kalıcı profil; ilanlar başlık taksonomisiyle (yazılım) ve şirket listesi/regex ile ayıklanır, ≤ 15 sayfa/gün (Bölüm 7.2). Doğrudan HTTP PerimeterX nedeniyle kapalı kalır. Engellenirse: kullanıcı profile bir kez elle giriş yapar; yine engellenirse Jooble yedek. |
| **Google for Jobs (SERP API)** | **Kullanılmayacak (ücretli)** | Kullanıcı kararı: ücretli servis yok. Kariyer.net-only şirketler Kariyer.net günlük aramasıyla izlenir. |
| **Secretcv** | **Kullanılacak (P1)** | JSON-LD var, robots açık, bot koruması tetiklenmedi → doğrudan kaynak. Faz 3'te JSON-LD connector: banka/sigorta + yazılım arama/landing sayfaları, detayda JSON-LD; 1 istek/3 sn. |
| **Yenibiriş** | **Kullanılmayacak** | Tüm isteklere 403 (teknik engel) → kapsam dışı. |
| **LinkedIn** | **P2 deneme (teknik risk: 429)** | Giriş gerektirmeyen jobs-guest arama ucu (`/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=&location=`) Faz 4'te denenir: günde 1 tur, az sayıda sorgu (LinkedIn-only şirket adları); 429 alırsa sıklık düşürülür ya da bırakılır. LinkedIn-only şirketler için yedek: Jooble şirket adı + manuel izleme listesi. |
| **Indeed / Glassdoor** | **Kullanılmayacak** | API yok, bot koruması; katma değer düşük. |
| **Youthall** | **P2 probe (Faz 4)** | Teknik durum bilinmiyor; Genç Yetenek ilanları için ev IP'den probe (HTML/JSON-LD). Bot koruması dönerse bırakılır, genç yetenek programları Kariyer.net araması ve Jooble ile dolaylı. |
| **Eleman.net / Toptalent / kodilan** | **Kullanılmayacak** | Hacim ve uygunluk düşük. |
| **techcareer.net** | **P2, doğrulanacak** | Banka BT iştirakleri için uygun; Kariyer.net grubu (PerimeterX olası). Ev IP'den probe sonrası karar. |
| **BDDK/TBB/TSB, Fintech İstanbul** | **İlan kaynağı değil** | Yalnızca BDDK bilişim kadro duyuruları için PageHash (P2). |

---

## 4. Mimari

Tek paket (`jobwatch/`), tek runtime (Python 3.12), tek veritabanı dosyası (SQLite); her şey bir Windows makinede.

```
┌───────────────────────────────────────────────────────────────────┐
│ Zamanlayıcı: Windows Görev Zamanlayıcı (tüm fazlarda)             │
│  `uv run jobwatch run` 06:30 (Kariyer.net araması dahil) ve 22:00 │
│  Faz 4 (Softtech/Colendi): `jobwatch run --kind playwright` 05:30 │
│  `uv run jobwatch health --notify` 07:30; Streamlit "At logon"    │
└──────────────┬────────────────────────────────────────────────────┘
               ▼
┌───────────────────────────────────────────────────────────────────┐
│ Connector katmanı (jobwatch/connectors)                           │
│  JobSourceConnector Protocol: probe() → fetch() (List+Detail)     │
│  Workday | Oracle | iCIMS | IBTech | GarantiEmbeddedJson |        │
│  ServerHtml (Katilbize, HRPeak) | Jooble | JsonLd |               │
│  KariyerNetSearch (Playwright, kalıcı profil; Faz 2) |            │
│  [SfSitemap, JsRender, LinkedInGuest, Rss, PageHash] [ ]=Faz 4+   │
│  Ortak: PoliteClient (httpx+aiolimiter+tenacity, devre kesici)    │
│  + SchemaGuard + fixture testi (pytest + respx)                   │
└──────────────┬────────────────────────────────────────────────────┘
               ▼ RawJob
┌───────────────────────────────────────────────────────────────────┐
│ Normalizasyon (jobwatch/core)                                     │
│  Türkçe küçük harf, diakritik katlama, şirket/şehir kanonik ad,   │
│  ATS alanlarından uzaktan/maaş/teknoloji etiketi                  │
└──────────────┬────────────────────────────────────────────────────┘
               ▼
┌───────────────────────────────────────────────────────────────────┐
│ Sınıflandırma: TitleLabelCache → kural (taksonomi+negatif+kıdem)  │
│  → belirsiz ise [Faz 3] Claude Haiku → üç kademeli güven          │
└──────────────┬────────────────────────────────────────────────────┘
               ▼
┌───────────────────────────────────────────────────────────────────┐
│ Tekilleştirme+değişiklik: kaynak+ID → CrossKey → JobPostingSource │
│  → ContentHash diff → durum makinesi (new/active/suspected/closed)│
└──────────────┬────────────────────────────────────────────────────┘
               ▼
┌───────────────────────────────────────────────────────────────────┐
│ SQLite `jobwatch.db` (SQLAlchemy 2.0 + Alembic; FTS5 `job_fts`):  │
│ Company, Source, JobPosting, JobPostingSource, JobChange,         │
│ Classification, TitleLabelCache, SavedSearch, Alert, CrawlRun,    │
│ CrawlError, SourceHealthDaily                                     │
└──────────────┬────────────────────────────────────────────────────┘
               ▼
┌─────────────────────────────┐   ┌─────────────────────────────────┐
│ Panel: Streamlit (8501)     │   │ Bildirim                        │
│ SQLite'ı doğrudan okur      │   │  MVP: sabah e-posta özeti       │
│ "Şimdi tara"/"Probe" →      │   │       (smtplib)                 │
│ subprocess `jobwatch run`   │   │  Faz 3: Telegram anlık (httpx)  │
│ açık tur varsa uyarı        │   │  Faz 5: Teams Workflows (httpx) │
└──────────────┬──────────────┘   └─────────────────────────────────┘
               ▼
┌───────────────────────────────────────────────────────────────────┐
│ Streamlit sayfaları: Bugün | Tüm ilanlar | Detay | Gözden geçir | │
│ Kaynak sağlığı (+Model sağlığı kartı) |                           │
│ Şirketler (+izleme listesi) | Kaydedilmiş aramalar                │
└───────────────────────────────────────────────────────────────────┘
```

**MVP süreç modeli (karar):** İki ayrı süreç, tek veritabanı dosyası; ayrı API yok.
- **`jobwatch run`** — typer CLI; Görev Zamanlayıcı tarafından `uv.exe` ile tetiklenir (`uv run --frozen jobwatch run`, `uv run --frozen jobwatch run --source <key>`), tur bitince kapanır. Diğer komutlar: `jobwatch probe <key>`, `jobwatch health [--notify]`; Faz 4'te `jobwatch run --kind playwright` (yalnızca Softtech/Colendi; Kariyer.net günlük araması `Source.Kind=Aggregator` olduğundan normal 06:30 turunun içinde koşar). `jobwatch probe <key>` CrawlRun açmaz, tur kilidine takılmaz, ProbeResult panelde doğrudan gösterilir.
- **`.venv\Scripts\pythonw.exe -m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501`** — panel (localhost:8501, yalnızca localhost; pythonw = konsol penceresi yok); SQLite dosyasını doğrudan okur. Kullanıcı oturumunda çalışır; ayrı bir Görev Zamanlayıcı görevi ("At logon", yalnızca kullanıcı oturum açtığında, "görev başarısız olursa 1 dk sonra yeniden başlat") onu ayakta tutar. Elle başlatma yok.
- **"Şimdi tara" / "Probe" butonları:** "Şimdi tara" için panel önce SQLite'taki açık `CrawlRun` kaydını kontrol eder (açık tur varsa **"tur zaten çalışıyor"** uyarısı gösterir, runner başlatılmaz); yoksa aynı kullanıcı hesabıyla `subprocess.Popen([sys.executable, "-m", "jobwatch", "run"], cwd=proje kökü)` ile runner'ı başlatır (ek yetki gerekmez) ve `CrawlRun.Id`'yi gösterir; panel durumu `CrawlRun` satırını yeniden sorgulayarak izler. "Probe" aynı yolla `[..., "probe", "<key>"]` çalıştırır, kilide bakmaz. Runner da başlangıçta aynı kilidi SQLite'ta alır (ikinci koruma): `BEGIN IMMEDIATE` yalnızca "açık CrawlRun var mı, yoksa yeni satır ekle" adımını atomik yapan kısa işlemdir ve hemen commit edilir; kaynak başına yazımlar ayrı kısa işlemlerdir; `FinishedAt` boş ve `StartedAt` 3 saatten eski CrawlRun satırı Faz 1'den itibaren `aborted` sayılır ve kilit saymaz. Görev Zamanlayıcı görevleri "zaten çalışıyorsa yeni örnek başlatma" ayarıyla kurulur.
- **Çalışma dizini:** Her Görev Zamanlayıcı görevinde "Başlangıç yeri" = proje kökü (ör. `C:\jobwatch`); program tam yol `%USERPROFILE%\.local\bin\uv.exe`, argüman `run --frozen jobwatch run`; `.env` (pydantic-settings `env_file`), `jobwatch.db`, `logs/`, `backups/` proje köküne göre çözülür; panelin `Popen` çağrısı `cwd=proje kökü` verir.
- **Faz 3:** 26 saat kuralının Telegram'a bağlanması + Streamlit durum kartı iyileştirmesi + tur kilidi/yeniden deneme iyileştirmeleri (Bölüm 10).

**Veri akışı (bir tarama turu):** CrawlRun aç → her aktif Source için devre kesici kapalıysa `probe()` (1 istek: erişim + şema) → başarılıysa `fetch()` → RawJob listesi → SchemaGuard (beklenen alanlar, minimum öğe, medyan tabanlı sıfır kontrolü) → normalize → sınıflandır → mevcut kayıtla eşle (yeni/güncellendi) → tur `IsComplete` ve anomalisiz ise görülmeyenlerin `MissCount`'u artır → kapanış doğrula → `CrawlRun`'ı sayılarla kapat → `SourceHealthDaily` güncelle → özet bildirimi gönder.

---

## 5. Teknoloji Yığını

| Katman | Seçim | Gerekçe |
|---|---|---|
| Runtime | **Python 3.12** | Kazıma ve veri işleme ekosistemi bu iş için en geniş olan dil (httpx, Playwright, selectolax, rapidfuzz, anthropic SDK hazır); tek kişilik araçta az kodla çok iş. |
| Paket/ortam | **`uv`** (pyproject.toml, uv.lock); modeller ve ayarlar **pydantic v2 + pydantic-settings** (.env) | Tek komutla kurulan, kilitli bağımlılıklar; RawJob ve ayar doğrulaması tip güvenli. |
| Çalıştırma | **typer CLI** (`jobwatch run`, `run --source <key>`, `probe <key>`, `health [--notify]`) + **Windows Görev Zamanlayıcı** (tüm fazlarda; Bölüm 4 süreç modeli, Bölüm 10 görev listesi) | Servis/daemon yok; tur bitince süreç kapanır. "Zaten çalışıyorsa yeni örnek başlatma" + SQLite'ta kısa bir `BEGIN IMMEDIATE` işlemiyle alınan açık-`CrawlRun` kilidi (Bölüm 4) çift koruma. |
| HTTP | **`PoliteClient`**: `httpx[http2]` AsyncClient + tenacity (retry 3, jitter, `Retry-After`) + aiolimiter (host başına hız sınırı); devre kesici (CircuitState, 3 ardışık hata → Open 24 saat, 2 tur) aynı sınıfta | Kaynakların çoğu JSON; ağır scraping çerçevesi gereksiz. |
| HTML/JSON-LD/RSS | **selectolax** (CSS seçici) + `json` ile `script[type=application/ld+json]`; RSS için **feedparser** | Hızlı, bağımlılığı az; tek HTML kütüphanesi yeter. |
| JS-render | **playwright** (Python) Kariyer.net günlük araması (kalıcı Chromium profili, Faz 2) ile Softtech ve Colendi (CMS ucu doğrudan çalışmazsa; Faz 4) için (Akbank'ta Playwright yolu yok, Bölüm 2.1); Softtech/Colendi: tek Chromium, 3 context (05:30), görsel/font engelli; Kariyer.net: `launch_persistent_context` ile ayrı kalıcı-profil tarayıcısı, tek context (06:30 turu), gerçek tarayıcı görünümü için engellemesiz; kurulum `uv run playwright install chromium`, sürüm uv.lock ile sabit | Kariyer.net için Faz 2'de kurulur; Softtech/Colendi Faz 4. |
| Veritabanı | **SQLite** (tek dosya `jobwatch.db`, WAL modu; her iki süreç bağlantı açılışında `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000`) + **SQLAlchemy 2.0** + **Alembic**; tam metin arama **FTS5** external-content sanal tablosu `job_fts` (`content='JobPosting'`; tokenizer unicode61 + remove_diacritics 2; Türkçe İ/ı için Python'da katlanmış `TitleNorm` ve `DescriptionNorm` sütunları da indekslenir) | Tek kullanıcı için SQLite yeterli; sunucu yok, yedek = dosya kopyası; PostgreSQL gerekmez. Fuzzy eşleme uygulama katmanında. |
| Arayüz | **Streamlit** çok sayfalı uygulama (localhost:8501); SQLite'ı doğrudan okur, ayrı API yok; Gözden geçir kısayolları `streamlit-shortcuts` bileşeni | Tablo/filtre/kart ekranları için en az kodla panel; tek kullanıcıya yeter. Kısayollar yetmezse Faz 5 seçeneği: FastAPI + HTMX sayfası. |
| Sınıflandırma | Kural motoru (Python, `taxonomy.json`) + Faz 3'te **Claude Haiku** (anthropic Python SDK; JSON şema/tool-use ile yapılandırılmış çıktı, Batch API, TitleLabelCache) | 10k ilan/ay ≈ $1; önemli olan tekrarlanabilirlik. |
| Tekilleştirme | **rapidfuzz** (Jaro-Winkler) + **`simhash`** paketi | Uygulama katmanında; veritabanı eklentisi gerekmez. |
| Test | **pytest + respx** (httpx mock) + kaydedilmiş gerçek HTTP yanıtı fixture'ları (her connector için `tests/fixtures/<connector>/list.json / detail.html`; Playwright testleri `page.route()` ile kaydedilmiş HTML'i sunar ya da `page.set_content(fixture_html)` ile parse fonksiyonunu test eder) | Kaynak yapısı değişince test kırılır; connector başına ≤1 saat ek maliyet. |
| Loglama | **loguru** → günlük döner dosya (14 gün) + CrawlError tablosu | Başta dosya yeter. |
| Bildirim | stdlib **`smtplib` + `email`** (HTML özet) → Faz 3 Telegram Bot API'ye httpx ile `sendMessage` (ayrı bot süreci yok) → Faz 5 Teams Workflows webhook'a httpx POST (Office 365 Connectors Mayıs 2026'da kapandı) | Ek bağımlılık yok. |
| Kullanılmayacaklar | .NET (ekosistem ince, Scrapy/Crawlee dengi yok), Node/Crawlee (veri işleme tarafı zayıf), Scrapy (kaynaklar JSON ağırlıklı, çerçeve gereksiz), n8n/Apify/Browse AI (dedup ve sınıflandırma mantığını taşıyamıyor), SQL Server/PostgreSQL (tek kullanıcı için ağır) | |

---

## 6. Veri Modeli

Şema SQLAlchemy 2.0 modelleri olarak tanımlanır ve Alembic migration'larıyla yönetilir (`jobwatch/db`); tek dosya `jobwatch.db`, WAL modu. Her iki süreç bağlantı açılışında `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000`; WAL'da okuma bloklanmaz, yazımlar kısa işlem olduğundan 5 sn bekleme yeter. Plandaki PascalCase alan adları okunabilirlik içindir; Python'da alan ve DB sütun adları snake_case'tir (`is_complete`, `external_id`), alias yok.

**Company** — `Id`, `Name`, `CanonicalName`, `Group`, `Category` enum (`kamu_bankasi` | `ozel_banka` | `katilim_bankasi` | `yabanci_banka` | `dijital_banka_fintech` | `teknoloji_istiraki` | `hayat_disi` | `hayat_emeklilik` | `katilim_sigortasi` | `saglik_sigortasi` | `reasurans` | `insurtech`; Bölüm 2 tablolarındaki etiketlerle birebir: kamu bankası, özel banka, katılım bankası, yabancı banka, dijital banka/fintech, teknoloji iştiraki, hayat dışı, hayat ve emeklilik, katılım sigortası, sağlık sigortası, reasürans, insurtech; Hayat Finans = `dijital_banka_fintech` + `Notes="katılım"`), `ParentCompanyId`, `IsWatchOnly` (manuel izleme listesi), `LinkedInUrl`, `KariyerNetProfileUrl`, `LastManualCheckAt`, `Notes`.

**Source** — `Id`, `CompanyId` (null = toplayıcı), `Key` (`workday:ing:ICSGBLCOR`), `Kind` (JsonApi | EmbeddedJson | ServerHtml | JsonLd | SfSitemap | Rss | Playwright | Aggregator (Jooble, LinkedIn guest, Kariyer.net günlük arama — connector Playwright kullanır ama sabah turunda koşar) | PageHash), `ConnectorType`, `BaseUrl`, `ConfigJson`, `SchemaExpectationJson` (zorunlu alanlar, min öğe), `RateLimitPerSec`, `Priority`, **`Confidence`** (araştırma güveni), **`Notes`** (serbest not: probe sonucu, endpoint gözlemi, deneme kararı), `IsActive`, `MissThresholdN`, **`CircuitState`** (Closed/Open/HalfOpen), `CircuitOpenedAt`, `ConsecutiveFailures`, `LastSuccessAt`, `LastItemCount`, `BaselineItemCountMedian7d`.

**JobPosting** — `Id`, `CompanyId`, `PrimarySourceId`, `CrossKey` (SHA-256(şirket|başlık|şehir)), `Title`, `TitleNorm`, `City`, `CityNorm`, `WorkplaceType` (onsite | hybrid | remote | unknown), `SalaryMin/Max/Currency`, `Url`, `ApplyUrl`, `PostedAt`, `ValidThrough`, `FirstSeenAt`, `LastSeenAt`, `Status` (new | active | suspected | closed), `ClosedAt`, `CloseReason`, `ContentHash`, `SimHash64`, `Description` (ilan tam metni; kalıcı), `DescriptionNorm` (TitleNorm gibi Python'da katlanmış kopya; `job_fts` ve `ContentHash` için), `Summary` (≤2 cümle, kendi üretimimiz), `TechTagsJson`, `MissCount`, `IsSeenByUser`, `UserMark` (none | applied | not_interested), `DuplicateCandidateOfId` ("muhtemel kopya"; otomatik birleştirme yok).

**JobPostingSource** — `JobPostingId`, `SourceId`, `ExternalId`, `Url`, `FirstSeenAt`, `LastSeenAt`; `(SourceId, ExternalId)` unique. Aynı ilanın birden çok kaynakta (IBTech API + Jooble) görülmesi.

**JobChange** — `Id`, `JobPostingId`, `CrawlRunId`, `ChangeType` (created | updated | suspected | closed | reopened | merged | split), `FieldDiffsJson`, `OccurredAt`, `NotifiedAt`. Süresiz tutulur.

**Classification** — `Id`, `JobPostingId`, `IsSoftware`, `Ring` (core | it_adjacent | none), `Category` (developer_general | backend | frontend | fullstack | mobile | devops | cloud | data_eng | data_science | qa | architect | security | dba | sysadmin | ba_it | product | agile | erp_bi_rpa | management | young_talent | other — Bölüm 8'deki 19 kategori + genç yetenek + other), `Seniority` (intern | junior | mid | senior | lead | management | unknown), `Method` (cache | rule | llm | manual), `Score`, `Confidence` (0-1), `MatchedKeywordsJson`, `LlmPromptVersion`, `ReviewStatus` (none | pending | approved | corrected), `IsCurrent`.

**TitleLabelCache** — `TitleNorm` (PK), `ClassificationJson`, `Method`, `HitCount`, `ManualCount`, `UpdatedAt`. Aynı normalize başlık bir daha LLM'e sorulmaz; manuel düzeltme anında yansır; `ManualCount ≥ 3` aynı etiketle → "kurala ekle" önerisi.

**SavedSearch** — `Id`, `Name`, `FilterJson`, `Channel` (email | telegram | teams), `Frequency` (instant | daily | weekly), `LastRunAt`, `IsDefault`.

**Alert** — `Id`, `SavedSearchId`, `JobPostingId`, `Type` (new_job | updated_job | uncertain_job | source_failed | zero_results | structure_changed | circuit_open | run_overdue | watch_reminder | page_changed), `Channel`, `Payload`, `SentAt`, `DeliveryStatus`.

**CrawlRun** — `Id`, `StartedAt`, `FinishedAt`, `Trigger`, `SourcesTotal`, `SourcesFailed`, `Fetched`, `New`, `Updated`, `Closed`, `DurationMs`.

**CrawlError** — `Id`, `CrawlRunId`, `SourceId`, `Phase` (probe | list | detail | normalize | classify), `HttpStatus`, `ErrorType` (http | parse | structure_changed | zero_results | timeout | rate_limited | forbidden | browser), `Message`, `Url`, `OccurredAt`.

**SourceHealthDaily** — `SourceId`, `Date`, `Runs`, `Successes`, `AvgItems`, `P95DurationMs`, `ErrorRate`, `AnomaliesJson`.

**job_fts** (FTS5 external-content sanal tablosu: `content='JobPosting', content_rowid='Id'`) — sütunlar `Title`, `Summary`, `Description`, `TitleNorm`, `DescriptionNorm`; tokenizer `unicode61 remove_diacritics 2`; `JobPosting` INSERT/UPDATE/DELETE tetikleyicileri yalnızca kopyalar (SQL tetikleyicisi Türkçe katlamayı hesaplayamaz; `TitleNorm`/`DescriptionNorm` Python'da üretilip satırla birlikte yazılır). Arama metni de aynı Python katlamasından geçirilir (Bölüm 8 normalize).

İndeksler: `JobPostingSource(SourceId, ExternalId)` unique; `JobPosting(CrossKey)`, `(Status, LastSeenAt)`; tam metin arama `job_fts` (FTS5; Türkçe ve ASCII'ye katlanmış sütunlar birlikte).

---

## 7. Toplama Stratejisi

### 7.1 Connector arayüzü (ilk günden sabit)

```python
class JobSourceConnector(Protocol):
    connector_type: str
    kind: SourceKind
    expect: SchemaExpectation   # zorunlu alanlar, min öğe sayısı, "meşru sıfır" metni
    async def probe(self, source: Source, ctx: CrawlContext) -> ProbeResult: ...   # 1 istek: erişim + şema
    async def fetch(self, source: Source, ctx: CrawlContext) -> ConnectorResult: ...
# CrawlContext: PoliteClient + CrawlRun id (bağımsız `jobwatch probe`'da id boş)
# ProbeResult: Ok | Forbidden | Challenge | SchemaMismatch | NetworkError
# ConnectorResult (pydantic): jobs: list[RawJob], is_complete: bool, structure_suspect: bool,
#                  legitimate_zero: bool (ör. HRPeak "Yayınlanmış bir açık pozisyon bulunamadı"), warning: str | None
# RawJob (pydantic): external_id, title, company_name, city, url, apply_url, posted_at?, valid_through?,
#         description_html?, workplace_hint?, salary_hint?, category_hint?, raw_json?
```

DB erişimi senkron SQLAlchemy (sqlite3), ağ kısmı async; typer komutu `asyncio.run(...)` ile sarar. Connector yalnızca "kaynaktan ham ilan getir" yapar; normalize/sınıflandırma/dedup ortak pipeline'dadır. Her connector `connector_type` değeriyle `jobwatch/connectors/__init__.py` içindeki kayıt sözlüğünde (`REGISTRY`) keşfedilir; her connector için `tests/fixtures/<connector>/` altında kaydedilmiş gerçek yanıt ve pytest (respx) testi zorunludur (connector "bitti" ölçütü). `IsComplete=false`, `StructureSuspect=true` veya probe başarısız turlarda MissCount artırılmaz. "(doğrulanacak)" kaynaklar ilk probe'da `Forbidden/Challenge/SchemaMismatch` dönerse `Priority` otomatik bir alt seviyeye iner ve panelde not düşülür. Kariyer.net'te otomatik öncelik düşürme yok; Challenge dönerse önce kullanıcı elle giriş yapar, sonra Jooble yedek.

### 7.2 Kaynak tipine göre yöntem

| Tip | Yöntem | Not |
|---|---|---|
| **Workday** (ING, Citi) | `POST /wday/cxs/{tenant}/{site}/jobs`, `limit=20` sabit, `offset` sayfalama, `appliedFacets` + `searchText=Istanbul`; detay `GET .../{site}{externalPath}` → `jobDescription`, `jobReqId`, `remoteType` | 422 bakım / 403 S22 → belirsiz. Facet ID'leri ilk filtresiz istekten. Yedek **(doğrulanacak)**: careers.ing.com ilan sayfası JSON-LD; Faz 1'de fixture kaydedilir, yoksa yedek = manuel izleme + Jooble şirket adı (yalnızca cxs ucu kapanırsa). |
| **Oracle ORC** (Bupa) | `GET .../recruitingCEJobRequisitions?onlyData=true&finder=findReqs;siteNumber=CX_2001,limit=200,offset=N` (finder URL-encode edilmez); detay → `ExternalPostedEndDate`, `WorkplaceTypeCode` | Yedek **(doğrulanacak)**: CandidateExperience ilan sayfası JSON-LD; Faz 1'de `script[type=application/ld+json]` varlığı fixture olarak kaydedilir, yoksa yedek = manuel izleme + Jooble şirket adı. İkinci siteNumber araştırması Faz 1'de. |
| **iCIMS/AXA** | `GET /api/jobs?location=Türkiye&page=N`, `totalCount` sayfalama; `categories[].name` → categoryHint | |
| **IBTech** | `GetJobOpportunityList` → OID, POSITION, LOCATION, MANNER_OF_WORK; detay `?oid=` | categoryHint=IT. |
| **Garanti gömülü JSON** | HTML → selectolax ile hydrate props script'i → `json` ile parse (id, referenceId, companyId, name, organizationUrl, workType); liste için gömülü JSON yeterli; detay tam metni için `GetJobAdvertDetail` POST'u ya da ilan sayfasına tek GET (hangisi tam metni veriyorsa) | companyId → Company (04 = Teknoloji; Emeklilik kodu probe'da). |
| **Sunucu HTML** (Katilbize, HRPeak ailesi, İş Bankası, Koç Kariyerim) | CSS seçiciler `ConfigJson`'da; `data-*` öznitelikleri tercih; detayda JSON-LD varsa önce o | HRPeak tek connector, 6 Source; "açık pozisyon bulunamadı" = `LegitimateZero`. Cloudflare challenge → `Forbidden`, kaynak pasife alınır (aşılmaya çalışılmaz, bakım maliyeti). |
| **SF-sitemap / JSON-LD genel** (Allianz, Mapfre, Secretcv) | sitemap.xml/lastmod → yalnızca değişen `/job/` sayfaları → `JobPosting` (title, datePosted, validThrough, identifier, jobLocation, jobLocationType, baseSalary). Secretcv: sektör/pozisyon landing ve arama sayfalarından ilan linkleri → detay JSON-LD | SF `/services/` ucu sitemap'ten daha pratikse doğrudan kullanılır. Secretcv P1 (Faz 3): banka/sigorta + yazılım sorguları, 1 istek/3 sn. |
| **JS-render** (Softtech, Colendi) | Önce sayfanın JS'inin çağırdığı iç uç doğrudan denenir (Colendi `cms.colendilabs.com`, gerekiyorsa sayfanın gönderdiği Origin/Referer başlıklarıyla); çalışıyorsa Playwright gerekmez. Çalışmıyorsa Playwright sayfanın kendi render'ını okur: tek Chromium, 3 context, görsel/font engelli, 20 s zaman aşımı, gece turu (05:30) | Faz 4. Softtech: Playwright liste + detay (SF sitemap/JSON-LD varsa o); çalışmazsa Jooble şirket adı + manuel izleme (Tablo 2.1 üç katman). Akbank Playwright'a girmez. |
| **Kariyer.net günlük arama** (httpx, yedek Playwright) | **Yöntem (28.11.2026 testi):** sektör sayfaları `/is-ilanlari/bankacilik` + `/is-ilanlari/sigortacilik`, `?cp=N` sayfalama (~50 ilan/sayfa, sektör başına ≤ 8 sayfa); anahtar kelime araması (`?kw=`) PerimeterX tetiklediği için kullanılmaz. **Taşıma:** önce httpx (düz GET 200, PerimeterX yok); engellenirse Playwright + kalıcı profil. **Kart yapısı (Nuxt, 28.11.2026 örneği):** kapsayıcı `div.job-list-card-item` öznitelikleri `positionName`, `companyId`, `jobCode`, `sectorName`, `cityName`, `workModelText`, `workTypeText`, `jobDateStatus`, `time`; link `a.k-ad-card[href]` (`/is-ilani/<slug>-<id>`, sondaki sayı = external_id); başlık `span.k-ad-card-title`; şirket `span[data-test=subtitle]` ve logo `img[data-test=company-image][alt]`; şehir `span[data-test=location]`; göreli tarih `span[data-test=ad-date-item-date-other]` ('12 gün', '3 saat', 'Son gün'); sayfada 53 kart. Tarih filtresi seçenekleri "Bugünün ilanları" ve "Son 3 saat" ("bugünün ilanları" yok); `/is-ilanlari/yazilim` sektör sayfasıdır, anahtar kelime arama URL'si Faz 0 notuna göre. Her sabah turunda (06:30) kalıcı Chromium profiliyle (`launch_persistent_context`, profil dizini `.env`'de; giriş gerekmez) Kariyer.net arama sayfası açılır: anahtar kelime "yazılım", "software", "developer" (toplam 3 sayfa yüklemesi) + "bugünün ilanları" tarih filtresi; liste kartlarından başlık, şirket, şehir, tarih, ilan linki alınır; şirket adı bizim 79 şirketlik listeyle (CanonicalName + rapidfuzz) VEYA sektör regex'iyle (sektör sözcükleri: sigorta, emeklilik, bank/banka, katılım, finans, reasürans, portföy, teknoloji) eşleşenler tutulur, diğerleri atılır; yalnızca eşleşen ilanların detay sayfası açılır (JSON-LD `JobPosting` varsa oradan, yoksa `ConfigJson`'daki seçiciyle açıklama); ilan id linkten | P0, Faz 2; `Source.Kind=Aggregator` (06:30 turunda Jooble ile birlikte koşar, Faz 4'teki 05:30 `--kind playwright` turuna girmez). Günde toplam ≤ 15 sayfa (3 arama + ≤ 12 detay/kapanış kontrolü), sayfa yüklemeleri arası 3-5 sn, gerçek tarayıcı UA, görsel engelleme yok. Faz 0'da not edilen arama URL'si ve "bugünün ilanları" filtre parametresi (Bölüm 16, iş 1) Faz 2'nin ilk gününde doğrulanır ve `sources.json`'a yazılır. Listede olmayan ama regex'e takılan şirket (ör. yeni bir sigorta) panelde "listeye ekle" önerisiyle gösterilir. PerimeterX engellerse kullanıcı profile bir kez elle giriş yapar; yine engellenirse Jooble yedek. Sonuç `JobPostingSource` olarak bağlanır. |
| **Toplayıcı** (Jooble) | Anahtar kelime: {yazılım, software engineer, backend, .NET, java, devops, data engineer, test otomasyon} × {banka, sigorta} = **16 sorgu**; şirket adı (yalnızca ilan verdiği bilinen 13 şirket): Softtech, Yapı Kredi Teknoloji, Intertech, Sompo Teknoloji, AgeSA, MetLife, Anadolu Hayat Emeklilik, Eureko, Fibabanka, Türkiye Finans, Sigortam.net, Ray Sigorta, Bupa Acıbadem = **13 sorgu**; toplam **29 sorgu/gün** (bütçe 60; kalan 31 Faz 4'te eklenecek şirketler için); `location=Türkiye`; şirket adı `keywords`'e yazılır, sonuç `company` alanıyla filtrelenir; `source/link` ile tekilleştir; `JobPostingSource` olarak resmi kaynağa bağlanır | P1 yedek (Kariyer.net araması engellenirse veya Kariyer.net'te olmayan ilanlar için). Günde ≤60 sorgu, yalnızca sabah turu. API'de şirket/sektör filtresi yok; açıklama kısaltılmış geldiği için sınıflandırma başlık ağırlıklı çalışır (güven tavanı 0.75, Bölüm 8). |
| **LinkedIn guest arama** (P2 deneme) | `GET linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=<şirket adı>&location=Türkiye&start=N` → HTML kart listesi (başlık, şirket, şehir, link, tarih) selectolax ile parse; ilan id linkten; detay sayfası çekilmez, açıklama yok → sınıflandırma başlık ağırlıklı (güven tavanı 0.75) | Faz 4; `Source.Kind=Aggregator`. Günde 1 tur (sabah), LinkedIn-only şirket adları + Softtech (~11 sorgu), 1 istek/3 sn; 429 → o gün durur ve sıklık iki günde bire düşer, ikinci 429 → kaynak pasif, şirketler manuel izlemeye düşer. Sonuç `JobPostingSource` olarak bağlanır. |
| **RSS** (HSBC Avature) | `GET /SearchJobs/feed/` + Turkey filtresi → RSS öğeleri feedparser ile okunur (title, link, pubDate, description); description HTML'i selectolax ile düz metne; ilan id linkten | Faz 4 probe'unda RSS şeması fixture olarak kaydedilir; `Source.Kind=Rss`. P2. |
| **PageHash** (Ziraat, Halkbank, Ziraat Katılım, VakıfBank, BDDK) | Ana içerik hash'i değişince `page_changed` uyarısı; ilan üretmez | P2. |

### 7.3 Hata, yeniden deneme, devre kesici, hız sınırı
- Host başına **1 istek/sn, eşzamanlılık 1** (host başına `AsyncLimiter` + `asyncio.Semaphore(1)`, PoliteClient içinde host sözlüğü; HRPeak/WebForms sitelerde, Secretcv ve LinkedIn guest'te 1 istek/3 sn; Kariyer.net aramasında sayfa yüklemeleri arası 3-5 sn, günde ≤ 15 sayfa); Workday/Oracle'da tenant host başına. Amaç engellenmemek.
- Yeniden deneme (tenacity): yalnızca 408/429/503/ağ hatasında retry (3 deneme, üstel + jitter, `Retry-After`'a uyum); diğer 4xx retry yok. Workday'in okuma amaçlı POST'u ayrı bir tenacity ilkesiyle retry'a açık (diğer POST'lar retry edilmez). Destekleyen kaynaklarda koşullu istek (`ETag`/`If-Modified-Since`).
- **Kaynak düzeyi devre kesici:** 3 ardışık başarısız CrawlRun → `CircuitState=Open` (24 saat, 2 tur), HalfOpen'da önce `probe()`; başarılıysa aynı turda `fetch()` de yapılır ve Closed. Open kaynak panelde kırmızı, `circuit_open` uyarısı. ("7 gün sonra pasif" kuralı yerine.)
- **SchemaGuard:** 200 ama beklenen alan/seçici yok → `structure_changed`; `BaselineItemCountMedian7d > 5` iken 0 öğe ve `LegitimateZero=false` → `zero_results`. Her iki durumda tur "eksik" sayılır, MissCount artmaz, kapanış işaretleme o kaynak için askıya alınır.
- User-Agent: normal bir masaüstü tarayıcı dizesi (`.env`'de tek değer, pydantic-settings). Proxy rotasyonu ve CAPTCHA/WAF aşma yok; challenge dönen kaynak `Forbidden`/`Challenge` ile pasife alınır (bakım maliyeti) (tek istisna: Kariyer.net günlük arama (Faz 2) — gerçek tarayıcı, günde ≤ 15 sayfa; PerimeterX engellerse kullanıcı kalıcı profile bir kez elle giriş yapar, yine engellenirse Jooble yedek).

---

## 8. "Yazılımla İlgili İlan" Sınıflandırma

**Normalize:** Küçük harf: önce `str.translate(str.maketrans({'İ': 'i', 'I': 'ı'}))`, sonra `.lower()`, sonra elle diakritik tablosu (ş→s, ğ→g, ı→i, ö→o, ü→u, ç→c); `casefold`/`unidecode` kullanılmaz (İ/ı tuzağı); noktalama temizliği; hem Türkçe hem katlanmış ASCII üzerinde eşleme; başlık + açıklamanın ilk 1.500 karakteri. Aynı aşamada **ATS alanı öncelikli çıkarımlar:** uzaktan (Workday `remoteType`, Oracle `WorkplaceTypeCode`, IBTech `MANNER_OF_WORK`, JSON-LD `jobLocationType`; yoksa regex), maaş (`baseSalary` veya "₺/TL/USD + aralık" regex; yoksa "maaş belirtilmemiş" filtresi), teknoloji etiketleri (regex sözlüğü: .NET, C#, Java, Python, Go, React, Angular, Node, Kotlin, Swift, Flutter, Kubernetes, Docker, Azure, AWS, GCP, SQL Server, Oracle, PostgreSQL, Kafka, Spark, LLM).

**Kural katmanı (MVP):** `taxonomy.json` kod değişmeden güncellenir. **19 kategori + genç yetenek = 20** (teknik araştırmadaki tablo: geliştirici-genel (`developer_general`), backend, frontend, full stack, mobil, DevOps/SRE, bulut, veri mühendisi, veri bilimi/ML, QA, mimar/tech lead, siber güvenlik, DBA, sistem/ağ, teknik ürün, scrum/agile, BT iş analisti, ERP/BI/RPA, yönetim; araştırma tablosundaki "gömülü/oyun/blokzincir" satırı banka-sigortada beklenmediği için `other`'a düşer, anahtar kelimeleri pozitif sinyal olarak kalır) + **genç yetenek** (stajyer/yeni mezun/tekno kampüs/starttech + teknik anahtar). Jooble ve LinkedIn guest kaynaklı ilanlarda açıklama kısaltılmış ya da yok olduğundan kural puanı yalnızca başlık + snippet üzerinden hesaplanır ve güven tavanı 0.75'tir ("Emin değilim" bölümü). Negatif liste: satış mühendisi, çağrı merkezi, gişe, portföy, hasar, underwriting, aktüer (tek başına), müfettiş yardımcısı (BT müfettişi hariç), teknik destek (donanım), grafik, pazarlama, veri giriş, "mühendis"/"analist" tek başına.

**Puanlama:** başlıkta eşleşme +3, açıklamada +1 (kategori başına en fazla +2), negatif başlıkta −3, açıklamada −1. Kaynak `categoryHint` (AXA IT/Security, Workday Tech/Data facet, IBTech) +2; Architecht/HRPeak bonus almaz. Skor → güven: `≥3 → 0.90`, `≤0 → 0.10 (IsSoftware=false)`, `1-2 → 0.55`.

**Üç kademeli güven eşiği (tüm yöntemler için ortak):**
- **≥ 0.75:** otomatik kabul; bildirimde "Yeni" bölümü.
- **0.50-0.75:** panelde **"Emin değilim" rozetiyle gösterilir**, sabah özetinde ayrı bölüm; gözden geçir kuyruğunda da yer alır.
- **< 0.50:** yalnızca gözden geçir kuyruğu; bildirim yok.

**Kıdem ekseni ayrı:** stajyer/intern/yeni mezun → intern/junior; "uzman" tek başına → mid; kıdemli/senior → senior; lead/lider/principal/staff/baş → lead; müdür/manager/head/direktör → management. **Halka:** {sysadmin, ba_it, product, agile} → `it_adjacent`; diğer pozitifler → `core`; `young_talent` çekirdek sayılır, ayrı etiketle.

**Karar akışı:** (1) `TitleLabelCache` isabeti → `Method=cache`; (2) kural; (3) belirsizler (0.50-0.75; "uzman/analist/mühendis" tek başına; TR/EN karışık) → **Claude Haiku (Faz 3, anthropic Python SDK)**: sistem prompt'unda taksonomi + 30 etiketli TR/EN örnek; girdi başlık + şirket + açıklamanın tamamı (maliyet için ilk 4.000 karakter); yapılandırılmış çıktı (JSON şema/tool-use) `{is_software, ring, category, seniority, workplace, tech_tags, confidence}`; sabah turu (06:30) senkron `messages.create` (07:00 e-postasına yetişir); 22:00 turu Batch gönderir, sonuçlar sabah turunun başında alınır, gelmemişse o ilanlar senkron sorulur; prompt sürümü kayda yazılır; sonuç `TitleLabelCache`'e girer.

**Manuel düzeltme:** Tek tık onay/ret/kategori değiştir (`Method=manual`, `Confidence=1.0`), anında `TitleLabelCache`'e yazılır. Haftalık iş (Pazartesi sabah turunun sonunda, Bölüm 10): aynı başlık 3 kez aynı manuel etiketi aldıysa "kurala ekle" önerisi; onaylananlar `taxonomy.json`'a ve LLM örnek setine eklenir. **Ölçüm:** ilk 3 haftada ~200-300 ilan elle etiketlenir; hedef çekirdek halkada precision ≥ 0.95, recall ≥ 0.90; her taksonomi/prompt değişikliğinde test seti yeniden koşulur, sonuç "Model sağlığı" kartında.

---

## 9. Tekilleştirme ve Değişiklik Takibi

**Kimlik:**
1. **Birincil anahtar:** `SourceId + ExternalId` (Workday jobReqId, Oracle Id, IBTech OID, iCIMS id, Garanti referenceId, HRPeak .job id, Katilbize .JOB id, JSON-LD identifier, Jooble link hash, LinkedIn guest ilan id, Kariyer.net ilan id linkten) → `JobPostingSource` satırı.
2. **Çapraz-kaynak anahtar:** `CrossKey = SHA-256(CanonicalCompany | TitleNorm | CityNorm)`; şirket yasal ekleri ("A.Ş.", "Teknoloji A.Ş.") ayıklanır; grup eşlemesi `ParentCompanyId` ile (Garanti BBVA Teknoloji ≠ Garanti BBVA, aynı grup); şehir takma adları birleştirilir (İstanbul Avrupa/Anadolu → istanbul; Türkiye geneli/Remote → remote). Aynı `CrossKey` **30 gün** penceresinde varsa yeni `JobPostingSource` eklenir, tek kanonik kayıt; hiçbir kayıt silinmez.
3. **Fuzzy (Faz 3):** aynı şirket + aynı şehir + başlık Jaro-Winkler (rapidfuzz) ≥ 0.92 ve açıklama SimHash (`simhash` paketi) Hamming ≤ 3, aynı **30 gün** penceresi → **otomatik birleştirme yok**; `DuplicateCandidateOfId` ile "muhtemel kopya" rozeti, panelde tek tık "Birleştir / Ayır" (`JobChange.merged/split`).

**Tek pencere, gerekçesi:** CrossKey ve fuzzy eşleme için aynı 30 gün penceresi kullanılır. İlan panoları bir ilanı en çok ~30 gün tutar ve Kariyer.net/HRPeak ilanlarının tipik son başvuru süresi 30 gündür (teknik araştırma 4.2); daha uzun pencere yeniden yayımlanan ilanı eski kayda yapıştırıp ilan ömrünü şişirir, daha kısa pencere iki kaynaktaki aynı ilanı (ör. IBTech API + 10 gün sonra Jooble) ayırır. Pencere `.env`'de tek değerdir; test setiyle ayarlanır.

**Değişiklik:** `ContentHash = SHA-256(TitleNorm | DescriptionNorm | CityNorm | WorkplaceType | Salary)` (`DescriptionNorm` JobPosting sütunudur, Bölüm 6). Hash değişti → `updated` + alan bazlı diff (`FieldDiffsJson`), bildirimde "Güncellendi: maaş eklendi" gibi okunur satır. Kaynak `updated_at/postedOn/PostedDate` varsa ayrıca karşılaştırılır.

**Durum makinesi:**
```
new ──(2. turda da görüldü)──► active ──(N ardışık tamamlanmış turda yok)──► suspected ──(doğrulama)──► closed
                                  ▲                                                 │
                                  └──────────────(tekrar göründü: reopened)─────────┘
```
- `N` kaynak türüne göre: ATS/JSON API N=2, HTML liste N=3, Jooble ve LinkedIn guest N=6. Kariyer.net günlük araması "bugünün ilanları" filtresiyle yalnızca yeni ilanları döndürdüğünden bu kaynakta görülmeme sayılmaz (MissCount artmaz); bu ilanlar yalnızca kapanış doğrulamasıyla kapanır. Sayaç **takvim gününe değil, o kaynak için tamamlanmış tur sayısına** bağlıdır; bilgisayar kapalıyken kaçan turlar sayacı etkilemez.
- **Kariyer.net:** `active → closed` doğrudan (`ValidThrough` geçmiş ya da haftalık Playwright kontrolünde ilan sayfası 404/liste sayfasına yönlendirme); `suspected` adımı atlanır, `MissCount` artmaz.
- Probe başarısız, `IsComplete=false`, `StructureSuspect`, `zero_results` veya devre açık turlar sayaca girmez; kaynak `zero_results` uyarısındayken kapanış işaretleme askıya alınır.
- Kapanış doğrulaması: ilan URL'sine tek GET → 404/410 = closed; 200 ama liste sayfasına yönlenmiş = closed; `ValidThrough`/`ExternalPostedEndDate` geçmiş = closed; **403/429/5xx/challenge = belirsiz**, suspected'da kalır. Kariyer.net ilanlarında doğrudan GET PerimeterX'e takılacağından kapanış `ValidThrough` (JSON-LD) geçmişse ya da haftalık Playwright kontrolünde (ilan sayfası 404/liste sayfasına yönlendirme; günlük ≤ 15 sayfa bütçesinin içinde, en eski ilanlardan başlayarak) işaretlenir.
- Panelde "closed" **"kaldırıldı"** olarak gösterilir ve kayıt süresiz tutulur. İlan ömrü = `ClosedAt − (PostedAt ?? FirstSeenAt)`; şirket başına medyan ömür "Şirketler" ekranında.

---

## 10. Zamanlama ve Operasyon

- **Sıklık:** Günde 2 tur, **06:30** ve **22:00** (Türkiye saati; her iki tur mesai dışı). Sabah turu hedef < 10 dk, 07:00 e-postasından önce biter. Kariyer.net günlük araması (Faz 2, Playwright; ayrı görev yok), Jooble ve LinkedIn guest arama yalnızca sabah turunda; Softtech/Colendi Playwright kaynakları (Faz 4) 05:30'da; kapanış doğrulama (suspected ilanlara tek GET) her turun sonunda.
- **Mekanizma (tüm fazlar):** Bölüm 4 süreç modeli. Windows Görev Zamanlayıcı görevleri: (1) `uv run --frozen jobwatch run` 06:30, (2) aynı komut 22:00, (3) `uv run --frozen jobwatch health --notify` 07:30 (son başarılı tur 26 saatten eskiyse e-posta), (4) `.venv\Scripts\pythonw.exe -m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501` "At logon" (panel + "Şimdi tara"; pythonw = konsol penceresi yok); Faz 4'te (5) `uv run --frozen jobwatch run --kind playwright` 05:30 (yalnızca Softtech/Colendi; Kariyer.net araması 06:30 turunun içindedir). Her görevde "Başlangıç yeri" = proje kökü, program tam yol `%USERPROFILE%\.local\bin\uv.exe`, argüman `run --frozen jobwatch ...` (Bölüm 4 çalışma dizini). Eşzamanlı çalışmayı önlemek için SQLite'ta açık `CrawlRun` kilidi (panel "tur zaten çalışıyor" uyarısı gösterir; runner "açık CrawlRun var mı, yoksa yeni satır ekle" adımını kısa bir `BEGIN IMMEDIATE` işlemiyle atomik yapıp hemen commit eder, kaynak başına yazımlar ayrı kısa işlemlerdir; `FinishedAt` boş ve `StartedAt` 3 saatten eski satır `aborted` sayılır, kilit saymaz); görevlerde "zaten çalışıyorsa yeni örnek başlatma" ve "kaçırılan zamanlanmış başlangıçtan sonra görevi en kısa sürede çalıştır" açık; böylece bilgisayar kapalıyken kaçan 06:30/22:00 turu açılışta çalışır (06:30 → 22:00 arası 15,5 saat normaldir). Günlük özetler sabah turunun sonunda, haftalık işler (izleme listesi hatırlatması, "kurala ekle" önerisi, haftalık arama özeti, Kariyer.net kapanış kontrolü (≤ 15 sayfa bütçesi içinde, Pazartesi)) Pazartesi 06:30 turunun sonunda runner tarafından yapılır; ek görev yok.
- **Faz 3:** 26 saat kuralının Telegram'a bağlanması + Streamlit durum kartı iyileştirmesi + tur kilidi/yeniden deneme iyileştirmeleri (`aborted` sayılan tur `CrawlRun`'a `aborted` olarak yazılır ve panelde görünür; beklenmeyen hatada çıkış kodu 1 + `CrawlError` kaydı).
- **Loglama:** loguru → `logs/jobwatch-{date}.log` (günlük döner dosya, 14 gün) + CrawlError. Her tur: kaynak başına fetched/new/updated/closed/errors/duration; hatalı ham yanıt 7 gün scratch dizininde.
- **İzleme:** "Kaynak sağlığı" ekranı (son başarılı tarama, devre durumu, son hata, 7 günlük başarı oranı ve öğe trendi). Anomali kuralları: `zero_results` (medyan tabanlı), `structure_changed`, `circuit_open`, sabah turu 07:30'a kadar bitmedi → `run_overdue`. Hepsi sabah e-postasının "Operasyon" bölümünde; Faz 3'te Telegram'a anlık.
- **Sağlık kontrolü:** `jobwatch health` → **son 26 saatte en az bir başarılı P0 tarama yoksa unhealthy** (çıkış kodu 1); aynı kural Streamlit "Kaynak sağlığı" sayfasındaki durum kartında; Görev Zamanlayıcı'daki günlük `jobwatch health --notify` (07:30) görevi unhealthy ise e-posta gönderir.
- **Yedek ve temizlik:** `jobwatch.db` günlük dosya yedeği (tur sonunda `VACUUM INTO backups/jobwatch-{date}.db`, 14 kopya); JobPosting ve JobChange süresiz; CrawlError 90 gün; tur sonunda runner 90 günden eski CrawlError satırlarını ve 7 günden eski ham yanıt dosyalarını siler.

---

## 11. Arayüz ve Bildirimler

**Ekranlar (Streamlit çok sayfalı uygulama, localhost:8501; sayfalar SQLite'ı doğrudan sorgular):**
1. **Bugün** (açılış): son 24 saatte `new` + `updated` çekirdek-halka ilanlar; kart: kategori rozeti, başlık, şirket, şehir/hibrit, kıdem, teknoloji etiketleri, kaynak, "ilk görülme", "Emin değilim" ve "Genç Yetenek" rozetleri; tıkla → kaynak URL; işaretler: **"Gördüm" / "Başvurdum" / "İlgilenmiyorum"** (gizler, geri alınabilir).
2. **Tüm ilanlar:** tablo; filtreler: şirket/grup, kategori, halka (çekirdek / BT-yakın), genç yetenek, kıdem, şehir, uzaktan, maaş belirtilmiş, teknoloji, durum (aktif/kaldırıldı), kaynak, "şu tarihten beri"; serbest metin (FTS5 `job_fts`; arama metni aynı Python katlamasından geçirilir; başlık, özet ve tam metin).
3. **İlan detayı:** ilan tam metni, özet, çıkarılan alanlar, tüm kaynak linkleri, değişiklik zaman çizelgesi, sınıflandırma kutusu (kural isabetleri / LLM çıktısı, onay/düzelt), "muhtemel kopya" rozeti + Birleştir/Ayır.
4. **Gözden geçir (Faz 3):** güven < 0.75 ilanlar; **klavye kısayolları (`streamlit-shortcuts`): J/K gez, Y yazılım, N değil, C kategori**; günlük 5-15 kart hedefi; "kurala ekle" önerileri.
5. **Kaynak sağlığı:** Source tablosu + son CrawlRun + devre durumu + 7 günlük trend; "Şimdi tara" ve "Probe" butonları (runner'ı subprocess ile başlatır; açık tur varsa "tur zaten çalışıyor" uyarısı); durum kartı (`jobwatch health` kuralı: son 26 saatte başarılı P0 tarama); sorunlu kaynaklar üstte; **Model sağlığı kartı** (Faz 3: test seti precision/recall, belirsiz oranı, LLM maliyeti).
6. **Şirketler (Faz 4):** şirket × aktif ilan sayısı, 90 gün trend, medyan ilan ömrü; LinkedIn guest arama başarısız olan LinkedIn-only şirketler, kariyer portalı bilinmeyen ("Jooble dolaylı") şirketler ve Softtech (Playwright çalışmazsa; linkedin.com/company/softtech) için **yedek manuel izleme listesi**: profil linki, "kontrol ettim" tarihi, not alanı, haftalık hatırlatma. Kariyer.net tabanlı şirketler Kariyer.net günlük aramasıyla otomatik izlenir, bu listeye girmez; Kariyer.net araması ve Jooble yedeği birlikte engellenirse son çare olarak eklenir. Jooble doğrulanamazsa yalnızca Jooble'a bağlı "Jooble dolaylı"/"+ Jooble" satırları otomatik eklenir (`IsWatchOnly=true`). Kariyer.net aramasında sektör regex'ine takılan ama listede olmayan şirketler burada "listeye ekle" önerisiyle gösterilir.
7. **Kaydedilmiş aramalar (Faz 3):** filtre → kanal + sıklık; test gönderimi. **Kurulumla gelen varsayılanlar:** ".NET backend, İstanbul/uzaktan, senior+" · "Tüm çekirdek yazılım ilanları" · "DevOps/Bulut" · "Genç yetenek programları".

**Bildirimler:**
- **MVP (hafta 1):** Her sabah 07:00 e-posta: "Yeni / Emin değilim / Güncellenen / Kaldırılan" tabloları + "Operasyon" bölümü; linkler kaynağa; e-posta kısa tutulur, tam metin panelde.
- **Faz 3:** Telegram Bot API'ye httpx ile `sendMessage` (ayrı bot süreci yok), anlık "yeni çekirdek ilan (güven ≥ 0.75)" mesajı (`parse_mode=HTML`, 429 `retry_after` uyumu, kuyruk 1 mesaj/sn, "yanlış sınıflandırma" derin linki); kaydedilmiş arama başına günlük/haftalık özet; operasyon uyarıları anlık.
- **Faz 5 (isteğe bağlı):** Teams Workflows (Power Automate) webhook'a httpx POST + Adaptive Card; Office 365 Connector kullanılmaz (kapatıldı).

**Kullanıcı ne görür, faz faza:** Hafta 1 sonunda sabah e-postası + "Bugün" listesi; hafta 3 sonunda filtreli panel, Kariyer.net aramasından gelen banka/sigorta ilanları, kaynak sağlığı ve "kaldırıldı" bilgisi; hafta 5 sonunda Telegram, klavye kısayollu ve LLM destekli gözden geçir sayfası, kaydedilmiş aramalar ve Secretcv ilanları; hafta 7 sonunda Şirketler ekranı, izleme listesi, LinkedIn guest denemesi ve ikinci dalga kaynaklar.

---

## 12. Pratik Tarama Kuralları

Amaç engellenmemek ve bakım yükünü düşük tutmak.

1. Host başına makul istek hızı: 1 istek/sn; HRPeak/WebForms sitelerde, Secretcv ve LinkedIn guest'te 1 istek/3 sn; eşzamanlılık 1 (host başına `AsyncLimiter` + `asyncio.Semaphore(1)`, PoliteClient içinde host sözlüğü).
2. 429/503'te üstel geri çekilme (`Retry-After`'a uyum); destekleyen kaynaklarda `ETag`/`If-Modified-Since` ile koşullu istek. Challenge/CAPTCHA/WAF dönen kaynak pasife alınır, aşılmaya çalışılmaz (bakım maliyeti) (tek istisna: Kariyer.net günlük arama (Faz 2) — gerçek tarayıcı, günde ≤ 15 sayfa; PerimeterX engellerse kullanıcı kalıcı profile bir kez elle giriş yapar, yine engellenirse Jooble yedek).
3. User-Agent: normal bir masaüstü tarayıcı dizesi.
4. Turlar mesai dışı saatlerde (06:30 ve 22:00), günde 2 tur; Softtech/Colendi Playwright 05:30 (Faz 4); Kariyer.net günlük araması, Jooble ve LinkedIn guest arama yalnızca sabah turunda.
5. Her kartta kaynak linki; başvuru kaynak sitede yapılır.
6. Panel (Streamlit) yalnızca localhost'ta dinler (8501).

---

## 13. Fazlar ve Kilometre Taşları

### Faz 0 — Hazırlık (Gün 1-2)
- Erişim testi (Bölüm 16, iş 1) — Jooble API anahtarı + örnek sorgu doğrulaması dahil; Kariyer.net arama parametresi ve kart seçicileri not edilir (Bölüm 16 iş 1); Tablo 2.1/2.2'de kısaltılmış (`/.../`) URL'lerin tam yolu `Notes`'a yazılır; Python iskeleti (`uv init`, pyproject.toml; tek paket `jobwatch/`: `core`, `connectors`, `pipeline`, `db`, `notify`, `ui` + `tests/`); SQLAlchemy modelleri + Alembic ilk migration + FTS5 `job_fts`; `JobSourceConnector` Protocol + `PoliteClient` (httpx + aiolimiter + tenacity, devre kesici); typer CLI (`run`, `run --source`, `probe`, `health`) + `jobwatch/__main__.py` (`python -m jobwatch`) + pyproject `[project.scripts] jobwatch = "jobwatch.cli:app"` (`uv run jobwatch`); `taxonomy.json` v1; `companies.json` + `sources.json` seed (Confidence/Notes dahil); loguru.
- **Bitti ölçütü:** `uv run jobwatch run` boş tur tamamlıyor, CrawlRun satırı oluşuyor; makine kararı verildi; Jooble örnek sorgusu fixture olarak kaydedildi (ya da "doğrulanamadı" kararıyla manuel izleme listesi genişletildi).

### Faz 1 — MVP çekirdek (Hafta 1)
- Connector'lar (4 tip, hepsi JSON, pytest + respx fixture testli): **Workday** (ING, Citi), **Oracle** (Bupa; ikinci siteNumber araştırması), **iCIMS** (AXA), **IBTech**. Probe + SchemaGuard + IsComplete. Yedek doğrulaması: careers.ing.com ve Bupa CandidateExperience ilan sayfalarında `script[type=application/ld+json]` varlığı fixture olarak kaydedilir; yoksa `Notes`'a "yedek = manuel izleme + Jooble" yazılır.
- Pipeline: normalize + ATS alanı çıkarımları, kural sınıflandırma + üç kademeli güven + TitleLabelCache, kaynak+ID dedup, new/updated.
- Sabah e-posta özeti; Görev Zamanlayıcı (`uv run --frozen jobwatch run` 06:30/22:00, `uv run --frozen jobwatch health --notify` 07:30, `.venv\Scripts\pythonw.exe -m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501` "At logon"; hepsinde "Başlangıç yeri" = proje kökü; 3 saatlik `aborted` kuralı dahil); tek sayfa "Bugün" (Gördüm/Başvurdum/İlgilenmiyorum); Jooble anahtarı geldiyse fixture doğrulaması; SMTP ve Claude API bilgileri.
- **Kullanıcı ne görür:** Her sabah 07:00 e-posta + tarayıcıda "Bugün" listesi; ING Tech/Data facet'indeki ~29 ilan çekirdek / BT-yakın / kapsam dışı olarak ayrışmış; IBTech'in 4 ilanı (Pentester → security, Observability/System Engineer ve DB-Sistem Yöneticisi → it_adjacent/dba) etiketli; AXA'nın 2 BT ilanı "IT Helpdesk Specialist" → `it_adjacent` (BT destek), "Information Security Unit Lead" → `security` + kıdem `management` olarak etiketli, yani **AXA'da çekirdek yazılım ilanı 0** — bu doğru sonuçtur; emin olunmayanlar ayrı bölümde.
- **Bitti ölçütü (sınıflandırma doğruluğuna bağlı, ilan sayısına değil):** 4 connector × fixture testi yeşil; 5 Source (ING, Citi, Bupa, AXA, IBTech) 3 gün üst üste hatasız; ING Tech/Data facet'indeki 29 ilanın elle etiketlenmiş çekirdek/BT-yakın/dışı ayrımıyla ≥ %90 uyum; AXA'nın 2 BT ilanı yukarıdaki gibi etiketlenmiş; e-posta 3 sabah geldi.

### Faz 2 — MVP tamamlama (Hafta 2-3)
- Connector'lar: **Garanti gömülü JSON** (Garanti, GT, Emeklilik), **Katilbize**, **HRPeak** (5 portal), **Jooble API** (P1 yedek; anahtar geldiyse). Playwright kurulumu (`uv run playwright install chromium`) + **Kariyer.net günlük arama connector'ı** + kalıcı profil dizini (ilk gün: Faz 0'da not edilen arama parametresi ve kart seçicileri doğrulanır, `sources.json`'a yazılır; Bölüm 7.2). Secretcv connector ve "Gözden geçir" sayfası Faz 3'ün ilk işidir.
- Değişiklik takibi: durum makinesi, tur-sayacı, kapanış doğrulama, zero_results askısı, JobChange diff; devre kesici; SourceHealthDaily.
- Streamlit sayfaları: "Bugün" (Faz 1'den), "Tüm ilanlar", "İlan detayı" (tam metin dahil), "Kaynak sağlığı" (Şimdi tara / Probe, durum kartı).
- **Kullanıcı ne görür:** 15-17 kaynaktan (11 banka/iştirak + 4 sigorta + Kariyer.net araması + Jooble) filtrelenebilir liste; Kariyer.net aramasından gelen banka/sigorta ilanları listede; kaldırılan ilanlar griye düşer; bozuk/devre açık kaynaklar görünür.
- **Bitti ölçütü:** ≥ 15 aktif kaynak; yapay kapanış senaryosunda ilan 2 tur içinde "kaldırıldı"; 7 gün kesintisiz çalışma; devre kesici simülasyonu panelde kırmızı; Kariyer.net aramasından gelen banka/sigorta ilanları listede ve arama 3 gün üst üste engellenmeden çalıştı. **→ MVP teslim (hafta 3 sonu).**

### Faz 3 — Dayanıklılık ve zeka (Hafta 4-5)
- İlk iş: "Gözden geçir" sayfası ve **Secretcv JSON-LD** connector (banka/sigorta + yazılım arama/landing sayfaları, detayda JSON-LD; 1 istek/3 sn). 26 saat kuralının Telegram'a bağlanması + Streamlit durum kartı iyileştirmesi + tur kilidi/yeniden deneme iyileştirmeleri (`aborted` turun `CrawlRun`'a yazılıp panelde gösterilmesi, beklenmeyen hatada çıkış kodu 1 + `CrawlError` kaydı; Bölüm 10).
- Claude Haiku hibrit sınıflandırma, prompt sürümleme, TitleLabelCache geri besleme, "kurala ekle"; 200-300 ilanlık test seti; "Model sağlığı" kartı.
- "Muhtemel kopya" rozeti (rapidfuzz Jaro-Winkler + `simhash`) + Birleştir/Ayır; Telegram bildirimi (Bot API, httpx); kaydedilmiş aramalar + 4 varsayılan arama.
- Streamlit sayfaları: "Gözden geçir" (`streamlit-shortcuts` klavye kısayolları: J/K gez, Y yazılım, N değil, C kategori), "Kaydedilmiş aramalar".
- **Kullanıcı ne görür:** Telegram'da anlık çekirdek ilan bildirimi; LLM destekli gözden geçir kuyruğu (belirsiz oranı düşer); belirsizler klavyeyle etiketlenir; kaydedilmiş aramalar; Secretcv ilanları; Model sağlığı kartı.
- **Bitti ölçütü:** belirsiz oranı < %15; çekirdek precision ≥ 0.95, recall ≥ 0.90; yarım kalan tur `aborted` olarak kapanıp panelde görünüyor; ilk gerçek Telegram bildirimi alındı.

### Faz 4 — Zor ve ikinci dalga kaynaklar (Hafta 6-7)
- Playwright altyapısı Faz 2'de Kariyer.net için kuruldu (sürüm uv.lock ile sabit); Faz 4'te 05:30 turu Görev Zamanlayıcı'ya `uv run --frozen jobwatch run --kind playwright` görevi olarak eklenir (Softtech/Colendi); **Softtech** (Playwright liste + detay; SF sitemap/JSON-LD varsa o; çalışmazsa Jooble + manuel izleme katmanları zaten çalışıyor), **Colendi** (önce CMS JSON ucu doğrudan, çalışmazsa Playwright). **Akbank** Playwright'a girmez: `advert/list` gövde keşfi (1 saat, DevTools); reCAPTCHA/OAuth zorunluysa P2 + "+ Jooble".
- SF-sitemap/JSON-LD (**Allianz**; Mapfre probe sonrası), **İş Bankası** HTML, **Dünya Katılım**, **Koç Kariyerim/YKT** (probe), **HSBC RSS** (probe); PageHash (kamu bankaları, BDDK).
- **LinkedIn guest arama** (P2 deneme: günde 1 tur, LinkedIn-only şirket adları; 429 alırsa sıklık düşürülür ya da bırakılır); **Youthall** probe (Genç Yetenek).
- "Şirketler" ekranı + yedek manuel izleme listesi + haftalık hatırlatma; techcareer (probe sonrası).
- **Kullanıcı ne görür:** Şirketler ekranı + izleme listesi ve haftalık hatırlatma; Softtech, Colendi, Allianz, İş Bankası ilanları; LinkedIn guest denemesinin sonucu kaynak sağlığında.
- **Bitti ölçütü:** en az **16 aktif kaynak VE** her doğrulanamayan kaynağın `Notes`'unda probe sonucu yazılı; LinkedIn guest denemesinin sonucu (çalışıyor / sıklık düşürüldü / bırakıldı) `Notes`'ta; izleme hatırlatması geliyor; Playwright bellek < 2 GB.

### Faz 5 — Olgunlaştırma (Hafta 8+)
- İlan ömrü/şirket raporları, teknoloji trendleri, README + "yeni kaynak ekleme rehberi" (hedef ≤ 2 saat), Teams Workflows (isteğe bağlı), embedding tabanlı sınıflandırıcı (≥ 1k etiket birikirse).
- **Kullanıcı ne görür:** ilan ömrü, şirket ve teknoloji trend raporları.
- **Bitti ölçütü:** bir ay kesintisiz çalışma.

---

## 14. Riskler ve Karşı Önlemler

| Risk | Olasılık | Etki | Önlem |
|---|---|---|---|
| Kaynak yapısı değişir, sessizce 0 ilan döner | Yüksek | Orta | Fixture testleri + SchemaGuard (`structure_changed`, medyan tabanlı `zero_results`) + `IsComplete`; kırılan kaynak izole kalır; connector başına ≤ 2 saat onarım hedefi. |
| Kurumsal proxy kaynakları engeller | Düşük (erişim testi 28.11.2026: 24/24 hedef ulaşılabilir; engel sandbox filtresiydi) | Düşük | Şüphede `scripts/access_test.py` yeniden koşulur. |
| Yarı-resmi uçlar (Workday cxs, Oracle hcmRestApi) kapanır | Orta | Yüksek | Yedek connector'lar **(doğrulanacak)**: ING Radancy ilan sayfası JSON-LD, Bupa CandidateExperience JSON-LD — Faz 1'de fixture ile varlığı kanıtlanır; yoksa yedek = manuel izleme + Jooble şirket adı (ING ve Bupa listede). |
| Workday/Cloudflare veri merkezi IP'lerine challenge | Orta | Orta | Türkiye içi ev/ofis IP; bulut sunucu kullanma. |
| Yazılım ilanı hacmi düşük (çoğu portal 0) | Yüksek | Orta | Beklenti yönetimi (haftada 5-20 ilan normal); Jooble + Secretcv + izleme listesi + genç yetenek etiketi; 0-ilanlı HRPeak portalları "yeni ilan" sinyali için izlenir. |
| Kariyer.net araması PerimeterX tarafından engellenir (Kariyer.net tabanlı 28 şirket için ana otomatik yol) | Orta | Yüksek | Kalıcı profil + engellenirse kullanıcı bir kez elle giriş yapar; günde ≤ 15 sayfa, sayfa yüklemeleri arası 3-5 sn, gerçek tarayıcı UA, görsel engelleme yok; yine engellenirse Jooble yedek (anahtar kelime + şirket adı sorguları, Faz 0'da doğrulanmış); son çare manuel izleme listesi. |
| Kariyer.net araması çalışır ama ilan kaçırır (şirket adı listeyle eşleşmez, kaçan tur "bugünün ilanları" penceresinde boşluk bırakır, 3 anahtar kelime yetmez) | Orta | Orta | Sektör regex'i + "listeye ekle" önerisi; kaçan turdan sonraki ilk aramada daha geniş tarih filtresi (parametre varsa); anahtar kelime listesi `sources.json`'dan sayfa bütçesi içinde genişletilir; Jooble şirket adı sorguları (13 şirket); Secretcv (P1). |
| LinkedIn guest arama 429 ile kapanır | Orta | Düşük | Günde 1 tur, az sorgu, 1 istek/3 sn; 429'da sıklık yarıya, ikincide kaynak pasif; LinkedIn-only şirketler Jooble şirket adı + manuel izleme ile yaşar. |
| Yanlış sınıflandırma ("Uzman/Analist/Mühendis" belirsizliği) | Orta | Orta | Negatif liste, üç kademeli güven, LLM ikinci görüş, TitleLabelCache, test seti. |
| Yanlış "kaldırıldı" (geçici 5xx, kapalı bilgisayar) | Orta | Düşük | 403/429/5xx belirsiz; tur-sayacı; zero_results askısı; reopened. |
| Yanlış birleştirme | Orta | Düşük | Otomatik birleştirme yok; "muhtemel kopya" + manuel Birleştir/Ayır. |
| Playwright bellek/CPU | Orta | Düşük | Softtech/Colendi: tek tarayıcı, 3 context, gece turu; Kariyer.net: ayrı kalıcı-profil tarayıcısı, sabah turunda ≤ 15 sayfa; sürüm uv.lock ile sabit. |
| Tek kişi, bakım yükü | Orta | Orta | P2 kaynaklar yalnızca ihtiyaç olunca; connector ≤ 150 satır; yeni kaynak = config + fixture; haftalık 15 dk sağlık gözden geçirme. |
| Düşük güvenli araştırma satırları (Dünya Katılım, Allianz/Mapfre SF, Akbank API, Colendi, Albaraka Tech Global) yanlış çıkar | Yüksek | Düşük | Her kaynak önce `probe()`; doğrulanamayan otomatik P2; nedeni `Notes`'ta. |

---

## 15. Kullanıcıya Açık Sorular

Yalnızca gerçekten açık kalan kararlar. Bölüm 1'deki varsayımlar (BT-yakın halka varsayılan kapalı, genç yetenek etiketi varsayılan açık, şehir ön ayarı İstanbul + uzaktan/hibrit, tam metin ve geçmiş kalıcı, Claude Haiku Faz 3'te, Telegram Faz 3 / Teams Faz 5, manuel izleme listesi haftalık hatırlatma, kamu bankaları PageHash P2) verilmiş kararlardır; itiraz yoksa değişmez ve burada yeniden sorulmaz. Akbank (tek yol: API gövdesi, yoksa P2 + Jooble), Colendi (önce CMS ucu, sonra Playwright), Secretcv (P1 doğrudan), LinkedIn guest arama (P2 deneme) ve Kariyer.net günlük araması (P0, Faz 2; giriş yöntemi soru 4'te) da planda karara bağlandı.

**Kararlar (28.11.2026, kullanıcı):** Açık soru kalmadı.

1. **Çalışma makinesi:** Kullanıcının kendi bilgisayarı (Windows). Faz 0 erişim testi 28.11.2026'da bu makinede yapıldı: tüm hedefler ulaşılabilir, proxy engeli yok.
2. **Kimlik bilgileri:** Claude API kullanıcının mevcut anahtarıyla; Faz 0'da `.env`'e girilir. SMTP hesabı Faz 1'de (sabah e-postası, Bölüm 16 iş 4), Telegram bot token'ı Faz 3'te kullanıcıdan alınır.
3. **Fintech kapsamı:** Genişletilmez; İyzico, Param gibi ödeme kuruluşları eklenmez. Liste Bölüm 2.1'deki gibi kalır.
4. **Kariyer.net profiline giriş:** Kabul edildi. Giriş yapmadan denenir; PerimeterX engellerse kullanıcı kalıcı profile bir kez elle giriş yapar.

---

## 16. Hemen Başlanacak İlk 5 İş

1. **Erişim testi (1,5 saat) — YAPILDI 28.11.2026** (`scripts/access_test.py`, sonuç `scripts/access_test_result.txt`: 24/24 hedef ulaşılabilir; Jooble ana sayfası 403 ama API ayrıca doğrulanacak; LinkedIn guest ilk istekte 429; Secretcv arama adresi 410, Faz 3'te yeni adres bulunacak; Kariyer.net düz GET 200, 53 ilan linki, PerimeterX yok). **Özgün tanım:** Hedef makineden curl veya kısa bir httpx betiğiyle ING Workday POST, Bupa Oracle GET, AXA `/api/jobs`, IBTech `GetJobOpportunityList`, Garanti kariyer sayfası, katilbize.com, join.architecht.com/jobs, albaraka.hrpeak.com/jobs ve secretcv.com arama sayfası (JSON-LD) isteklerini at; HTTP kodlarını ve gözlemleri `sources.json`'a `Notes` olarak kaydet. **Jooble:** API anahtarı formunu doldur, anahtar gelince "yazılım banka" ve "Softtech" örnek sorgularını çalıştırıp yanıtı fixture olarak kaydet; `company/source/link` alanları gelmiyorsa Jooble "doğrulanamadı" sayılır (Bölüm 3). **Kariyer.net:** arama sayfasını normal tarayıcıda açıp "yazılım" + "bugünün ilanları" filtresini uygula, filtre URL parametresini ve liste kartı seçicilerini not et (`sources.json`'a). Proxy engeli varsa makine kararı aynı gün netleşir.
2. **Python iskeleti + şema (1 gün):** `uv init` + pyproject.toml (tek paket `jobwatch/`), SQLAlchemy modelleri + Alembic ilk migration + FTS5 `job_fts`, `JobSourceConnector` Protocol (probe/fetch/expect), `PoliteClient` (httpx + aiolimiter + tenacity, devre kesici), `Source/Company` seed JSON'ları, loguru, typer CLI (`run`, `run --source`, `probe`, `health`) + `jobwatch/__main__.py` (`python -m jobwatch`) + pyproject `[project.scripts] jobwatch = "jobwatch.cli:app"` (`uv run jobwatch`).
3. **İlk dört connector, fixture'lı (2 gün):** Workday (ING + Citi), Oracle (Bupa), IBTech, iCIMS (AXA); gerçek yanıt fixture'ı (`tests/fixtures/<connector>/`) + pytest/respx testi; ING/Bupa ilan sayfalarında JSON-LD varlığı fixture'a; normalize + ATS alanı çıkarımları + kural sınıflandırma + TitleLabelCache + dedup ile uçtan uca ilk CrawlRun. Hedef: ING Tech facet'indeki ilanlar veritabanında ve doğru kategoride; AXA'nın 2 BT ilanı it_adjacent / security olarak etiketli.
4. **Sabah e-postası + Görev Zamanlayıcı (yarım gün):** stdlib `smtplib` + `email` ile HTML özet (Yeni / Emin değilim / Güncellenen / Kaldırılan / Operasyon). Görev listesi: `uv run --frozen jobwatch run` **06:30** ve **22:00**, `uv run --frozen jobwatch health --notify` **07:30**, `.venv\Scripts\pythonw.exe -m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501` **At logon** (Faz 4'te `uv run --frozen jobwatch run --kind playwright` **05:30** Softtech/Colendi için eklenir; Kariyer.net araması 06:30 turunun içindedir, ayrı görev yok); hepsinde "Başlangıç yeri" = proje kökü, program tam yol `%USERPROFILE%\.local\bin\uv.exe` (argüman `run --frozen jobwatch ...`), "zaten çalışıyorsa yeni örnek başlatma"; ertesi sabah ilk gerçek özet gelsin.
5. **Anahtar başvuruları (yarım saat, paralel):** Jooble API formu; SMTP bilgileri ve mevcut Claude API anahtarının `.env`'e girilmesi; sonuç `Source.Notes`'a işlenir.

---

*Plan 14.10.2026 tarihli araştırma verisine dayanır; 27.11.2026 revizyonlarıyla tek kullanıcı kararı, yığın kararı (Python 3.12 + httpx/Playwright + SQLite + Streamlit) ve maliyet kararı (Claude API mevcut anahtarla kalır, başka paralı servis yok; Kariyer.net günlük araması P0, Jooble yedek) işlendi. "(doğrulanacak)" işaretli maddeler (Jooble API erişimi, Bupa ikinci siteNumber, ING Radancy ve Bupa CandidateExperience JSON-LD yedekleri, Softtech SF Playwright/sitemap erişimi, Akbank API gövdesi ve reCAPTCHA durumu, Colendi CMS ucu / sayfa render'ı, Allianz/Mapfre SF platformu, Dünya Katılım HRPeak, "Albaraka Tech Global" varlığı, TEB/QNB ev IP erişimi, HSBC Avature RSS ve Koç Kariyerim HTML şeması, techcareer ve Youthall bot koruması, LinkedIn guest arama 429 davranışı, Kariyer.net günlük aramasının PerimeterX davranışı — Faz 2) ilgili fazın ilk gününde `probe()` ile test edilip karar güncellenir.*
