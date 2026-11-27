"""Take the screenshots for the README against a running demo instance (MOCK_PRINTER=1 plus the slicer).

    docker compose up -d --build                      # with MOCK_PRINTER=1 in .env
    pip install playwright && python tools/screenshots.py http://localhost:8000

Start from a clean demo (docker compose down -v) so the history is empty. Uses the Chrome installed on your machine (no browser download). Output: docs/images/*.png
"""
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
OUT = Path(__file__).resolve().parent.parent / "docs" / "images"
MODEL = Path(__file__).resolve().parent / "demo-pen-holder.stl"
OUT.mkdir(parents=True, exist_ok=True)

with httpx.Client(base_url=BASE, timeout=60) as api:
    api.post("/api/models", files={"file": (MODEL.name, MODEL.read_bytes())})
    # Demo spools: a nearly full one, one half full and one almost empty (shows the low-filament warning)
    for slot, (left, full) in {0: (820, 1000), 1: (430, 1000), 2: (85, 1000)}.items():
        api.put(f"/api/spools/{slot}", json={"remaining_g": left, "initial_g": full})

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True,
                                args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    page = browser.new_page(viewport={"width": 1440, "height": 860}, device_scale_factor=1.5)
    page.goto(BASE + "/#prepare")
    page.wait_for_selector("#models .item")
    page.click("#models .item")
    page.wait_for_function("document.querySelector('#vp-info').textContent.includes('mm')")
    page.evaluate("document.querySelector('aside').scrollTop = 0")
    time.sleep(1)
    page.screenshot(path=OUT / "prepare.png")

    page.click("#slice")
    page.wait_for_selector("#print-now:not([hidden])", timeout=300_000)
    page.evaluate("document.querySelector('aside').scrollTop = 0")
    time.sleep(1)
    page.screenshot(path=OUT / "sliced.png")

    page.click("#print-now")
    page.wait_for_selector("#dlg[open]")
    time.sleep(0.5)
    page.locator("#dlg").screenshot(path=OUT / "print-dialog.png")
    page.click("#go")
    page.wait_for_selector("#tab-device.on")
    time.sleep(4)
    page.screenshot(path=OUT / "device.png")

    page.click("[data-tab=files]")
    page.wait_for_selector(".file")
    time.sleep(1)
    page.screenshot(path=OUT / "files.png", clip={"x": 0, "y": 0, "width": 1440, "height": 320})
    browser.close()
print("screenshots in", OUT)
