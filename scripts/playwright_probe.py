"""JS ile yüklenen kariyer sayfalarının iç uçlarını bulur: sayfayı Chromium'da açar, XHR/fetch isteklerini ve
render edilmiş HTML'i kaydeder. python scripts/playwright_probe.py URL çıktı_öneki"""

import asyncio
import json
import sys

from playwright.async_api import async_playwright


async def main(url: str, prefix: str) -> None:
    calls = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="msedge")  # sistemdeki Edge: ayrı Chromium indirmeye gerek yok
        page = await browser.new_page(locale="tr-TR")

        async def on_response(response):
            if response.request.resource_type in ("xhr", "fetch"):
                try:
                    body = await response.text()
                except Exception:  # noqa: BLE001
                    body = ""
                calls.append({
                    "url": response.url, "method": response.request.method, "status": response.status,
                    "post": response.request.post_data, "size": len(body), "body": body[:4000],
                })

        page.on("response", on_response)
        await page.goto(url, wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(4000)
        open(f"{prefix}_rendered.html", "w", encoding="utf-8").write(await page.content())
        await browser.close()
    json.dump(calls, open(f"{prefix}_calls.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for c in calls:
        print(c["status"], c["method"], c["size"], c["url"][:150], flush=True)
    print("BITTI", len(calls))


asyncio.run(main(sys.argv[1], sys.argv[2]))
