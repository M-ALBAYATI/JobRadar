"""Örnek sayfaları indirir: python scripts/fetch_sample.py liste.txt  (satır: URL<TAB>dosya)"""
import ssl
import sys
import time

import httpx

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
with open(sys.argv[1], encoding="utf-8") as f:
    lines = f.readlines()
with httpx.Client(headers={"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"}, verify=ssl.create_default_context(),
                  follow_redirects=True, timeout=30) as client:
    for line in lines:
        if not line.strip():
            continue
        url, out = line.strip().split("\t")
        try:
            r = client.get(url)
            with open(out, "w", encoding="utf-8") as f:
                f.write(r.text)
            print(r.status_code, len(r.text), str(r.url), "->", out, flush=True)
        except Exception as e:
            print("ERR", url, repr(e), flush=True)
        time.sleep(2)
print("BITTI")
