"""Kariyer.net sektor sayfalarini duz HTTP ile dener (kw= aramasi PerimeterX tetikliyor).

Kullanim:  py -3.12 -I scripts\\kariyer_sector_probe.py
Her sayfa icin: HTTP kodu, ilan linki sayisi, sayfa sayisi, ilk 8 ilan (baslik | sirket | zaman).
HTML ornekleri scripts\\samples\\ altina kaydedilir.
"""
import html
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
BASE = "https://www.kariyer.net"
PAGES = {
    "sektor_bankacilik": "/is-ilanlari/bankacilik",
    "sektor_sigortacilik": "/is-ilanlari/sigortacilik",
    "sektor_finans_ekonomi": "/is-ilanlari/finans-ekonomi",
    "sektor_bankacilik_cp2": "/is-ilanlari/bankacilik?cp=2",
    "sektor_yazilim_cp2": "/is-ilanlari/yazilim?cp=2",
    "pozisyon_yazilim_gelistirici": "/is-ilanlari/yazilim-gelistirici",
}


def fetch(path):
    req = urllib.request.Request(
        BASE + path,
        headers={
            "User-Agent": UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25, context=ssl.create_default_context()) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:
        return 0, (type(e).__name__ + ": " + str(e)).encode()


def summarize(body):
    text = body.decode("utf-8", "ignore")
    links = re.findall(r'href="(/is-ilani/[^"]+)"', text)
    uniq = list(dict.fromkeys(links))
    pages = re.search(r"(\d+) sayfa içerisinden", text)
    denied = "Access to this page has been denied" in text or "px-captcha" in text.lower()
    # kart basliklari: <a href="/is-ilani/..." ...>BASLIK</a> yakinindaki metinler
    cards = []
    for m in re.finditer(r'<a[^>]+href="(/is-ilani/[^"]+)"[^>]*>(.*?)</a>', text, re.S):
        title = re.sub(r"<[^>]+>", " ", m.group(2))
        title = html.unescape(re.sub(r"\s+", " ", title)).strip()
        if title and len(title) > 3:
            cards.append((title[:60], m.group(1)))
        if len(cards) >= 8:
            break
    return uniq, (pages.group(1) if pages else "-"), denied, cards


def main():
    out_dir = Path(__file__).with_name("samples")
    out_dir.mkdir(exist_ok=True)
    for name, path in PAGES.items():
        code, body = fetch(path)
        (out_dir / f"{name}.html").write_bytes(body)
        uniq, pages, denied, cards = summarize(body)
        print(f"{name:<30} kod={code} bayt={len(body):>7} ilan_link={len(uniq):>3} sayfa={pages:<3} denied={denied}")
        for t, href in cards[:8]:
            print(f"    - {t}  ->  {href[:70]}")
        time.sleep(3)
    print(f"\nOrnekler: {out_dir}")


if __name__ == "__main__":
    sys.exit(main())
