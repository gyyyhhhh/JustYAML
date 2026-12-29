"""Exercise the file:// playground after running scripts/build_web.py."""

import json
import os
from base64 import b64encode
from pathlib import Path

from check_playground import check_keyboard, check_sharing, check_site, check_theme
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
        "Types": {"released", "starts", "payload"},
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
        if name == "Types":
            expect(page.locator("#changes tr td:last-child small")).to_have_text(
                ["date", "datetime", "bytes"]
            )
            expect(page.locator("#justyaml .mark")).to_have_count(3)
            expect(page.locator("#pyyaml .mark")).to_have_count(3)
            for index, expected in enumerate(["date", "datetime", "bytes"]):
                page.locator(".path-link").nth(index).click()
                expect(page.locator("#left-type")).to_have_text("string")
                expect(page.locator("#right-type")).to_have_text(expected)
                page.keyboard.press("Escape")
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


def run_text(page: Page, text: str) -> None:
    source = page.locator("#source")
    source.fill(text)
    source.press("Control+Enter")
    expect(page.locator("#status")).to_have_attribute("data-state", "ready")
    assert page.locator("#paint").text_content() == text + "\n"


def check_highlight(page: Page) -> None:
    run_text(page, "items:\n  - 2026-01-01: on\n  - !!binary YQ==: value")
    for side in ("justyaml", "pyyaml"):
        expect(page.locator(f"#{side} .key.mark")).to_have_text(['"2026-01-01"', '"YQ=="'])
    expect(page.locator("#pyyaml .bool.mark")).to_have_text("true")
    run_text(
        page,
        "\ufeff---\n# overview\nname: &n !!str foo#bar  # note\nref: *n\n"
        'title: "snow # 雪"\nbody: |- # literal\n  # text\n  *not-an-alias\n'
        "folded:\n  >+\n    # text\nnext: !custom end # last\n...\n",
    )
    for css, content in {
        "doc": ["---", "..."],
        "comment": ["# overview", "# note", "# literal", "# last"],
        "tag": ["!!str", "!custom"],
        "anchor": ["&n"],
        "alias": ["*n"],
        "block-head": ["|-", ">+"],
    }.items():
        assert page.locator("#paint ." + css).all_text_contents() == content
    assert "foo#bar" in page.locator("#paint .str").all_text_contents()
    run_text(page, "a: \"two\n  # lines\"\nb: 'can''t # stop'\nc: !<tag:yaml.org,2002:str> test")
    expect(page.locator("#paint .comment")).to_have_count(0)
    expect(page.locator("#paint .tag")).to_have_text("!<tag:yaml.org,2002:str>")
    run_text(page, "[a, b]: 1\n? {y: 2, x: one}\n: ok\n")
    assert json.loads(page.locator("#justyaml").inner_text()) == {
        '["a", "b"]': 1,
        '{"x": "one", "y": 2}': "ok",
    }
    expect(page.locator("#pyyaml.error")).to_be_visible()
    expect(page.locator("#copy-json")).to_be_disabled()
    expect(page.locator("#download-json")).to_be_enabled()
    run_text(page, "!!omap\n- player: 65\n- other: 63\n")
    assert json.loads(page.locator("#pyyaml").inner_text()) == [["player", 65], ["other", 63]]
    expect(page.locator("#changes tr")).to_have_count(2)
    # Strings with escaped quotes, exponents, repeated values and long outputs
    # must not shift the indexes of subsequent differences.
    run_text(page, 'v: [1.0e+40, "x\\"on", true, null, ' + "a" * 30000 + ', on, "on", no]')
    expect(page.locator("#justyaml .mark")).to_have_text(['"on"', '"no"'])
    expect(page.locator("#pyyaml .mark")).to_have_text(["true", "false"])
    expect(page.locator("#justyaml .num")).to_have_text("1e+40")


