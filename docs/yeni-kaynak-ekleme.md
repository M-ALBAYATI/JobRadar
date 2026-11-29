# Yeni kaynak ekleme rehberi

Hedef: yeni bir kariyer sayfasını ≤ 2 saatte taramaya almak. Bir kaynak = `data/sources.json`'da bir satır + (gerekiyorsa) `jobwatch/connectors/` altında bir sınıf + kaydedilmiş gerçek sayfayla bir test.

## 1. Sayfayı tanı (15 dk)

1. Kariyer sayfasını tarayıcıda açın, ilan listesinin nereden geldiğine bakın (Geliştirici araçları › Ağ › Fetch/XHR):
   - **JSON ucu** varsa (Workday `/wday/cxs/...`, Oracle `hcmRestApi`, iCIMS, özel `/api/...`) → JsonApi, en sağlam yol.
   - **HTML'e gömülü JSON** (React hydrate, `__NEXT_DATA__`, `Components.X,{...}`) → EmbeddedJson.
   - **Sunucu HTML** (liste satırları sayfa kaynağında görünüyor) → ServerHtml.
   - **JSON-LD** (`script[type=application/ld+json]` içinde `JobPosting`) → detayda önce o kullanılır.
   - Liste yalnız JavaScript ile geliyorsa: `uv run python scripts/playwright_probe.py <URL> scripts/samples/x` iç uçları ve render edilmiş HTML'i kaydeder (sistemdeki Edge ile, ayrıca Chromium indirmez). Çoğu zaman bulunan JSON ucu httpx ile doğrudan çağrılabilir.
2. Bilinen platformlardan biriyse (Workday, Oracle HCM, iCIMS, HRPeak, Katılbize) yeni sınıf gerekmez: aynı `connector_type` ile `sources.json`'a satır eklemek yeter.

## 2. Örnek sayfaları kaydet (10 dk)

Ağ isteği atan her şey kullanıcının terminalinde çalışır (geliştirme ortamının proxy'si iş sitelerini 407 ile keser).

```powershell
# list.txt: her satır "URL<TAB>dosya"
.venv\Scripts\python.exe scripts\fetch_sample.py scripts\samples\yeni\list.txt
```

Liste sayfası, bir detay sayfası ve varsa boş liste ("açık pozisyon yok") örneği alın. Testte kullanılacakları `tests/fixtures/<connector>/` altına kopyalayın.

## 3. Connector yaz (45 dk)

`jobwatch/connectors/<ad>.py`:

```python
@register
class OrnekConnector:
    connector_type = "ornek"          # sources.json'daki connector_type
    kind = "ServerHtml"               # miss eşiği bundan gelir (db/seed.py MISS_THRESHOLD_BY_KIND)
    expect = SchemaExpectation(min_items=0)

    async def probe(self, source, ctx) -> ProbeResult: ...   # liste ucuna bir istek, yapı beklenen gibi mi
    async def fetch(self, source, ctx) -> ConnectorResult: ...
```

Kurallar:

- Ağ yalnız `ctx.client` (PoliteClient: host başına hız sınırı, yeniden deneme, sistem sertifikaları).
- Her ilan bir `RawJob`: `external_id` kaynak içinde kalıcı olmalı (URL'deki kod, referans no). Başlık değişince değişen bir alan seçmeyin.
- `ctx.known_ids` içindeki ilanların detay sayfasını yeniden çekmeyin: `description_html=None`, `raw_json={"detail_skipped": True}`; açıklama veritabanındaki kayıttan korunur.
- Sonuç bayrakları kapanış mantığını belirler:
  - `is_complete=True` yalnız liste eksiksiz okunduysa (sayfalama bitti, hata yok). Eksik turda kaçan ilanlar "kaldırıldı" sayılmaz.
  - `legitimate_zero=True` sayfa açıkça "ilan yok" diyorsa.
  - `structure_suspect=True` beklenen işaretleyici (CSS sınıfı, JSON anahtarı) yoksa; kaynak sağlığında uyarı olur, kapanış yapılmaz.
- Toplayıcı (birçok şirketin ilanı) ise `pipeline.company_match.match_company` ile listedeki şirketi bulun, `raw_json["company_canonical"]`'a yazın; kod ilanı o şirkete bağlar.
- Yeni dosyayı `jobwatch/connectors/__init__.py` içindeki içe aktarma listesine ekleyin.

## 4. sources.json satırı (10 dk)

```json
{
  "key": "ornek:sirket-adi",
  "company_canonical_name": "sirket-adi",
  "kind": "ServerHtml",
  "connector_type": "ornek",
  "base_url": "https://kariyer.ornek.com.tr",
  "config": {"list_path": "/ilanlar"},
  "schema_expectation": {"required_fields": ["title", "url"], "min_items": 0},
  "rate_limit_per_sec": 0.5,
  "priority": 2,
  "confidence": "orta",
  "is_active": true,
  "phase": 5,
  "notes": "ne zaman, neye bakılarak eklendi"
}
```

`company_canonical_name` `data/companies.json`'da olmalı (yoksa oraya da şirket satırı ekleyin ya da panel › Şirketler › "Listeye ekle"yi kullanın). Sonra `uv run jobwatch init-db` (seed günceller).

## 5. Test ve ilk tur (30 dk)

1. `tests/test_connectors_*.py` dosyalarından uygun olanına respx ile kaydedilmiş sayfaları dönen bir test: ilan sayısı, bir ilanın başlık/şehir/tarih alanları, detay açıklaması, boş liste durumu, `known_ids` ile detay atlanması. Örnekler: `tests/test_connectors_sites.py`, `tests/test_connectors_boards.py`.
2. `uv run pytest`
3. Terminalde: `uv run jobwatch probe ornek:sirket-adi`, sonra `uv run jobwatch run --source ornek:sirket-adi`.
4. Panel › Kaynak sağlığı'nda kaynak yeşil mi, panel › Tüm ilanlar'da ilanlar doğru sınıflanmış mı bakın. Yanlış sınıflanan başlık için İlan detayı › elle etiket; tekrar eden bir kalıpsa `data/taxonomy.json` + `uv run jobwatch reclassify`.

## Yalnız duyuru sayfası olan kurumlar

İlan listesi olmayan, duyuruyu sayfa metnine yazan kurumlar (kamu bankaları, BDDK) için kod gerekmez: `connector_type: "pagehash"`, `base_url` tam sayfa adresi, isterseniz `config.content_selector`. İçerik değişince sabah özetinin Operasyon bölümüne "Duyuru sayfası değişti" düşer.
