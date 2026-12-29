"""Exercise Wave 2 interactions on the file and static builds without a network."""

import base64
import mimetypes
import random
import zlib
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Browser, Page, expect


def check_theme(page: Page) -> None:
    root = page.locator("html")
    button = page.locator("#theme")
    for selected in ("dark", "light", "system"):
        button.click()
        expect(root).to_have_attribute("data-theme", selected)
        assert page.evaluate("localStorage.getItem('justyaml-theme')") == selected
        assert selected in button.get_attribute("title")
        for scheme in ("dark", "light"):
            page.emulate_media(color_scheme=scheme)
            expected = scheme if selected == "system" else selected
            expect(root).to_have_attribute("data-palette", expected)
            assert (
                page.evaluate("getComputedStyle(document.documentElement).colorScheme") == expected
            )


def check_keyboard(page: Page) -> None:
    source = page.locator("#source")

    def selection(start, end):
        source.evaluate("(s, r) => s.setSelectionRange(...r)", [start, end])

    def caret():
        return source.evaluate("s => [s.selectionStart, s.selectionEnd]")

    source.fill("root:\n  a: 1\n  b: 2\ntail: 3")
    original = source.input_value()
    selection(6, 20)
    source.press("Tab")
    assert source.input_value() == "root:\n    a: 1\n    b: 2\ntail: 3"
    assert caret() == [6, 24]
    source.press("Shift+Tab")
    assert source.input_value() == original and caret() == [6, 20]
    selection(8, 8)
    source.press("Tab")
    assert source.input_value().startswith("root:\n    a") and caret() == [10, 10]
    source.press("Control+z")
    assert source.input_value() == original
    selection(12, 12)
    source.press("Enter")
    assert source.input_value() == "root:\n  a: 1\n  \n  b: 2\ntail: 3" and caret() == [15, 15]
    source.press("Shift+Tab")
    assert source.input_value() == "root:\n  a: 1\n\n  b: 2\ntail: 3"
    expect(page.locator("#dirty")).to_be_visible()
    expect(page.locator("#copy-json")).to_be_disabled()
    text = source.input_value()
    source.press("Control+Enter")
    expect(page.locator("#status")).to_have_attribute("data-state", "ready")
    assert source.input_value() == text
    assert source.evaluate("""s => s.dispatchEvent(new KeyboardEvent('keydown',
        {key:'Enter', isComposing:true, bubbles:true, cancelable:true}))""")
    for key in ("Tab", "Shift+Tab"):
        source.press("Escape")
        source.press(key)
        assert source.evaluate("e => e !== document.activeElement")
        assert source.input_value() == text
    source.fill("\nx")
    selection(0, 0)
    source.press("Tab")
    assert source.input_value() == "  \nx" and caret() == [2, 2]
    source.fill("x" * 65535)
    source.press("Tab")
    expect(page.locator("#toast")).to_contain_text("editor limit")
    assert len(source.input_value()) == 65535
    check_paint(page)


def check_paint(page: Page) -> None:
    source = page.locator("#source")
    # Keep visible text, source and line numbers in sync while editing a 62 KiB buffer.
    original = source.input_value()
    source.fill("k: value\n" * 7000)
    source.press("Control+z")
    assert source.input_value() == original
    source.press("Control+Shift+z")
    assert source.input_value() == "k: value\n" * 7000
    source.evaluate("s => {s.scrollTop = s.scrollHeight; s.setSelectionRange(63000, 63000)}")
    page.wait_for_function("() => document.querySelector('#lines').textContent.endsWith('7001\\n')")
    results = source.evaluate("""async s => {
        const paint = document.querySelector('#paint'), lines = document.querySelector('#lines');
        const next = () => new Promise(resolve => requestAnimationFrame(resolve));
        await next(); await next();
        let updates = 0;
        const counter = new MutationObserver(() => updates++);
        counter.observe(paint, {childList:true});
        const gutter = lines.firstChild;
        for (let i = 0; i < 30; i++) {
            s.setRangeText('x', s.value.length, s.value.length, 'end');
            s.dispatchEvent(new Event('input', {bubbles:true}));
        }
        await next(); await next();
        counter.disconnect();
        return [updates, gutter === lines.firstChild, paint.textContent === s.value + '\\n',
                paint.childElementCount, Math.abs(paint.scrollTop - s.scrollTop)];
    }""")
    assert results[:3] == [1, True, True] and 0 < results[3] < 200 and results[4] <= 1, results
    source.fill("body: |\n" + "  # body\n" * 4000 + "tail: 1 # end")
    source.evaluate("s => {s.scrollTop = s.scrollHeight}")
    expect(page.locator("#paint .comment")).to_have_text("# end")
    expect(page.locator("#paint .str").last).to_have_text("# body")
    source.fill("[" + "1, " * 20000 + "2]")
    page.wait_for_function("() => document.querySelector('#paint').textContent.startsWith('[1, ')")
    assert 0 < page.locator("#paint .num").count() < 1000
    source.evaluate("s => {s.scrollLeft = s.scrollWidth}")
    expect(page.locator("#paint .num").last).to_have_text("2")
    assert page.locator("#paint .num").count() < 1000
    source.fill("123456789" * 7000 + "x")
    expect(page.locator("#paint .str")).to_have_count(1)


