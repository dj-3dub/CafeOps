"""Re-record the README media (docs/images/demo.gif and console.png).

Drives the real web console in Chrome with Playwright, so every number on screen
comes from the deployed stack. The demo adds a caption and a cursor dot to the
page; nothing else is staged. The "another till" order goes straight to the API.

Needs a freshly seeded stack with no orders, and the console being served:
    make down up apply seed media
(`make media` serves the console and runs this script.) Requires Google Chrome
and `pip install -r requirements-media.txt`.

Usage: python scripts/record_media.py <console-url>
"""

import io
import json
import struct
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops
from playwright.sync_api import Locator, Page, sync_playwright

OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
# Both are recorded at the screenshot's layout; the GIF is scaled down to 960x720.
VIEWPORT = {"width": 1280, "height": 960}
GIF_SIZE = (960, 720)

OVERLAY = """
() => {
  const css = document.createElement('style');
  css.textContent = `
    #rec-cursor { position: fixed; z-index: 99; width: 24px; height: 24px; margin: -12px 0 0 -12px;
      border-radius: 50%; background: rgba(122,75,42,.35); border: 2px solid rgba(122,75,42,.8);
      pointer-events: none; left: 640px; top: 480px; transition: transform .08s; }
    #rec-cursor.down { transform: scale(.7); }
    #rec-caption { position: fixed; z-index: 98; top: 14px; right: 16px; padding: 10px 18px;
      border-radius: 999px; background: #1f2328; color: #fff; font: 600 17px system-ui, sans-serif;
      box-shadow: 0 2px 8px rgba(0,0,0,.2); opacity: 0; pointer-events: none; }`;
  document.head.append(css);
  for (const id of ['rec-cursor', 'rec-caption']) {
    const el = document.createElement('div'); el.id = id; document.body.append(el);
  }
}
"""


class Recorder:
    def __init__(self, page: Page):
        self.page = page
        self.frames: list[tuple[Image.Image, int]] = []
        self.x, self.y = VIEWPORT["width"] / 2, VIEWPORT["height"] / 2

    def snap(self, ms: int) -> None:
        img = Image.open(io.BytesIO(self.page.screenshot())).convert("RGB")
        img = img.resize(GIF_SIZE, Image.Resampling.LANCZOS)
        if self.frames and not ImageChops.difference(img, self.frames[-1][0]).getbbox():
            self.frames[-1] = (img, self.frames[-1][1] + ms)  # unchanged: hold longer
        else:
            self.frames.append((img, ms))

    def _cursor(self, x: float, y: float, down: bool = False) -> None:
        self.page.evaluate(
            "([x, y, d]) => { const c = document.getElementById('rec-cursor');"
            " c.style.left = x + 'px'; c.style.top = y + 'px'; c.classList.toggle('down', d); }",
            [x, y, down],
        )

    def move_to(self, target: Locator, steps: int = 8) -> None:
        box = target.bounding_box()
        assert box, "target is not visible"
        tx, ty = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        for i in range(1, steps + 1):
            t = i / steps
            e = t * t * (3 - 2 * t)  # smoothstep easing
            self._cursor(self.x + (tx - self.x) * e, self.y + (ty - self.y) * e)
            self.snap(40)
        self.x, self.y = tx, ty

    def click(self, target: Locator, then: Locator | None = None, hold: int = 500) -> None:
        self.move_to(target)
        self._cursor(self.x, self.y, down=True)
        self.snap(80)
        target.click()
        self._cursor(self.x, self.y)
        if then is not None:
            then.wait_for()
        self.snap(hold)

    def caption(self, text: str | None, hold: int = 1200) -> None:
        cap = self.page.locator("#rec-caption")
        if text is None:
            for op in (0.66, 0.33, 0):
                cap.evaluate("(el, op) => el.style.opacity = op", op)
                self.snap(60)
            return
        cap.evaluate("(el, t) => { el.textContent = t; el.style.opacity = 0; }", text)
        for op in (0.35, 0.7, 1):
            cap.evaluate("(el, op) => el.style.opacity = op", op)
            self.snap(60)
        self.snap(hold)

    def save_gif(self, path: Path) -> None:
        write_gif(path, [img for img, _ in self.frames], [ms for _, ms in self.frames])


