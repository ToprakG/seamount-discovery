"""Render the 20-second ABYSS animatic from frontend/video.html.

Run the local server first, then:
  .venv/bin/python -m server.render_video
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

CHROME = Path.home() / ".cache/ms-playwright/chromium-1228/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000/video")
    ap.add_argument("--out", default="data/video_frames")
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--seconds", type=float, default=20.0)
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    total = int(round(args.fps * args.seconds))
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            executable_path=str(CHROME),
            args=["--enable-webgl", "--use-gl=swiftshader", "--ignore-gpu-blocklist"],
        )
        page = browser.new_page(viewport={"width": 1920, "height": 1080})
        page.goto(args.url, wait_until="load", timeout=60000)
        page.wait_for_function("window.__ready === true", timeout=60000)
        for i in range(total):
            t = i / args.fps
            page.evaluate(f"window.renderAt({t})")
            page.screenshot(path=str(out / f"frame_{i:04d}.png"))
            if i % 24 == 0:
                print(f"{i}/{total} ({t:.1f}s)", flush=True)
        browser.close()
    print(f"rendered {total} frames to {out}", flush=True)


if __name__ == "__main__":
    main()
