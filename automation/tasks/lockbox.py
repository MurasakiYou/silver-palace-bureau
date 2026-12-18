"""Lockbox passcodes without touching the game: find where you are from the minimap (rotation and zoom tolerant),
confirm the Challenger's Lockbox objective with OCR, and show that safe's code next to the minimap.
Only reads the screen while the game is in front; never sends input. English or Chinese game text."""

from pathlib import Path
import re
import sys
import time
import cv2 as cv
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Minimap features + safe positions and codes, built from the game's map tiles and tables at release time.
INDEX = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / "assets" / "lockbox.npz"


class Locator:
    def __init__(self, index=INDEX):
        with np.load(index) as d:
            self.points = d["points"]
            self.positions = d["positions"]
            self.codes = d["codes"]
            self.ids = d["ids"]
            self.rate = float(d["rate"]) / 100
            self.matcher = cv.FlannBasedMatcher(
                dict(algorithm=1, trees=4), dict(checks=64)
            )
            self.matcher.add([d["desc"].astype("float32")])
            self.matcher.train()
        self.sift = cv.SIFT_create(contrastThreshold=0.015)
        self.mask = cv.circle(np.zeros((200, 200), np.uint8), (100, 100), 94, 255, -1)
        cv.circle(self.mask, (100, 100), 22, 0, -1)

    def locate(self, mini):
        k, d = self.sift.detectAndCompute(mini, self.mask)
        if d is None or len(d) < 16:
            return None
        good = [
            a
            for a, b in self.matcher.knnMatch(d, k=2)
            if a.distance < 0.78 * b.distance
        ]
        if len(good) < 14:
            return None
        src = np.float32([k[m.queryIdx].pt for m in good]) - 100
        dst = self.points[[m.trainIdx for m in good]]
        mat, keep = cv.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2.5)
        if mat is None or not 0.55 < np.linalg.norm(mat[:, 0]) < 1.75:
            return None
        support = src[keep.ravel() > 0]
        if (
            len(support) < max(14, len(good) * 0.48)
            or cv.contourArea(cv.convexHull(support)) < 2000
        ):
            return None
        distances = np.linalg.norm(self.positions - mat[:, 2], axis=1) * self.rate
        i, j = np.argsort(distances)[:2]
        if distances[i] > 16 or distances[j] - distances[i] < 7:
            return None
        return int(self.ids[i]), str(self.codes[i])


def objective(text):
    # "Challenger's Lockbox" / 觅闻锁箱, or its objective "Collect nearby clues to uncover the safe's passcode."
    if "觅闻锁箱" in text or ("保险箱" in text and "密码" in text):
        return True
    text = re.sub("[^a-z]", "", text.lower())
    return ("challenger" in text and "lockbox" in text) or (
        "nearbyclues" in text and "passcode" in text
    )


def card(code, scale):
    img = Image.new("RGBA", (344, 66))
    pen = ImageDraw.Draw(img)
    pen.rounded_rectangle(
        (1, 1, 342, 64), 12, fill=(12, 19, 31, 235), outline="#b8a077", width=2
    )
    for x, size, color, label in [
        (19, 19, "#e9cc90", "LOCKBOX"),
        (153, 38, "#fff8e7", " ".join(code)),
    ]:
        pen.text(
            (x, 32),
            label,
            font=ImageFont.truetype("C:/Windows/Fonts/seguisb.ttf", size),
            fill=color,
            anchor="lm",
        )
    return img.resize((round(344 * scale), round(66 * scale)), Image.Resampling.LANCZOS)


def run():
    from automation.core import window
    from automation.core.capture import capture_screen_bgr
    from automation.core.overlay import LayeredSurface
    import ctypes
    from ctypes import wintypes

    import threading

    stop = threading.Event()

    def wait_for_host():
        try:
            sys.stdin.buffer.read()
        finally:
            stop.set()

    if "--managed" in sys.argv:
        threading.Thread(target=wait_for_host, daemon=True).start()
    cv.setNumThreads(2)
    loc = Locator()
    surface = LayeredSurface()
    msg = wintypes.MSG()
    user = ctypes.windll.user32
    reader = None
    last = None
    shown = None
    until = 0
    next_check = 0
    print("ready", flush=True)
    try:
        while not stop.is_set():
            while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user.TranslateMessage(ctypes.byref(msg))
                user.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.05)
            h = window.find_game_window()
            now = time.monotonic()
            if not h or not window.is_foreground(h) or window.is_minimized(h):
                surface.hide()
                last = shown = None
                continue
            if shown and now >= until:
                surface.hide()
                shown = None
            if now < next_check:
                continue
            next_check = now + 0.48
            x, y, w, height = window.client_rect(h)
            scale = height / 1440
            if scale <= 0 or w < height:
                continue

            def crop(left, top, width, size):
                frame = capture_screen_bgr(
                    x + round(left * scale),
                    y + round(top * scale),
                    round(width * scale),
                    round(size * scale),
                )
                if frame is None:
                    return None
                return cv.resize(frame, (width, size), interpolation=cv.INTER_AREA)

            mini = crop(154, 90, 200, 200)
            hit = (
                loc.locate(cv.cvtColor(mini, cv.COLOR_BGR2GRAY))
                if mini is not None
                else None
            )
            if shown and hit and hit != shown:
                surface.hide()
                shown = None
            stable = hit and hit == last
            last = hit
            if not stable or (shown and until - now > 6):
                continue
            if reader is None:
                from rapidocr import RapidOCR

                reader = RapidOCR(
                    params={
                        "Global.use_cls": False,
                        "Det.limit_type": "max",
                        "Det.limit_side_len": 960,
                        "Global.log_level": "error",
                        "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                    }
                )
            if not window.is_foreground(h):
                continue
            region = crop(45, 295, 850, 365)
            if region is None:
                continue
            result = reader(region)
            if not objective(" ".join(result.txts or ())):
                continue
            if not window.is_foreground(h) or window.client_rect(h) != (
                x,
                y,
                w,
                height,
            ):
                continue
            if stop.is_set():
                break
            if not shown:
                surface.set_image(
                    card(hit[1], scale), x + round(420 * scale), y + round(162 * scale)
                )
                print("lockbox shown", flush=True)
            shown = hit
            until = time.monotonic() + 10
    finally:
        surface.destroy()


if __name__ == "__main__":
    run()