# Pillow's own GIF writer re-quantizes and re-diffs every frame, which made the demo
# about 1.5 MB. This writes the GIF directly: one shared palette, each frame cropped to
# what changed, and unchanged pixels inside that region transparent.

TRANSPARENT = 255  # palette index reserved for "unchanged since the previous frame"


def _image_block(frame: Image.Image) -> bytes:
    """Encode one P-mode frame with Pillow; return its image descriptor and LZW data."""
    buf = io.BytesIO()
    frame.save(buf, "GIF", optimize=False)
    data = buf.getvalue()
    pos = 13 + (3 << ((data[10] & 7) + 1) if data[10] & 0x80 else 0)
    while data[pos] == 0x21:  # skip extensions
        pos += 2
        while data[pos]:
            pos += data[pos] + 1
        pos += 1
    assert data[pos] == 0x2C, "expected an image descriptor"
    start = pos
    packed = data[pos + 9]
    assert not packed & 0x80, "unexpected local colour table"
    pos += 11  # descriptor + LZW minimum code size
    while data[pos]:
        pos += data[pos] + 1
    return data[start : pos + 1]


def write_gif(path, frames: list[Image.Image], durations_ms: list[int], colors: int = 255) -> None:
    """Write an animated GIF with one shared palette and transparent unchanged pixels.

    Each frame after the first is cropped to the region that changed, and pixels in
    that region that did not change are transparent, so they compress to almost nothing.
    """
    w, h = frames[0].size
    # Sample frames across the whole demo, so short-lived colours (toasts) get palette entries.
    picks = sorted({round(i * (len(frames) - 1) / 15) for i in range(16)})
    sample = Image.new("RGB", (w, h * len(picks)))
    for k, i in enumerate(picks):
        sample.paste(frames[i], (0, h * k))
    pal_img = sample.quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    palette = (pal_img.getpalette() + [0] * 768)[:768]
    idx = [np.array(f.quantize(palette=pal_img, dither=Image.Dither.NONE)) for f in frames]

    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", w, h, 0xF7, 0, 0)  # global colour table, 256 entries
    out += bytes(palette)
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"  # loop forever
    prev = None
    for a, ms in zip(idx, durations_ms, strict=True):
        if prev is None:
            x0, y0, region, transparent = 0, 0, a, False
        else:
            changed = a != prev
            if not changed.any():
                changed[0, 0] = True  # a 1-pixel frame keeps the timing
            ys, xs = np.nonzero(changed)
            y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
            region = np.where(changed[y0:y1, x0:x1], a[y0:y1, x0:x1], TRANSPARENT)
            transparent = True
        img = Image.fromarray(region.astype(np.uint8), "P")
        img.putpalette(palette)
        block = bytearray(_image_block(img))
        block[1:5] = struct.pack("<HH", int(x0), int(y0))
        delay = max(2, round(ms / 10))
        # Graphic control: disposal 1 (keep), optional transparency, delay in 1/100 s.
        out += struct.pack("<BBBBHBB", 0x21, 0xF9, 4, (1 << 2) | int(transparent), delay, TRANSPARENT, 0)
        out += block
        prev = a
    out += b"\x3b"
    with open(path, "wb") as f:
        f.write(out)


