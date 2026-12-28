"""Exercise the file:// playground after running scripts/build_web.py."""

import json
import os
from pathlib import Path

from playwright.sync_api import Browser, Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "output" / "JustYAML.html"


def check_examples(page: Page) -> None:
    examples = {
        "Booleans": {"country", "express", "tracking"},
        "Numbers": {"permissions", "octal", "scale"},
        "Aliases": {"defaults.debug", "worker.debug", "scheduler.debug"},
        "Duplicate keys": set(),
        "Block text": set(),
        "Documents": {"[0].active"},
    }
    expect(page.get_by_role("button", name="Booleans")).to_have_attribute("aria-pressed", "true")
    for name, paths in examples.items():
        if name != "Booleans":
            page.get_by_role("button", name=name, exact=True).click()
        expect(page.locator("#status")).to_have_attribute("data-state", "ready")
        actual = page.locator("#changes tr td:first-child").all_text_contents()
        assert sorted(actual) == sorted(paths), (name, actual)
        if name == "Booleans":
            # The quoted region is identical even though it has the same text as country.
            expect(page.locator("#justyaml .mark")).to_have_text(['"NO"', '"yes"', '"on"'])
            expect(page.locator("#pyyaml .mark")).to_have_text(["false", "true", "true"])
        if name == "Duplicate keys":
            expect(page.locator("#justyaml")).to_contain_text("Duplicate")
            assert json.loads(page.locator("#pyyaml").inner_text())["server"]["port"] == 3000
        else:
            expect(page.locator("#count")).to_have_text(str(len(paths)))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name


def check_editor(page: Page) -> None:
    source = page.locator("#source")
    original = source.input_value()
    page.get_by_role("button", name="Event stream").click()
    events = page.locator("#events")
    expect(events).to_be_visible()
    assert events.inner_text().count("+DOC ---") == 2

    source.fill("id: 9007199254740993\nx.y: on\nx: {y: 'on'}\n")
    source.press("Control+Enter")
    expect(events).to_contain_text("9007199254740993")
    expect(page.locator("#justyaml")).to_contain_text("9007199254740993")
    expect(page.locator("#pyyaml")).to_contain_text("9007199254740993")
    expect(page.locator("#changes tr td:first-child")).to_have_text('["x.y"]')
    expect(page.locator("#justyaml .mark")).to_have_text(['"on"'])

    text = "city: Zürich\nopen: yes\n# 雪\n"
    source.fill(text)
    source.press("Control+Enter")
    expect(events).to_contain_text("=VAL :Zürich")
    page.get_by_role("button", name="JSON output").click()
    assert json.loads(page.locator("#justyaml").inner_text()) == {"city": "Zürich", "open": "yes"}
    assert json.loads(page.locator("#pyyaml").inner_text()) == {"city": "Zürich", "open": True}
    with page.expect_download() as download:
        page.get_by_role("button", name="Download source").click()
    assert download.value.suggested_filename.endswith(".yaml")
    assert download.value.path().read_bytes() == text.encode("utf-8")

    page.get_by_role("button", name="Reset example").click()
    expect(source).to_have_value(original)
    expect(page.locator("#justyaml")).to_contain_text('"second"')
    expect(page.locator("#changes tr")).to_have_count(1)
    for name, content in [("Open guide", "YAML 1.2"), ("Licenses", "Pyodide")]:
        page.get_by_role("button", name=name).click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text(content)
        dialog.get_by_role("button", name="Close").click()
        expect(dialog).to_be_hidden()


def check_offline(browser: Browser, width: int, height: int) -> None:
    errors: list[str] = []
    page = browser.new_page(offline=True, viewport={"width": width, "height": height})

    def check_url(url: str) -> None:
        if url != HTML.as_uri() and not url.startswith(("blob:", "data:")):
            errors.append(f"Unexpected request to {url}")

    page.context.on("request", lambda request: check_url(request.url))
    page.on("websocket", lambda socket: check_url(socket.url))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.goto(HTML.as_uri())
    expect(page.locator("#status")).to_have_attribute("data-state", "ready", timeout=60_000)
    assert page.evaluate("!navigator.onLine")
    source = page.locator("#source").bounding_box()
    left = page.locator("#justyaml").bounding_box()
    right = page.locator("#pyyaml").bounding_box()
    assert source and left and right
    assert left["x"] + left["width"] <= right["x"]
    if width == 390:
        assert source["y"] + source["height"] <= left["y"]
    else:
        assert source["x"] + source["width"] <= left["x"]
    check_examples(page)
    check_editor(page)
    page.close()
    assert not errors, errors
    print(
        f"Chromium {width}x{height} offline=ok examples=ok editor=ok dialogs=ok "
        "layout=ok download=ok external=0 errors=0"
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    if not HTML.is_file():
        raise SystemExit("Build output/JustYAML.html first with python scripts/build_web.py")
    browsers = ROOT / ".cache" / "browsers"
    if browsers.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))
    with sync_playwright() as pw:
        chromium = pw.chromium.launch()
        try:
            check_offline(chromium, 1440, 900)
            check_offline(chromium, 390, 844)
        finally:
            chromium.close()
