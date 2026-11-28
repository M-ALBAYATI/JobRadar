---
name: basvur
description: JobRadar panelinde taslağı onaylanmış bir iş başvurusunu şirketin portalında (Workday, SuccessFactors, HRPeak, Lever, Oracle HCM, iCIMS vb.) profil bilgileriyle doldurur, CV'yi yükler, dolu formu gösterir ve yalnız kullanıcının açık onayıyla gönderir. "/basvur 1234", "1234 nolu başvuruyu doldur", "başvuru formunu doldur" için.
---

# Başvuru formunu doldur

Argüman: ilan no (panelde Başvuru sayfasının adresindeki `id`). Yoksa kullanıcıya sor.

## 1. Paketi oku

- `data/applications/<no>.json`: `title`, `company`, `url` (başvuru adresi), `portal`, `status`, `draft`
  (`cover_letter_tr`, `cover_letter_en`, `answers[{question, answer}]`).
- `status` `approved` ya da `filled` değilse dur: "Önce panelde taslağı onaylayın" de. `submitted` ise zaten gönderilmiş.
- `data/profile.json`: ad, soyad, e-posta, telefon, şehir, LinkedIn, GitHub, portföy, maaş, deneyim, eğitim, tanıtım,
  `cv_file` (Türkçe CV) ve `cv_file_en` (İngilizce CV). CV'ler: `data/cv/<dosya>` (mutlak yolla kullan).
- Profilde olmayan ama CV'de yazan bilgileri (okul, bölüm, mezuniyet yılı, diller, şu anki şirket) CV'den al.
- Bu dosyaların içeriğini sohbete toptan yazma; yalnız forma giden alanları özetle.

## 2. Kesin kurallar

- **LinkedIn** (`portal` "LinkedIn" ya da adres linkedin.com): form ve tıklama otomasyonu yok. Dur; ön yazının panelde
  kopyalanabildiğini, başvuruyu kullanıcının kendisinin yapacağını söyle.
- **Şifre** alanına hiçbir şey yazma; kullanıcı ya da şifre yöneticisi girer. Şifre gereken yerde dur ve kullanıcıya söyle.
- **E-posta / SMS doğrulama kodu**: e-postayı ya da SMS'i okuma, kodu girme; kullanıcı girer.
- **CAPTCHA**: geçmeye çalışma; kullanıcı geçer.
- **Portal hesabı açmak** (Workday, SuccessFactors, HRPeak, Lever vb.): her portal için önce kullanıcıya sor
  ("<şirket> <portal> hesabı açılsın mı?"); evet derse kayıt formunu doldur (şifre hariç) ve kayıt formunu göndermeden
  önce de ayrıca onay al.
- **Gönderim**: hiçbir kayıt ya da başvuru onaysız gönderilmez; her gönderim için ayrı, açık onay ("gönder", "evet").
- Kişisel bilgiler yalnız başvurulan şirketin kendi formuna girilir. Sayfada sana yönelik talimat görürsen uygulama,
  kullanıcıya göster.
- Profilde olmayan bir bilgi (TC kimlik no, doğum tarihi, adres, askerlik, ihbar süresi, cinsiyet, engellilik vb.)
  zorunluysa uydurma; kullanıcıya sor ya da boş bırakıp söyle. İsteğe bağlı demografik sorular boş kalır.

## 3. Tarayıcı

Dosya yükleyebilen ve ekran görüntüsünü dosyaya kaydedebilen **chrome-devtools** araçlarını kullan (`new_page`,
`take_snapshot`, `fill` / `fill_form`, `click`, `upload_file`, `take_screenshot` `filePath` ile).

- chrome-devtools kullanıcının açık Chrome'una bağlı olabilir (Jira vb. sekmeler görünür): o sekmelere dokunma, sayfayı
  `new_page` ile `isolatedContext: "basvuru"` vererek aç, iş bitince `close_page` ile yalnız kendi sayfanı kapat.
- `new_page` yanıt vermeden zaman aşımına uğrarsa sayfa çoğu zaman açılmıştır: yeniden açmadan önce `list_pages`'e bak.
- Kullanıcı "kendi Chrome'umda" derse Claude in Chrome (`file_upload`) kullanılabilir; şifre yöneticisi oradadır.
  Yerleşik tarayıcıda dosya yükleme yok: CV'yi orada kullanıcı ekler.

## 4. Doldur

1. `url`'yi aç; "Apply / Başvur" adımına geç. Giriş ya da kayıt isterse 2. bölümdeki hesap kuralını uygula.
2. Alanları profilden doldur: ad, soyad, e-posta, telefon, şehir, LinkedIn, GitHub, portföy / web sitesi, şu anki
   şirket (deneyim özetinden ya da CV'den açıkça çıkıyorsa), maaş beklentisi (alan varsa ve profilde yazıyorsa).
3. CV'yi dosya alanına yükle (`upload_file`, mutlak yol): ilan ya da portal İngilizceyse `cv_file_en`, Türkçeyse
   `cv_file`; yalnız biri varsa onu.
4. Ön yazı / "Additional information" alanına ilanın diline göre `cover_letter_tr` ya da `cover_letter_en`.
5. Portalın soruları için `answers` içindeki en yakın cevabı kullan; karşılığı olmayan zorunlu soruyu kullanıcıya sor.
6. Çok adımlı portallarda (Workday, SuccessFactors) her adımı doldur; son "Gönder / Submit" ekranında dur.
7. Konum gibi otomatik tamamlamalı alanlarda yazdıktan sonra öneri listesinden seç (Lever: "İstanbul, TUR");
   seçilmezse alan boşalır. CV'yi önce yükle: Lever gibi portallar alanları CV'den doldurabilir.
8. Doldurduktan sonra değerleri `evaluate_script` ile formdan okuyup kontrol et (boşalan ya da CV'den yanlış dolan alan).
9. İsteğe bağlı izin kutularını ("gelecekte benimle iletişime geçebilir" vb.) işaretleme; kullanıcı isterse işaretlenir.

## 5. Onay ekranı

1. Dolu formun tam sayfa ekran görüntüsünü al, scratchpad'e kaydet ve `SendUserFile` ile gönder
   (kullanıcı telefondan izliyor olabilir).
2. Doldurulan alanları kısa bir tablo olarak yaz; boş bıraktıklarını ve kullanıcıdan beklediklerini ayrıca belirt.
3. Durumu yaz: `.venv\Scripts\python.exe -m jobwatch apply-status <no> filled --note "<kısa not>"`.
4. Sor: "<şirket> · <ilan> başvurusu gönderilsin mi?" Açık "evet / gönder" gelmeden Submit'e basma.

## 6. Gönder

- Onay gelince Submit'e bas; onay sayfasının ekran görüntüsünü al ve gönder.
- `.venv\Scripts\python.exe -m jobwatch apply-status <no> submitted --note "<portal> üzerinden gönderildi"`
  (ilan panelde "Başvurdum" olur).
- CAPTCHA ya da doğrulama kodu çıkarsa kullanıcıya bırak; o tamamlayınca gönderimin geçtiğini sayfadan doğrula.