def fragment(data: bytes) -> str:
    encoder = zlib.compressobj(wbits=-15)
    token = base64.urlsafe_b64encode(encoder.compress(data) + encoder.flush())
    return "#s=" + token.decode().rstrip("=")


def capture_clipboard(page: Page) -> None:
    page.evaluate("""Object.defineProperty(navigator, "clipboard", {configurable:true,
        value:{writeText: async text => { window.copied = text; }}})""")


def check_sharing(page: Page, html: Path) -> None:
    capture_clipboard(page)
    source = page.locator("#source")
    button = page.locator("#share")
    text = "\ufeff# 旅行 🌸\ncity: Zürich\ndate: 2026-01-01\n"
    source.fill(text)
    button.click()
    page.wait_for_function("() => !!window.copied && window.copied.startsWith('#s=')")
    token = page.evaluate("window.copied")
    assert page.url == html.as_uri() + token
    assert zlib.decompress(base64.urlsafe_b64decode(token[3:] + "==="), -15) == text.encode()
    page.reload()
    expect(page.locator("#status")).to_have_attribute("data-state", "ready", timeout=60000)
    assert source.input_value() == text
    expect(page.locator("#changes small").last).to_have_text("date")
    source.fill("x: on")
    assert page.url == html.as_uri()
    for value, message in [
        ("#s=invalid!", "Could not open"),
        (fragment(b"\xff"), "Could not open"),
        (fragment(b"x" * 2000000), "editor limit"),
        ("#s=" + "A" * 8193, "Could not open"),
    ]:
        page.evaluate(
            "hash => {document.querySelector('#toast').textContent=''; location.hash=hash}", value
        )
        expect(page.locator("#toast")).to_contain_text(message)
        assert source.input_value() == "x: on"
    page.evaluate("hash => location.hash=hash", fragment("name: 雪\nok: on".encode()))
    expect(source).to_have_value("name: 雪\nok: on")
    expect(page.locator("#count")).to_have_text("1")
    capture_clipboard(page)
    source.fill(base64.b64encode(random.Random(23).randbytes(16000)).decode())
    button.click()
    expect(page.locator("#toast")).to_contain_text("Download source")
    assert page.url == html.as_uri() and not page.evaluate("window.copied")
    source.fill("key: value")
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject(); }")
    button.click()
    expect(page.locator("#copy-manually")).to_be_visible()
    assert page.evaluate("getSelection().toString() === location.hash")
    page.keyboard.press("Escape")
    page.evaluate("window.CompressionStream=undefined")
    button.click()
    expect(page.locator("#toast")).to_contain_text("compression support")


def check_site(browser: Browser, root: Path) -> None:
    """Fulfill the entire Pages build locally and forbid additional requests on share."""
    prefix = "https://justyaml.test/JustYAML/"
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors, requests = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.on("websocket", lambda socket: errors.append(socket.url))
    page.add_init_script("""Object.defineProperty(window,'localStorage',{
        get(){throw new Error('storage disabled')}})""")

    def serve(route):
        url = route.request.url
        requests.append(url)
        name = urlsplit(url).path.removeprefix("/JustYAML/") or "index.html"
        path = root / name
        if not url.startswith(prefix) or path.parent != root or not path.is_file():
            errors.append(url)
            route.abort()
            return
        mime = {".js": "text/javascript", ".wasm": "application/wasm"}.get(path.suffix)
        mime = mime or mimetypes.guess_type(name)[0] or "application/octet-stream"
        route.fulfill(body=path.read_bytes(), content_type=mime)

    page.route("**/*", serve)
    page.goto(prefix + "?omit=1" + fragment(b"flag: yes"))
    expect(page.locator("#status")).to_have_attribute("data-state", "ready", timeout=60000)
    expect(page.locator("#source")).to_have_value("flag: yes")
    expect(page.locator("#count")).to_have_text("1")
    before = requests.copy()
    capture_clipboard(page)
    page.locator("#theme").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.get_by_role("button", name="Types", exact=True).click()
    expect(page.locator("#count")).to_have_text("3")
    page.mouse.move(0, 0)
    expect(page.locator("#toast")).to_be_hidden()
    page.screenshot(path=root.parents[1] / "output/playwright/types-dark-1440.png", full_page=True)
    page.locator("#share").click()
    page.wait_for_function("() => !!window.copied")
    assert page.evaluate("window.copied") == prefix + "#" + urlsplit(page.url).fragment
    assert requests == before and not errors, (requests, errors)
    page.close()
    print("Static site subpath=ok storage_denied=ok share_requests=0 external=0 errors=0")
