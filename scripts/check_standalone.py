"""Exercise the file:// playground after running scripts/build_web.py."""

import json
import os
from pathlib import Path

from playwright.sync_api import Browser, Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "output" / "JustYAML.html"
WIDTHS = (320, 355, 360, 375, 390, 430, 560, 768, 820, 821, 850, 900, 960, 1000)
WIDTHS += (1024, 1190, 1280, 1440, 1920)


def check_examples(page: Page) -> None:
    examples = {
        "Booleans": {"country", "express", "tracking"},
        "Workflow": {"on", "true", "env.COUNTRY"},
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


def check_quotes(page: Page, width: int) -> None:
    source = page.locator("#source")
    preview = page.get_by_role("button", name="Preview quotes")
    apply = page.get_by_role("button", name="Apply quotes")
    undo = page.get_by_role("button", name="Undo quotes")
    dialog = page.locator("#quote-dialog")
    page.get_by_role("button", name="Workflow", exact=True).click()
    expect(preview).to_be_visible()
    original = source.input_value()
    quoted = original.replace("on: [", '"on": [').replace("NO  #", '"NO"  #')
    preview.click()
    expect(dialog).to_be_visible()
    assert page.locator("#patch .after .patch-code").all_text_contents() == [
        '"on": [push, pull_request]  # Triggers',
        '  COUNTRY: "NO"  # Norway',
    ]
    assert dialog.evaluate("e => e.scrollWidth <= e.clientWidth && e.offsetWidth <= innerWidth")
    page.screenshot(path=ROOT / f"output/playwright/preview-{width}.png")
    page.get_by_role("button", name="Cancel").click()
    expect(source).to_have_value(original)
    expect(undo).to_be_hidden()
    preview.click()
    apply.click()
    expect(source).to_have_value(quoted)
    expect(page.locator("#count")).to_have_text("0")
    expect(preview).to_be_hidden()
    with page.expect_download() as download:
        page.get_by_role("button", name="Download source").click()
    assert download.value.path().read_bytes() == quoted.encode()
    undo.click()
    expect(source).to_have_value(original)
    expect(page.locator("#count")).to_have_text("3")
    expect(preview).to_be_visible()

    # Never apply the previous result after a manual edit.
    source.fill("key: &a yes  # 雪\ncopy: *a\n---\nvalue: 'on'\n")
    expect(preview).to_be_hidden()
    source.press("Control+Enter")
    preview.click()
    expect(page.locator("#patch .after")).to_have_count(1)
    apply.click()
    expect(source).to_have_value("key: &a \"yes\"  # 雪\ncopy: *a\n---\nvalue: 'on'\n")
    expect(undo).to_be_visible()
    source.fill("invalid: [on\n")
    expect(undo).to_be_hidden()
    source.press("Control+Enter")
    expect(page.locator("#justyaml.error")).to_be_visible()
    expect(preview).to_be_hidden()

    # Quoting can cross the editor limit or the YAML implicit key limit.
    for text, reason in [
        ("key: yes\n#".ljust(65536, "x"), "editor limit"),
        ("[on, " + "x" * 1018 + "]: old", "1024"),
    ]:
        source.fill(text)
        source.press("Control+Enter")
        preview.click()
        expect(dialog).to_contain_text(reason)
        expect(apply).to_be_hidden()
        page.keyboard.press("Escape")
        expect(source).to_have_value(text)
    page.get_by_role("button", name="Booleans", exact=True).click()
    expect(page.locator("#count")).to_have_text("3")


def check_locations(page: Page, width: int) -> None:
    source = page.locator("#source")
    jump = page.locator("#jump")
    panel = page.locator("#inspector")

    def selected():
        return source.evaluate("s => s.value.slice(s.selectionStart, s.selectionEnd)")

    expect(jump).to_have_text("NO → false")
    jump.click()
    assert selected() == "NO"
    expect(page.locator("#cursor")).to_have_text("Ln 2, Col 10")
    page.get_by_role("button", name="Previous finding").click()
    assert selected() == "on"
    expect(page.locator("#issue-number")).to_have_text("3 / 3")
    page.get_by_role("button", name="Next finding").click()
    assert selected() == "NO"
    page.screenshot(path=ROOT / f"output/playwright/finding-{width}.png", full_page=True)

    # Parser coordinates exclude a leading BOM and count Unicode code points.
    text = "\ufeff🌸: [on, 'no', N]\n" + "# skip\n" * 50 + "other: [" + "雪" * 90 + ", OFF]"
    source.fill(text)
    expect(panel).to_be_hidden()
    expect(page.locator("#dirty")).to_be_visible()
    source.press("Control+Enter")
    expect(jump).to_have_text("on → true")
    jump.click()
    assert selected() == "on"
    expect(page.locator("#cursor")).to_have_text("Ln 1, Col 5")
    source.press("F8")
    assert selected() == "N"
    source.press("F8")
    assert selected() == "OFF"
    expect(page.locator("#cursor")).to_have_text("Ln 52, Col 101")
    assert source.evaluate("s => s.scrollTop > 0 && s.scrollLeft > 0")
    source.press("Shift+F8")
    assert selected() == "N"
    assert source.evaluate("s => s.scrollTop === 0 && s.scrollLeft === 0")
    assert source.input_value() == text

    source.fill("x: 1\nx: 2\n")
    source.press("Control+Enter")
    expect(jump).to_have_text("Go to error")
    jump.click()
    assert selected() == "x"
    expect(page.locator("#cursor")).to_have_text("Ln 2, Col 1")
    source.fill("a: true")
    expect(panel).to_be_hidden()
    source.press("Control+Enter")
    expect(page.locator("#count")).to_have_text("0")
    expect(panel).to_be_hidden()
    # The final projected string must count against the result size bound too.
    source.fill("[&word " + "a" * 50001 + ", *word" * 9 + "]")
    source.press("Control+Enter")
    expect(page.locator("#justyaml")).to_contain_text("Result too large")
    expect(page.locator("#pyyaml")).to_contain_text("Result too large")
    source.fill('true: 1\n"true": 2\n')
    source.press("Control+Enter")
    expect(page.locator("#justyaml")).to_contain_text("Keys collide in JSON")
    page.get_by_role("button", name="Booleans", exact=True).click()
    expect(page.locator("#count")).to_have_text("3")


def check_files(page: Page, width: int) -> None:
    source = page.locator("#source")
    button = page.get_by_role("button", name="Open local YAML file")
    preview = page.locator("#preview")

    def choose(data):
        with page.expect_file_chooser() as picker:
            button.click()
        picker.value.set_files({"name": "测试.yaml", "mimeType": "text/yaml", "buffer": data})

    def download(expected):
        with page.expect_download() as event:
            page.get_by_role("button", name="Download source").click()
        assert event.value.suggested_filename == "测试.copy.yaml"
        assert event.value.path().read_bytes() == expected

    text = "\ufeff# release\r\non: push\rregion: NO  # 雪 🌸\n"
    quoted = text.replace("on: push", '"on": push').replace(": NO", ': "NO"')
    for codec in ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"]:
        raw = text.encode(codec)
        choose(raw)
        expect(page.locator("#size")).to_contain_text(codec.upper() + " · " + str(len(raw)))
        expect(page.locator("#count")).to_have_text("3")
        download(raw)
        preview.click()
        expect(page.locator("#patch .after")).to_have_count(2)
        page.get_by_role("button", name="Apply quotes").click()
        expect(page.locator("#count")).to_have_text("0")
        download(quoted.encode(codec))
        page.get_by_role("button", name="Undo quotes").click()
        expect(page.locator("#count")).to_have_text("3")
        download(raw)
    page.screenshot(path=ROOT / f"output/playwright/file-{width}.png", full_page=True)
    old = source.input_value()
    for invalid, message in [
        (b"\x80\x80", "Invalid utf-8"),
        (b"a" * 65537, "editor limit"),
        (b"a" * 262145, "256 KiB"),
    ]:
        choose(invalid)
        expect(page.locator("#toast")).to_contain_text(message)
        expect(button).to_be_enabled()
        assert source.input_value() == old
        download(raw)
    source.fill("manual: 雪\n")
    expect(page.locator("#toast")).to_contain_text("UTF-8")
    with page.expect_download() as event:
        page.get_by_role("button", name="Download source").click()
    assert event.value.path().read_bytes() == "manual: 雪\n".encode()
    page.get_by_role("button", name="Booleans", exact=True).click()
    expect(page.locator("#count")).to_have_text("3")


def check_widths(page: Page, width: int, height: int) -> None:
    # Check both sides of each breakpoint while the preview action is visible.
    expect(page.locator("#preview")).to_be_visible()
    for size in WIDTHS:
        page.set_viewport_size({"width": size, "height": height})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), size
        assert page.locator("#inspector").evaluate("bar => bar.scrollWidth <= bar.clientWidth"), (
            size
        )
        assert page.locator(".input .bar").evaluate(
            """bar => {
                const title = bar.querySelector("h2");
                return bar.scrollWidth <= bar.clientWidth &&
                    title.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(title).lineHeight));
            }"""
        ), size
    page.set_viewport_size({"width": width, "height": height})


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
    check_quotes(page, width)
    check_locations(page, width)
    check_files(page, width)
    check_widths(page, width, height)
    page.close()
    assert not errors, errors
    print(
        f"Chromium {width}x{height} offline=ok examples=ok editor=ok dialogs=ok "
        f"layout=ok widths={len(WIDTHS)} download=ok quotes=ok undo=ok limits=ok "
        "locations=ok file_codecs=5 external=0 errors=0"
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
