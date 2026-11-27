"""Kariyer.net ve LinkedIn guest arama yanitlarinin icerigini kontrol eder.

Kullanim:  py -3.12 -I scripts\\kariyer_probe.py
HTML ornekleri scripts\\samples\\ altina kaydedilir; ekrana ozet yazilir.
"""
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
TARGETS = {
    "kariyer_yazilim": "https://www.kariyer.net/is-ilanlari/yazilim",
    "kariyer_yazilim_detay_yok": "https://www.kariyer.net/is-ilanlari/yazilim?dt=1",
    "linkedin_guest": (
        "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search"
        "?keywords=yaz%C4%B1l%C4%B1m&location=T%C3%BCrkiye&f_TPR=r86400&start=0"
    ),
    "secretcv_yazilim": "https://www.secretcv.com/is-ilanlari?q=yaz%C4%B1l%C4%B1m",
}
MARKERS = {
    "perimeterx": [b"perimeterx", b"px-captcha", b"_pxhc", b"human verification", b"Access to this page has been denied"],
    "cloudflare": [b"cf-chl", b"Just a moment"],
    "jobposting_jsonld": [b'"@type":"JobPosting"', b'"@type": "JobPosting"'],
}


def fetch(url):
    req = urllib.request.Request(
        url,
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


def main():
    out_dir = Path(__file__).with_name("samples")
    out_dir.mkdir(exist_ok=True)
    for name, url in TARGETS.items():
        code, body = fetch(url)
        (out_dir / f"{name}.html").write_bytes(body)
        low = body.lower()
        title = re.search(rb"<title[^>]*>(.*?)</title>", body, re.S | re.I)
        title = title.group(1).decode("utf-8", "ignore").strip()[:90] if title else "-"
        hits = {k: any(m.lower() in low for m in v) for k, v in MARKERS.items()}
        links_ilan = len(re.findall(rb'href="[^"]*/is-ilani/[^"]*"', body))
        links_li = len(re.findall(rb'href="https://[a-z]+\.linkedin\.com/jobs/view/[^"]*"', body))
        print(f"{name:<28} kod={code} bayt={len(body):>7} ilan_link={links_ilan:>3} li_job_link={links_li:>3} "
              f"px={hits['perimeterx']} cf={hits['cloudflare']} jsonld={hits['jobposting_jsonld']}")
        print(f"    title: {title}")
    print(f"\nOrnekler: {out_dir}")


if __name__ == "__main__":
    sys.exit(main())