def post(console: str, path: str, body: dict) -> dict:
    req = urllib.request.Request(
        console + "/api" + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def patch(console: str, order_id: str, status: str) -> None:
    req = urllib.request.Request(
        f"{console}/api/orders/{order_id}",
        data=json.dumps({"status": status}).encode(),
        headers={"Content-Type": "application/json"},
        method="PATCH",
    )
    urllib.request.urlopen(req, timeout=30).close()


def get(console: str, path: str):
    with urllib.request.urlopen(console + "/api" + path, timeout=30) as resp:
        return json.loads(resp.read())


def row(page: Page, sku: str) -> Locator:
    return page.locator("main section").first.locator("tr", has=page.locator(f"code:text-is('{sku}')"))


def stock_cell(page: Page, sku: str, value: int) -> Locator:
    return row(page, sku).locator(f"td.num:text-is('{value}')")


def record_demo(browser, console: str) -> None:
    page = browser.new_page(viewport=VIEWPORT, device_scale_factor=1)
    page.goto(console)
    row(page, "BAG-001").wait_for()
    page.evaluate(OVERLAY)
    page.wait_for_timeout(300)
    rec = Recorder(page)
    cart = lambda sku: row(page, sku).get_by_role("button", name="+ Cart")  # noqa: E731
    button = lambda name: page.get_by_role("button", name=name, exact=True)  # noqa: E731

    rec.snap(400)
    rec.caption("Live data: API Gateway → Lambda → DynamoDB", hold=1500)

    rec.caption("Build an order", hold=300)
    rec.click(cart("LAT-001"), hold=250)
    rec.click(cart("LAT-001"), hold=250)
    rec.click(cart("CRO-001"), hold=700)

    rec.caption("One transaction: stock, order and ledger", hold=300)
    rec.click(button("Place order"), then=stock_cell(page, "LAT-001", 28), hold=1800)

    rec.caption("Order state machine", hold=300)
    rec.click(button("→ PREPARING"), then=button("→ READY"), hold=700)
    rec.click(button("→ READY"), then=button("→ COMPLETED"), hold=1200)

    rec.caption("Next order: espresso + 3 bagels", hold=300)
    rec.click(cart("ESP-001"), hold=250)
    for _ in range(3):
        rec.click(cart("BAG-001"), hold=250)
    rec.snap(500)

    rec.caption("Meanwhile, another till sells 11 bagels", hold=300)
    post(console, "/orders", {"items": [{"sku": "BAG-001", "qty": 11}]})
    rec.snap(1500)

    rec.caption("Checkout fails: nothing is applied", hold=300)
    rec.click(button("Place order"), then=page.locator(".toast.err"), hold=2600)

    rec.caption("Espresso untouched · bagels at 1", hold=300)
    rec.click(button("Refresh"), then=stock_cell(page, "BAG-001", 1), hold=2400)
    rec.caption(None)
    rec.snap(600)

    rec.save_gif(OUT / "demo.gif")
    print(f"demo.gif: {len(rec.frames)} frames, {sum(ms for _, ms in rec.frames) / 1000:.1f}s")
    page.close()


def record_screenshot(browser, console: str) -> None:
    # A few more orders so the screenshot shows every status badge.
    a = post(console, "/orders", {"items": [{"sku": "CAP-001", "qty": 2}]})
    patch(console, a["id"], "CANCELLED")
    b = post(console, "/orders", {"items": [{"sku": "ESP-001", "qty": 1}, {"sku": "MUF-001", "qty": 1}]})
    patch(console, b["id"], "PREPARING")
    post(console, "/orders", {"items": [{"sku": "CLD-001", "qty": 1}]})
    post(console, "/orders", {"items": [{"sku": "ESP-001", "qty": 1}]})

    page = browser.new_page(viewport=VIEWPORT, device_scale_factor=1)
    page.goto(console)
    page.locator("section.wide tbody tr").nth(5).wait_for()
    page.wait_for_timeout(300)
    page.screenshot(path=OUT / "console.png")
    print("console.png: 1280x960")
    page.close()


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: record_media.py <console-url>")
    console = sys.argv[1].rstrip("/")
    if get(console, "/orders"):
        sys.exit("The stack already has orders. Start fresh: make down up apply seed media")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")
        record_demo(browser, console)
        record_screenshot(browser, console)
        browser.close()


if __name__ == "__main__":
    main()
