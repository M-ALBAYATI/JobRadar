"""Kaynak yanitlarini tests/fixtures altina kaydeder ve yapisini ozetler.

Kullanim:  .venv\\Scripts\\python.exe scripts\\explore.py [etiket ...]
"""
import json
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"

TARGETS = {
    "workday_ing_list": ("POST", "https://ing.wd3.myworkdayjobs.com/wday/cxs/ing/ICSGBLCOR/jobs",
                         {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Istanbul"}),
    "workday_citi_list": ("POST", "https://citi.wd5.myworkdayjobs.com/wday/cxs/citi/2/jobs",
                          {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Istanbul"}),
    "oracle_bupa_list": ("GET",
                         "https://elvh.fa.em2.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
                         "?onlyData=true&expand=requisitionList.secondaryLocations,flexFieldsFacet.values"
                         "&finder=findReqs;siteNumber=CX_2001,facetsList=LOCATIONS%3BWORK_LOCATIONS%3BWORKPLACE_TYPES%3BTITLES%3BCATEGORIES%3BORGANIZATIONS%3BPOSTING_DATES%3BFLEX_FIELDS,limit=50,sortBy=POSTING_DATES_DESC",
                         None),
    "icims_axa_list": ("GET", "https://careers.axa.com/api/jobs?location=T%C3%BCrkiye&page=1&lang=tr-TR", None),
    "ibtech_list": ("GET", "https://ibtech.com.tr/api/HRApplication/GetJobOpportunityList", None),
}


def fetch(method, url, body):
    headers = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Accept-Language": "tr-TR,tr;q=0.9"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30, context=ssl.create_default_context()) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def shape(obj, depth=0, maxd=3):
    pad = "  " * depth
    if isinstance(obj, dict):
        for k, v in list(obj.items())[:25]:
            t = type(v).__name__
            sample = "" if isinstance(v, (dict, list)) else f" = {str(v)[:70]!r}"
            print(f"{pad}{k}: {t}{sample}")
            if depth < maxd and isinstance(v, (dict, list)):
                shape(v, depth + 1, maxd)
    elif isinstance(obj, list):
        print(f"{pad}[{len(obj)} öğe]")
        if obj and depth < maxd:
            shape(obj[0], depth + 1, maxd)


def main(only):
    FIX.mkdir(parents=True, exist_ok=True)
    for name, (method, url, body) in TARGETS.items():
        if only and name not in only:
            continue
        code, raw = fetch(method, url, body)
        print(f"\n===== {name}  HTTP {code}  {len(raw)} bayt")
        try:
            obj = json.loads(raw)
        except Exception:
            print(raw[:300])
            continue
        sub = FIX / name.split("_")[0]
        sub.mkdir(exist_ok=True)
        (sub / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        shape(obj)


if __name__ == "__main__":
    main(set(sys.argv[1:]))