def download_bytes(page: Page, button: str, filename: str) -> bytes:
    with page.expect_download() as event:
        page.locator("#download-" + button).click()
    assert event.value.suggested_filename == filename
    return event.value.path().read_bytes()


def check_exports(page: Page, width: int) -> None:
    page.evaluate("""Object.defineProperty(navigator, "clipboard", {configurable: true,
        value: {writeText: async text => { window.copied = text; }}})""")
    run_text(page, 'id: 9007199254740993\n"名|<b>": on\n')
    page.locator(".path-link").click()
    dialog = page.locator("#difference")
    expect(dialog).to_be_visible()
    expect(page.locator("#difference-path")).to_have_text('["名|<b>"]')
    expect(page.locator("#left-cell")).to_have_text('"on"')
    expect(page.locator("#right-cell")).to_have_text("true")
    expect(page.locator("#left-type")).to_have_text("string")
    expect(page.locator("#right-type")).to_have_text("boolean")
    assert dialog.evaluate("e => e.scrollWidth <= e.clientWidth && e.offsetWidth <= innerWidth")
    page.screenshot(path=ROOT / f"output/playwright/detail-{width}.png")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    page.locator("#copy-json").click()
    report = json.loads(page.evaluate("window.copied"))
    assert report == {
        "shown": 1,
        "total": 1,
        "differences": [
            {
                "path": '["名|<b>"]',
                "justyaml": {"type": "string", "text": '"on"', "shortened": False},
                "pyyaml": {"type": "boolean", "text": "true", "shortened": False},
            }
        ],
    }
    page.locator("#copy-markdown").click()
    text = page.evaluate("window.copied")
    assert "名&#124;&#60;b&#62;" in text and "(string)" in text and "<b>" not in text
    output = download_bytes(page, "json", "example.json")
    assert json.loads(output) == {"id": 9007199254740993, "名|<b>": "on"}
    page.locator("#show-events").click()
    events = download_bytes(page, "events", "example.events.txt")
    assert events.decode() == page.locator("#events").inner_text() + "\n"
    assert events.startswith(b"+STR\n") and events.endswith(b"-STR\n")
    page.locator("#show-values").click()
    page.locator("#source").fill("bad: [")
    for button in ("copy-json", "copy-markdown", "download-json", "download-events"):
        expect(page.locator("#" + button)).to_be_disabled()
    page.locator("#source").press("Control+Enter")
    expect(page.locator("#justyaml.error")).to_be_visible()
    expect(page.locator("#download-events")).to_be_disabled()
    expect(page.locator("#download-json")).to_be_disabled()
    check_report_limits(page)


def check_report_limits(page: Page) -> None:
    run_text(page, "on: " + "x" * 5000 + "\n" + "".join(f"k{i}: yes\n" for i in range(102)))
    expect(page.locator("#count")).to_have_text("104")
    expect(page.locator(".path-link")).to_have_count(100)
    page.locator(".path-link").first.click()
    expect(page.locator("#left-type")).to_contain_text("4,096")
    expect(page.locator("#right-type")).to_have_text("missing")
    page.keyboard.press("Escape")
    page.evaluate(
        "() => { navigator.clipboard.writeText = async () => {throw new Error('Denied')}; }"
    )
    page.locator("#copy-json").click()
    expect(page.locator("#copy-manually")).to_be_visible()
    data = json.loads(page.evaluate("getSelection().toString()"))
    assert data["total"] == 104 and data["shown"] == len(data["differences"]) == 100
    first = data["differences"][0]
    assert first["justyaml"]["shortened"] and len(first["justyaml"]["text"]) == 4096
    assert first["pyyaml"]["type"] == "missing"
    page.keyboard.press("Escape")
    page.evaluate("delete navigator.clipboard")


