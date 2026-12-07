"""Takes the 6 submission screenshots (PRD 13) at 1440 x 900 into docs/screenshots/.

Needs the app running (make dev, http://localhost:8000) and Microsoft Edge or Google Chrome. Drives a
headless browser with a throwaway profile over the DevTools protocol, and resets every demo edit it
makes. Run: python scripts/take_screenshots.py [base_url]
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
PORT = 9333
W, H = 1440, 900
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/microsoft-edge",
]

# small page helpers, run in the page
CLICK = """(label) => { const b = [...document.querySelectorAll('button')].find(x => x.textContent.trim() === label);
  if (!b) throw new Error('no button ' + label); b.click(); return true; }"""
APPEND_TEXT = """(extra) => { const ta = document.querySelector('[role=dialog] textarea');
  const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
  set.call(ta, ta.value + extra); ta.dispatchEvent(new Event('input', { bubbles: true })); return ta.value.length; }"""
SCROLL_TO_HEADING = """(text) => { const h = [...document.querySelectorAll('h1,h2,h3')].find(x => x.textContent.trim() === text);
  h.scrollIntoView({ block: 'start' }); window.scrollBy(0, -84); return window.scrollY; }"""   # -84 clears the sticky top bar


class Page:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def send(self, method: str, **params):
        self.n += 1
        my_id = self.n
        await self.ws.send(json.dumps({"id": my_id, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == my_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def go(self, path: str, wait: float = 4.0):
        await self.send("Page.navigate", url=BASE + path)
        await asyncio.sleep(wait)

    async def js(self, fn: str, arg=None):
        expr = f"({fn})({json.dumps(arg)})"
        res = await self.send("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in res:
            raise RuntimeError(res["exceptionDetails"].get("exception", {}).get("description", "page error"))
        return res.get("result", {}).get("value")

    async def shot(self, name: str, full_page: bool = False):
        params = {"format": "png"}
        if full_page:
            # grow the viewport to the page height, so panels capped at 100vh (the sticky aside) show in full
            m = await self.send("Page.getLayoutMetrics")
            await self.send("Emulation.setDeviceMetricsOverride", width=W, height=int(m["cssContentSize"]["height"]),
                            deviceScaleFactor=1, mobile=False)
            await asyncio.sleep(1)
            m = await self.send("Page.getLayoutMetrics")
            height = int(m["cssContentSize"]["height"])
            params.update(captureBeyondViewport=True, clip={"x": 0, "y": 0, "width": W, "height": height, "scale": 1})
        data = (await self.send("Page.captureScreenshot", **params))["data"]
        if full_page:
            await self.send("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
            await asyncio.sleep(0.5)
        path = OUT / name
        path.write_bytes(base64.b64decode(data))
        print(f"saved {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


def reset(stock_id: str) -> None:
    req = urllib.request.Request(f"{BASE}/api/cars/{stock_id}/reset", method="POST")
    urllib.request.urlopen(req, timeout=10).read()


async def run() -> None:
    targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=5).read())
    ws_url = next(t["webSocketDebuggerUrl"] for t in targets if t.get("type") == "page")
    async with websockets.connect(ws_url, max_size=64 * 1024 * 1024) as ws:
        p = Page(ws)
        await p.send("Page.enable")
        await p.send("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)

        await p.go("/", wait=6)
        await p.shot("01_lot_overview.png")
        await p.js(SCROLL_TO_HEADING, "Late-car list")
        await asyncio.sleep(1.5)
        await p.shot("02_late_car_list.png")

        reset("4521")
        await p.go("/car/4521", wait=5)
        await p.shot("03_diagnosis_card.png", full_page=True)

        try:
            await p.js(CLICK, "Edit listing")
            await asyncio.sleep(1.5)
            await p.js(CLICK, "All on")
            await p.js(APPEND_TEXT, " All-wheel drive, power moonroof and Apple CarPlay.")
            await asyncio.sleep(1)
            await p.shot("04_edit_drawer_before.png")
            await p.js(CLICK, "Re-diagnose")
            await asyncio.sleep(4)
            await p.send("Runtime.evaluate", expression="window.scrollTo(0, 0)")
            await asyncio.sleep(1)
            await p.shot("05_edit_drawer_after.png", full_page=True)   # diff banner + the changed staircase
        finally:
            reset("4521")

        await p.go("/evaluation", wait=5)
        await p.shot("06_evaluation.png")


def main() -> int:
    exe = next((b for b in BROWSERS if os.path.exists(b)), None)
    if not exe:
        print("Microsoft Edge or Google Chrome not found")
        return 1
    OUT.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="lotlens_shots_")
    proc = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
                             f"--window-size={W},{H}", "--hide-scrollbars", "--no-first-run", "--disable-extensions",
                             "--enable-unsafe-swiftshader", "--use-angle=swiftshader", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(40):                     # wait for the DevTools endpoint
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=1)
                break
            except OSError:
                time.sleep(0.25)
        asyncio.run(run())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)   # the throwaway profile created above
    return 0


if __name__ == "__main__":
    sys.exit(main())
