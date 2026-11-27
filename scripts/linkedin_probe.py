"""LinkedIn guest: sources.json sorgularini tek tek dener, HTTP durumunu ve kart sayisini yazar."""

import json
import ssl
import time

import httpx

from jobwatch.connectors.linkedin import parse_cards

src = [s for s in json.load(open("data/sources.json", encoding="utf-8")) if s["key"] == "linkedin_guest:tr"][0]
url = src["base_url"] + src["config"]["search_path"]
headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
with httpx.Client(verify=ssl.create_default_context(), headers=headers, timeout=30) as client:
    for q in src["config"]["company_queries"]:
        r = client.get(url, params={"keywords": q, "location": "Türkiye", "start": 0})
        print(r.status_code, len(parse_cards(r.text)) if r.status_code == 200 else r.headers.get("retry-after"), q, flush=True)
        time.sleep(3)
print("BITTI")
