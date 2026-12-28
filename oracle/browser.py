"""Serve the static build from memory through Playwright. Any external request fails."""
import json
import mimetypes
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

root = Path("web/dist").resolve()
out = Path("output/playwright")
out.mkdir(exist_ok=True, parents=True)
if Path(".cache/browsers").is_dir():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".cache/browsers").resolve())
mimetypes.add_type("application/wasm", ".wasm")
mimetypes.add_type("text/javascript", ".js")


def serve(route):
    url = urlsplit(route.request.url)
    file = (root / url.path.lstrip("/")).resolve()
    if url.netloc != "justyaml.test" or root not in file.parents or not file.is_file():
        errors.append(route.request.url)
        route.abort()
    else:
        mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        route.fulfill(body=file.read_bytes(), content_type=mime)


with sync_playwright() as pw:
    browser = pw.chromium.launch()
    for width, height in [(1440, 900), (390, 844)]:
        errors = []
        page = browser.new_page(viewport={"width": width, "height": height})
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.route("**/*", serve)
        page.goto("https://justyaml.test/index.html")
        expect(page.locator("#status")).to_have_attribute("data-state", "ready", timeout=60000)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=out / f"comparison-{width}.png", full_page=True)
        source = page.locator("#source")
        source.fill("country: NO\nflag: yes\nfeature: on\n")
        page.locator("#run").click()
        expect(page.locator("#justyaml")).to_contain_text('"country"')
        assert json.loads(page.locator("#justyaml").text_content()) == {
            "country": "NO", "flag": "yes", "feature": "on"}
        assert json.loads(page.locator("#pyyaml").text_content()) == {
            "country": False, "flag": True, "feature": True}
        page.locator("#show-events").click()
        expect(page.locator("#events")).to_be_visible()
        expect(page.locator("#events")).to_contain_text("=VAL :NO")
        source.fill("x: 1\nx: 2")
        page.locator("#run").click()
        expect(page.locator("#justyaml")).to_contain_text("Duplicate")
        source.fill("ok: [1, 2, 3]")
        page.locator("#run").click()
        expect(page.locator("#justyaml")).to_contain_text('"ok"')
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.close()
        assert not errors, errors
        print(f"Chromium {width}x{height} comparison=ok events=ok recovery=ok errors=0")
    browser.close()
