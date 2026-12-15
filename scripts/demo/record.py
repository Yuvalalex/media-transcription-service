# ruff: noqa: E501  (inline JS overlay strings)
"""Record the README demo of the web UI to demo-assets/capture.mp4 (1280x720, scripted, human-paced).

uv run python -m scripts.demo.record     # needs the service up at DEMO_URL and Google Chrome

Frames come from Chrome's CDP screencast, so no Playwright browser or ffmpeg download is needed.
Limit: the video is as long as the real transcriptions take on this machine.
"""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from playwright.sync_api import Locator, Page, ViewportSize, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeout

URL = os.environ.get("DEMO_URL", "http://localhost:8000")
ROOT = Path(__file__).parent.parent.parent
ASSETS = ROOT / "demo-assets"
HEBREW = ASSETS / "fleurs_he_il.wav"
ENGLISH = ROOT / "tests" / "data" / "jfk.flac"
CAPTURE = ASSETS / "capture.mp4"
SIZE: ViewportSize = {"width": 1280, "height": 720}
SIZE_CDP = {"maxWidth": 1280, "maxHeight": 720}
JOB_TIMEOUT_MS = 10 * 60_000

# Every UI hook lives here: when the UI changes, edit this block and nothing else.
FILE_INPUT = "input[type=file]"  # visually hidden inside the drop label
DONE_TEXT = "Done"
FAILED_TEXT = "Failed"
LIVE_TEXT = "#segments li"  # live and final segment rows
SEGMENT = "#segments li"  # clicking a row seeks the synced player there


def LANGUAGE(p: Page) -> Locator:
    return p.get_by_label("Language")


def SUBMIT(p: Page) -> Locator:
    return p.get_by_role("button", name="Transcribe")


def STATUS(p: Page) -> Locator:
    return p.get_by_role("status")


def DOWNLOAD(p: Page, fmt: str) -> Locator:
    return p.get_by_role("link", name=fmt)


CURSOR_JS = """
const dot = document.createElement('div');
dot.style.cssText = 'position:fixed;z-index:99999;width:18px;height:18px;margin:-9px;border-radius:50%;' +
  'background:rgba(235,64,52,.75);pointer-events:none;transition:transform .05s;top:0;left:0';
addEventListener('DOMContentLoaded', () => document.body.append(dot));
addEventListener('mousemove', (e) => { dot.style.transform = `translate(${e.clientX}px,${e.clientY}px)`; });
"""

CARD_JS = """([title, lines]) => {
  const card = document.createElement('div');
  card.id = 'demo-card';
  card.style.cssText = 'position:fixed;inset:0;z-index:100000;display:flex;flex-direction:column;' +
    'align-items:center;justify-content:center;gap:12px;background:#111827;color:#fff;font:28px system-ui;text-align:center;padding:40px';
  const h = document.createElement('h1'); h.textContent = title; h.style.cssText = 'font-size:56px;margin:0';
  card.append(h);
  for (const line of lines) { const p = document.createElement('p'); p.textContent = line; p.style.margin = '0'; card.append(p); }
  document.body.append(card);
}"""

TEXT_JS = """([title, text]) => {
  const box = document.createElement('div');
  box.style.cssText = 'position:fixed;left:8%;right:8%;top:10%;bottom:10%;z-index:100000;background:#0b1020;color:#e5e7eb;' +
    'border-radius:12px;padding:24px;overflow:hidden;box-shadow:0 20px 60px rgba(0,0,0,.5)';
  const h = document.createElement('h2'); h.textContent = title; h.style.margin = '0 0 12px';
  const pre = document.createElement('pre'); pre.textContent = text; pre.style.cssText = 'font:20px/1.4 ui-monospace,monospace;margin:0;white-space:pre-wrap';
  box.append(h, pre);
  document.body.append(box);
}"""


_pages: list[
    Page
] = []  # main() adds the page; pause() waits through it so screencast frames keep flowing


def pause(seconds: float) -> None:
    # time.sleep would block Playwright's event loop, and the screencast would stall.
    _pages[0].wait_for_timeout(seconds * 1000)