def check_drop(page: Page) -> None:
    def drop(name: str, data: bytes) -> None:
        assert page.locator("#source").evaluate(
            """(source, [name, encoded]) => {
                const dataTransfer = new DataTransfer();
                const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
                dataTransfer.items.add(new File([bytes], name));
                const send = type => source.dispatchEvent(new DragEvent(type, {
                    dataTransfer, bubbles: true, cancelable: true
                }));
                const over = !send("dragover") && !!source.closest(".dragging");
                return over && !send("drop") && !source.closest(".dragging");
            }""",
            [name, b64encode(data).decode("ascii")],
        )

    text = "\ufeff# drop\r\ncity: 東京\rexpress: YES\n"
    for codec in ["utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"]:
        raw = text.encode(codec)
        drop("設定.YmL", raw)
        expect(page.locator("#size")).to_have_text(f"{codec.upper()} · {len(raw)} bytes")
        expect(page.locator("#count")).to_have_text("1")
        assert download_bytes(page, "yaml", "設定.copy.yaml") == raw
    assert json.loads(download_bytes(page, "json", "設定.json")) == {
        "city": "東京",
        "express": "YES",
    }
    for filename, data, message in [
        ("oops.txt", b"x: 1", ".yml"),
        ("big.yml", b"x" * 262145, "256 KiB"),
        ("long.yaml", "🌸".encode() * 32769, "editor limit"),
        ("error.yaml", b"\x80", "Invalid utf-8"),
    ]:
        drop(filename, data)
        expect(page.locator("#toast")).to_contain_text(message)
        expect(page.locator("#open-file")).to_be_enabled()
        assert download_bytes(page, "yaml", "設定.copy.yaml") == raw
    page.get_by_role("button", name="Booleans", exact=True).click()
    expect(page.locator("#count")).to_have_text("3")


def check_widths(page: Page, width: int, height: int) -> None:
    # Check both sides of each breakpoint while the preview action is visible.
    expect(page.locator("#preview")).to_be_visible()
    for theme in ("dark", "light"):
        page.emulate_media(color_scheme=theme)
        expect(page.locator("html")).to_have_attribute("data-palette", theme)
        check_palette(page, height, theme)
    page.set_viewport_size({"width": width, "height": height})


def check_palette(page: Page, height: int, theme: str) -> None:
    for size in WIDTHS:
        page.set_viewport_size({"width": size, "height": height})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), size
        assert page.locator(
            ".brandbar,.titlebar,.toolbar,#examples,.engine:visible,.review .bar,.meta"
        ).evaluate_all("bars => bars.every(bar => bar.scrollWidth <= bar.clientWidth)"), (
            size,
            theme,
        )
        assert page.locator("#examples button, #theme, #share, #run, #open-file").evaluate_all(
            """controls => controls.every(el => {
              const box = el.getBoundingClientRect();
              const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
              return el.contains(top) && el.scrollWidth <= el.clientWidth;
            })"""
        ), (size, theme)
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
        if size in (320, 390, 1440):
            page.screenshot(path=ROOT / f"output/playwright/{theme}-{size}.png", full_page=True)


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
    page.mouse.move(0, 0)
    check_widths(page, width, height)
    check_examples(page)
    check_editor(page)
    check_quotes(page, width)
    check_locations(page, width)
    check_files(page, width)
    check_highlight(page)
    check_exports(page, width)
    check_drop(page)
    check_theme(page)
    check_keyboard(page)
    check_sharing(page, HTML)
    page.close()
    assert not errors, errors
    print(
        f"Chromium {width}x{height} offline=ok examples=ok editor=ok dialogs=ok "
        f"layout=ok widths={len(WIDTHS)} download=ok quotes=ok undo=ok limits=ok "
        "locations=ok file_codecs=5 drop_codecs=5 highlight=ok compound_keys=ok "
        "types=ok reports=ok clipboard_fallback=ok details=ok themes=light+dark "
        "keyboard=ok share=ok external=0 errors=0"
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
            check_site(chromium, ROOT / "web/dist")
        finally:
            chromium.close()
