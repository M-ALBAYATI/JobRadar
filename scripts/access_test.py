"""Faz 0 erisim testi: kaynak sitelere bu makineden ulasilabiliyor mu?

Kullanim:  py -3.12 -I scripts\\access_test.py
Sonuc ekrana yazilir ve scripts\\access_test_result.txt dosyasina kaydedilir.
Yalnizca stdlib kullanir; paket kurulumu gerektirmez.
"""
import json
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

TARGETS = [
    # (etiket, yontem, url, json govde veya None)
    ("PyPI", "GET", "https://pypi.org/simple/uv/", None),
    ("ING Workday CXS", "POST", "https://ing.wd3.myworkdayjobs.com/wday/cxs/ing/ICSGBLCOR/jobs",
     {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": "Istanbul"}),
    ("Citi Workday CXS", "POST", "https://citi.wd5.myworkdayjobs.com/wday/cxs/citi/2/jobs",
     {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": "Turkey"}),
    ("Bupa Oracle HCM", "GET",
     "https://elvh.fa.em2.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
     "?onlyData=true&expand=requisitionList&finder=findReqs;siteNumber=CX_2001,limit=5,offset=0", None),
    ("AXA iCIMS sayfa", "GET", "https://careers.axa.com/careers-home/jobs?lang=tr-TR", None),
    ("AXA iCIMS api", "GET", "https://careers.axa.com/api/jobs?lang=tr-TR&page=1", None),
    ("IBTech JSON", "GET", "https://ibtech.com.tr/api/HRApplication/GetJobOpportunityList", None),
    ("Garanti kariyer", "GET", "https://kariyer.garantibbva.com.tr/tum-kariyer-firsatlari", None),
    ("Kuveyt Turk Katilbize", "GET", "https://katilbize.com/w/kt/ilan/site.aspx", None),
    ("Architecht HRPeak", "GET", "https://join.architecht.com/jobs", None),
    ("Ziraat Teknoloji HRPeak", "GET", "https://ziraatteknoloji.hrpeak.com/jobs", None),
    ("Albaraka HRPeak", "GET", "https://albaraka.hrpeak.com/jobs", None),
    ("Vakif Katilim HRPeak", "GET", "https://vakifkatilim.bizdekariyer.com/jobs", None),
    ("Emlak Katilim HRPeak", "GET", "https://kariyer.aynicatialtinda.com.tr/jobs", None),
    ("Is Bankasi ilan listesi", "GET", "https://ik.isbank.com.tr/is-ilanlari-listesi", None),
    ("Softtech SuccessFactors", "GET", "https://career2.successfactors.eu/career?company=softtechya", None),
    ("Akbank portal", "GET", "https://kariyer.akbank.com/shared/advert-list", None),
    ("Colendi kariyer", "GET", "https://colendi.com/career", None),
    ("Kariyer.net arama", "GET", "https://www.kariyer.net/is-ilanlari/yazilim", None),
    ("Secretcv", "GET", "https://www.secretcv.com/", None),
    ("Jooble", "GET", "https://jooble.org/", None),
    ("LinkedIn guest arama", "GET",
     "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords=yazilim&location=Istanbul&start=0", None),
    ("Telegram Bot API", "GET", "https://api.telegram.org/", None),
    ("Anthropic API", "GET", "https://api.anthropic.com/", None),
]


def probe(method, url, body):
    data = None
    headers = {"User-Agent": UA, "Accept": "application/json, text/html;q=0.9, */*;q=0.8"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    ctx = ssl.create_default_context()
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            raw = resp.read(4000)
            ms = int((time.time() - t0) * 1000)
            ctype = resp.headers.get("Content-Type", "")
            return resp.status, ms, ctype, raw
    except urllib.error.HTTPError as e:
        ms = int((time.time() - t0) * 1000)
        try:
            raw = e.read(2000)
        except Exception:
            raw = b""
        return e.code, ms, e.headers.get("Content-Type", "") if e.headers else "", raw
    except Exception as e:  # DNS, TLS, timeout, proxy
        ms = int((time.time() - t0) * 1000)
        return 0, ms, type(e).__name__ + ": " + str(e)[:120], b""


def main():
    out = []
    print(f"{'kod':>4} {'ms':>6}  {'etiket':<26} not")
    for label, method, url, body in TARGETS:
        code, ms, ctype, raw = probe(method, url, body)
        note = ctype[:60]
        low = raw[:4000].lower()
        if code == 200 and (b"perimeterx" in low or b"px-captcha" in low or b"_pxhc" in low):
            note += " | PerimeterX challenge"
        if code == 200 and b"cf-chl" in low:
            note += " | Cloudflare challenge"
        line = f"{code:>4} {ms:>6}  {label:<26} {note}"
        print(line)
        out.append(line + "\n    " + url)
    Path(__file__).with_name("access_test_result.txt").write_text(
        time.strftime("%Y-%m-%d %H:%M") + "\n" + "\n".join(out) + "\n", encoding="utf-8"
    )
    print("\nSonuc: scripts/access_test_result.txt")


if __name__ == "__main__":
    sys.exit(main())
