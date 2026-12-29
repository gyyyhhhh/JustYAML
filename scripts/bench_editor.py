"""Measure Chromium frame intervals while editing the offline Playground.

Report frame timing as measurements. Assert content and rendering invariants,
which do not depend on the monitor refresh rate or the host's scheduler.
"""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PROBE = r"""async ([kind, size]) => {
  const source = document.getElementById("source");
  const paint = document.getElementById("paint");
  const gutter = document.getElementById("lines");
  const chunk = {lines: "key: value\n", scalar: "a", flow: "12, "}[kind];
  const value = chunk.repeat(Math.floor(size / chunk.length));
  const next = () => new Promise(requestAnimationFrame);
  const rounded = n => Number(n.toFixed(2));
  const quantile = (a, q) => a.slice().sort((a, b) => a - b)[Math.floor(a.length * q)];
  const summary = a => [quantile(a, .5), quantile(a, .95), Math.max(...a)].map(rounded);

  source.focus();
  const begin = performance.now();
  source.value = value;
  source.setSelectionRange(value.length, value.length);
  source.dispatchEvent(new InputEvent("input", {bubbles: true}));
  source.scrollTop = source.scrollHeight;
  source.scrollLeft = source.scrollWidth;
  await next();
  const boot = performance.now() - begin;
  await next();
  await next();
  const first = gutter.firstChild;
  const frames = [], keys = [], idle = [], render = [];
  let last = await next();
  for (let i = 0; i < 12; i++) {
    const now = await next();
    idle.push(now - last);
    last = now;
  }
  let start;
  const observer = new MutationObserver(() => render.push(performance.now() - start));
  observer.observe(paint, {childList: true});
  for (let i = 0; i < 36; i++) {
    start = performance.now();
    if (!document.execCommand("insertText", false, "h")) throw Error("Insertion failed");
    keys.push(performance.now() - start);
    const now = await next();
    frames.push(now - last);
    last = now;
  }
  await next();
  observer.disconnect();
  return {
    kind, size: value.length, boot_ms: rounded(boot), updates: render.length,
    equal: source.value === value + "h".repeat(36) && paint.textContent === source.value + "\n",
    gutter: first === gutter.firstChild, spans: paint.childElementCount,
    idle_ms: summary(idle), frames_ms: summary(frames),
    events_ms: summary(keys), dom_ms: summary(render),
    slow: frames.filter(n => n > quantile(idle, .5) * 1.5).length
  };
}"""


def main():
    if (ROOT / ".cache/browsers").is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".cache/browsers"))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(offline=True, viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
        page.context.on(
            "request",
            lambda r: errors.append(r.url) if r.url.startswith(("http:", "https:")) else None,
        )
        page.goto((ROOT / "output/JustYAML.html").as_uri())
        expect(page.locator("#status")).to_have_attribute("data-state", "ready", timeout=60000)
        print("Chromium", browser.version, "offline 1440x900 p50/p95/max ms", flush=True)
        slow = 0
        for size in (32000, 65000):
            for kind in ("lines", "scalar", "flow"):
                data = page.evaluate(PROBE, [kind, size])
                print(json.dumps(data), flush=True)
                assert data["equal"] and data["gutter"] and data["updates"] == 36
                slow += data["slow"]
        browser.close()
        assert not errors, errors
        print(f"frames=216 slow={slow} threshold=1.5x_idle_median external=0 errors=0")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without Python optimization to enable all checks")
    main()