def start_screencast(page: Page) -> list[tuple[float, bytes]]:
    """Capture frames over CDP (Chrome's own screencast): no Playwright ffmpeg build needed."""
    frames: list[tuple[float, bytes]] = []
    cdp = page.context.new_cdp_session(page)

    def on_frame(event: dict[str, Any]) -> None:
        frames.append((event["metadata"]["timestamp"], base64.b64decode(event["data"])))
        cdp.send("Page.screencastFrameAck", {"sessionId": event["sessionId"]})

    cdp.on("Page.screencastFrame", on_frame)
    cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 90, **SIZE_CDP})
    return frames


def write_video(frames: list[tuple[float, bytes]], out: Path, tmp: Path) -> None:
    """Frames arrive only on repaint, so each one is held until the next (ffmpeg concat durations)."""
    tmp.mkdir(parents=True)
    lines = []
    for i, (ts, jpg) in enumerate(frames):
        (tmp / f"{i:06d}.jpg").write_bytes(jpg)
        hold = (frames[i + 1][0] if i + 1 < len(frames) else ts + 1.0) - ts
        lines += [f"file '{i:06d}.jpg'", f"duration {hold:.3f}"]
    lines.append(
        f"file '{len(frames) - 1:06d}.jpg'"
    )  # concat demuxer drops the last duration otherwise
    (tmp / "list.txt").write_text("\n".join(lines) + "\n")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-i", "list.txt",
         "-vf", "fps=30,scale=1280:720", "-c:v", "libx264", "-crf", "16", "-preset", "veryfast",
         "-pix_fmt", "yuv420p", str(out.resolve())],
        cwd=tmp, check=True,
    )  # fmt: skip


def click(page: Page, target: Locator) -> None:
    """Glide the cursor to the element, then click, so the recording shows intent."""
    box = target.bounding_box()
    assert box is not None, "element has no box to point at"
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=25)
    pause(0.4)
    target.click()


def transcribe(page: Page, clip: Path, language: str, dwell: float = 4.0) -> None:
    page.locator(FILE_INPUT).set_input_files(str(clip))
    pause(1.0)
    LANGUAGE(page).select_option(label=language)
    pause(1.0)
    click(page, SUBMIT(page))
    try:
        page.locator(LIVE_TEXT).first.wait_for(state="visible", timeout=60_000)
        pause(dwell)
    except PlaywrightTimeout:
        pass  # a short clip can finish before any live text shows; the Done wait below still gates the shot
    STATUS(page).filter(has_text=re.compile(f"{DONE_TEXT}|{FAILED_TEXT}")).wait_for(
        timeout=JOB_TIMEOUT_MS
    )
    assert DONE_TEXT in (STATUS(page).inner_text() or ""), f"job did not complete for {clip.name}"
    pause(2.0)
    click(page, page.locator(SEGMENT).first)  # play from the first row: words light up in sync
    pause(dwell)


def show_srt(page: Page) -> None:
    link = DOWNLOAD(page, "SRT")
    srt = page.request.get(URL + (link.get_attribute("href") or "")).text()
    click(page, link)
    pause(1.0)
    page.evaluate(TEXT_JS, ["SRT download", "\n".join(srt.splitlines()[:14])])
    pause(5.0)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    for clip in (HEBREW, ENGLISH):
        assert clip.exists(), f"{clip} missing: run python -m scripts.demo.fetch_clips"
    tmp = ASSETS / "video-tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome")  # installed Chrome: no browser download
        context = browser.new_context(viewport=SIZE, accept_downloads=True)
        context.add_init_script(CURSOR_JS)
        page = context.new_page()
        _pages.append(page)
        page.goto(URL)
        frames = start_screencast(page)
        page.evaluate(
            CARD_JS,
            ["Media Transcription", ["Upload audio or video, get a timestamped transcript"]],
        )
        pause(3.0)
        page.evaluate("document.getElementById('demo-card').remove()")
        pause(2.0)
        transcribe(page, HEBREW, "Hebrew")
        transcribe(page, ENGLISH, "English")
        show_srt(page)
        page.evaluate(
            CARD_JS,
            [
                "faster-whisper on CPU",
                ["Hebrew clip: Google FLEURS he_il, CC-BY-4.0", "English clip: JFK, public domain"],
            ],
        )
        pause(4.0)
        browser.close()
    write_video(frames, CAPTURE, tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"recorded {CAPTURE} from {len(frames)} frames")


if __name__ == "__main__":
    main()
