"""Softtech SuccessFactors (eski kariyer sitesi): boş aramayla 'İş Ara' tıklanır, DWR yanıtı ve sonuç listesi kaydedilir."""

import asyncio

from playwright.async_api import async_playwright

URL = "https://career2.successfactors.eu/career?company=softtechya"


async def main() -> None:
    replies = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, channel="msedge")
        page = await browser.new_page(locale="tr-TR")

        async def on_response(response):
            if ".dwr" in response.url:
                replies.append((response.url, await response.text()))

        page.on("response", on_response)
        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await page.get_by_role("button", name="İş Ara").first.click()
        await page.wait_for_load_state("networkidle")
        await page.wait_for_timeout(3000)
        html = await page.content()
        open("scripts/samples/faz4/softtech_search_rendered.html", "w", encoding="utf-8").write(html)
        await browser.close()
    with open("scripts/samples/faz4/softtech_dwr.txt", "w", encoding="utf-8") as f:
        for url, body in replies:
            f.write(f"### {url}\n{body}\n\n")
    print("DWR yanıtı:", len(replies), [u.split("/")[-1] for u, _ in replies])
    print("BITTI")


asyncio.run(main())
