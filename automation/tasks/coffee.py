"""Coffeehouse mini-game bot. Reads the screen, clicks tiles and presses Space.

  python -m automation.tasks.coffee --build-templates VIDEO   # cut templates from a capture of the mini-game
  python -m automation.tasks.coffee --replay VIDEO            # offline self-check of the screen reader
  python -m automation.tasks.coffee --start-enabled --floor 0 # live (run elevated, like the game)

From anywhere in the game: travels to the Coffeehouse, plays Peak Service and claims each run's chests
until Free Time is down to --floor, then exits on the Coffeehouse menu.
Design and screen facts: docs/coffeehouse-notes.md. All coordinates are in 2560x1440 space.
"""
import argparse
import ctypes
import logging
import random
import re
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

import cv2
import numpy as np

from automation.tasks import cafe_zh as zh
from automation.core import capture, inputs, runner, window

# coffee-bot.exe (PyInstaller) unpacks the templates next to its code
TPL_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "templates"
LOG_DIR = Path.cwd() / "coffee-logs"  # --log-dir
W, H = 2560, 1440
log = logging.getLogger("sp")

BEANS, CUPS = ["fruity", "liquor", "woody"], ["small", "medium", "large"]
BASES, SYRUPS = ["milk", "ice", "hotwater"], ["vanilla", "hazelnut", "caramel"]
STEP2 = BASES + SYRUPS + ["float"]
CATEGORY = {n: c for c, names in enumerate([BEANS, CUPS, BASES, SYRUPS, ["float"]]) for n in names}
COLX = (2008, 2200, 2393)
TILE = {**{n: (COLX[i], 370) for i, n in enumerate(BEANS)}, **{n: (COLX[i], 672) for i, n in enumerate(CUPS)},
        **{n: (COLX[i], 370) for i, n in enumerate(BASES)}, **{n: (COLX[i], 672) for i, n in enumerate(SYRUPS)},
        "float": (2008, 975)}

# name: (video time, crop box) for --build-templates; icon boxes are 64x80 around each icon's centre
ICON_AT = {"fruity": (13, 268, 344), "hazelnut": (13, 400, 360), "woody": (25, 269, 360), "hotwater": (25, 402, 375),
           "liquor": (33, 268, 360), "milk": (36, 402, 384), "vanilla": (39, 400, 378), "medium": (42, 395, 376),
           "ice": (52, 402, 371), "caramel": (52, 536, 374), "large": (71, 393, 356), "small": (85, 397, 380),
           "float": (93, 671, 361)}
UI_AT = {"hdr_beans": (13, (1920, 198, 2100, 245)), "hdr_base": (18.3, (1920, 198, 2210, 245)),
         "tamp_label": (120.6, (2205, 1335, 2480, 1372)), "adjust_label": (120.6, (1757, 580, 2035, 622)),
         "froth_btn": (144.6, (2200, 1100, 2400, 1300)), "complete": (104, (1130, 290, 1430, 345)),
         "try_again": (105.5, (1190, 1300, 1370, 1340)), "start": (5, (2140, 1220, 2300, 1270)),
         "arrow": (144.6, (1620, 700, 1678, 746)),
         "claim": (105.5, (1640, 1300, 1830, 1340)), "exit2": (108, (880, 1300, 1000, 1340))}
# from the second capture (the route from anywhere to the Coffeehouse)
NAV_AT = {"menu_logo": (6.0, (320, 340, 600, 460)), "ca_title": (10.0, (60, 62, 300, 116)),
          "rp_title": (11.5, (60, 55, 420, 126)), "map_coffee": (15.0, (1830, 60, 2100, 110)),
          "prompt_coffee": (19.4, (1250, 730, 1560, 780)), "hud": (19.4, (55, 1340, 220, 1400)), "marker": (19.4, (870, 300, 1180, 485)),
          "start_peak": (23.5, (2100, 1228, 2300, 1278))}
# where to look for each UI template (a bit larger than the template)
SEARCH = {"hdr_beans": (1890, 170, 2260, 275), "hdr_base": (1890, 170, 2260, 275),
          "tamp_label": (2150, 1300, 2540, 1410), "froth_btn": (2140, 1040, 2460, 1360),
          "complete": (1050, 240, 1510, 400), "try_again": (1100, 1270, 1900, 1370),
          "start": (1900, 1150, 2520, 1340), "adjust_label": (1740, 340, 2080, 1080),
          "claim": (1560, 1270, 1900, 1370), "exit2": (760, 1270, 1100, 1370),
          "menu_logo": (250, 280, 700, 520), "ca_title": (20, 30, 420, 160),
          "rp_title": (20, 30, 480, 170), "map_coffee": (1780, 30, 2180, 140),
          "prompt_coffee": (700, 400, 2200, 1100), "hud": (0, 1260, 420, 1440),
          "start_peak": (1900, 1150, 2520, 1340)}
NEXT_SPACE, BAR_X = "space", 1705
T = {}


def build_templates(video, nav_video=None):
    TPL_DIR.mkdir(parents=True, exist_ok=True)

    def frames(path):
        cap = cv2.VideoCapture(str(path))

        def frame(t):
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
            ok, f = cap.read()
            assert ok and f.shape[:2] == (H, W), f"need a {W}x{H} capture"
            return f
        return frame
    frame = frames(video)
    for name, (t, cx, cy) in ICON_AT.items():
        cv2.imwrite(str(TPL_DIR / f"{name}.png"), frame(t)[cy - 40:cy + 40, cx - 32:cx + 32])
    boxes = [(frame, UI_AT)] + ([(frames(nav_video), NAV_AT)] if nav_video else [])
    for fr, table in boxes:
        for name, (t, (x0, y0, x1, y1)) in table.items():
            cv2.imwrite(str(TPL_DIR / f"{name}.png"), fr(t)[y0:y1, x0:x1])
    log.info("wrote templates to %s", TPL_DIR)


def load_templates():
    for p in TPL_DIR.glob("*.png"):
        T[p.stem] = cv2.imread(str(p))
    missing = (ICON_AT.keys() | UI_AT.keys() | NAV_AT.keys()) - T.keys()
    if missing:
        raise SystemExit(f"missing templates {sorted(missing)}; run --build-templates VIDEO first")


def best(img, name):
    r = cv2.matchTemplate(img, T[name], cv2.TM_CCOEFF_NORMED)
    _, s, _, loc = cv2.minMaxLoc(r)
    return s, loc


def seen(f, name, thr=0.75):
    x0, y0, x1, y1 = SEARCH[name]
    s, (x, y) = best(f[y0:y1, x0:x1], name)
    th, tw = T[name].shape[:2]
    return (x0 + x + tw // 2, y0 + y + th // 2) if s >= thr else zh.match(f,name)


def read_order(f, thr=0.72):
    """Icons of the topmost live order, e.g. ('fruity', 'medium'), or None."""
    col = f[230:760, 200:345]
    maps = [cv2.matchTemplate(col, T[b], cv2.TM_CCOEFF_NORMED) for b in BEANS]
    score = np.max(maps, axis=0)
    ys, xs = np.nonzero(score >= thr)
    if not len(ys):
        return None
    y = ys.min()  # topmost live row; take the best match within that row
    band = score[y:y + 40]
    yy, xx = np.unravel_index(np.argmax(band), band.shape)
    y, x = y + yy, xx
    bean = BEANS[int(np.argmax([m[y, x] for m in maps]))]
    cx, cy = 200 + x + 32, 230 + y + 40
    order, last = [bean], 0
    for k in (1, 2, 3):
        sx = cx + 133 * k
        win = f[max(0, cy - 95):cy + 95, sx - 85:sx + 85]
        scores = {n: best(win, n)[0] for n in CUPS + STEP2 if CATEGORY[n] > last}
        n = max(scores, key=scores.get) if scores else None
        if n is None or scores[n] < thr:
            break
        order.append(n)
        last = CATEGORY[n]
    return tuple(order)


def is_selected(f, name):
    """The tile's corner radio shows a bright ring when picked."""
    cx, cy = TILE[name]
    x, y = cx + 57, cy - 70
    v = cv2.cvtColor(f[y - 20:y + 21, x - 20:x + 21], cv2.COLOR_BGR2HSV)[..., 2].astype(int)
    yy, xx = np.mgrid[-20:21, -20:21]
    r = np.hypot(yy, xx)
    return v[(r >= 11) & (r <= 17)].mean() > SEL_THR


SEL_THR = 120


BAR_TOP, BAR_BOT = 372, 1052          # inside of the mini-game bar (empty = V~12, fill/band = V 150-250)
TAMP_BOX = (BAR_X - 10, BAR_TOP, BAR_X + 11, BAR_BOT)
FROTH_BOX = (1606, 320, 1730, 1108)  # Include the entire arrow even at either end of the meter.


def fill_top(img):
    """Find the rising edge, ignoring the thin horizontal notch and isolated glints."""
    lit = (img[:, :, 2] > 140).mean(axis=1) > 0.55
    solid = np.flatnonzero(np.convolve(lit.astype(np.int16), np.ones(8, np.int16), "valid") >= 7)
    return BAR_TOP + int(solid[0]) if solid.size else BAR_BOT


def froth_read(img):
    """Return the arrow and the inner bright gold interval, in 1440p client coordinates."""
    x, y = FROTH_BOX[:2]
    # The dim bronze shoulders also pass a brightness-only check. Sample right of the arrow tip.
    bar = img[BAR_TOP-y:BAR_BOT-y, 1710-x:1722-x]
    b, g, r = bar.mean(axis=1).T
    bright = np.flatnonzero((r > 206) & (g > 155) & (b < 195) & (r > b + 30))
    if not bright.size:
        return None, None
    run = max(np.split(bright, np.flatnonzero(np.diff(bright) > 3) + 1), key=len)
    if not 26 <= len(run) <= 133:
        return None, None
    score, (_, offset) = best(img[:, :1710-x], "arrow")
    if score < .51:
        return None, None
    arrow = y + offset + T["arrow"].shape[0] / 2
    return arrow, (BAR_TOP + int(run[0]), BAR_TOP + int(run[-1]))


# ---------------------------------------------------------------- frame sources
class Screen:
    """Pin the capture and input mode to one client rect for each dispatch."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.roi = capture.WindowRoiCapture()
        self.rect = None
        self.bg = False

    def begin(self):
        if self.hwnd is None:  # --dry-run --no-game
            self.rect = (0, 0, W, H)
            return
        self.bg = not window.is_foreground(self.hwnd)
        self.rect = window.client_rect(self.hwnd)
        w, h = self.rect[2:]
        if min(w, h) <= 0 or abs(w/h - W/H) > .01:
            raise Yield("restore a 16:9 game window")

    def unchanged(self):
        return self.hwnd is None or (
            window.is_valid(self.hwnd) and not window.is_minimized(self.hwnd)
            and window.is_foreground(self.hwnd) != self.bg
            and window.client_rect(self.hwnd) == self.rect)

    def panel(self):
        """Only update the header and tile area. Preserve absolute coordinates for both matchers."""
        if not hasattr(self, "_panel"):
            self._panel = np.zeros((H, W, 3), dtype=np.uint8)
        self._panel[150:1100, 1870:2520] = self.grab((1870, 150, 2520, 1100))
        return self._panel

    def grab(self, box=(0, 0, W, H)):
        if self.rect is None:
            self.begin()
        x0, y0, x1, y1 = box
        if self.hwnd is None:
            frame = np.zeros((H, W, 3), dtype=np.uint8)
            x, y, x2, y2 = NAV_AT["prompt_coffee"][1]
            frame[y:y2, x:x2] = T["prompt_coffee"]
            return frame[y0:y1, x0:x1]
        if not self.unchanged():
            raise Yield
        left, top, w, h = self.rect
        s = h / H
        x, y = round(x0 * s), round(y0 * s)
        rw, rh = round((x1 - x0) * s), round((y1 - y0) * s)
        if self.bg:
            img = self.roi.capture_roi_bgr(self.hwnd, w, h, x, y, rw, rh)
            if img is None or not img[::16, ::16].any():
                raise CapturePaused(img is None)
        else:
            img = capture.capture_screen_bgr(left + x, top + y, rw, rh)
        if not self.unchanged():
            raise Yield
        if img is None:
            raise RuntimeError("screen capture failed")
        return img if s == 1 else cv2.resize(img, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------- live bot
class Yield(Exception):
    """Reacquire the scene after user activity or a change of window state."""


class CapturePaused(Exception):
    """Abort even a nested tile or meter read, releasing held keys immediately."""

    def __init__(self, unavailable):
        self.unavailable = unavailable


IDLE_S = 0.35
MOVE_PX = 20
MOVE_WINDOW_S = 0.5
VK_LBUTTON = 0x01


class MouseYield:
    """Ignore jitter and isolated recenters between bot actions."""

    def __init__(self, pos):
        self.reset(pos)

    def reset(self, pos):
        self.anchor = pos
        self.moved = self.until = float("-inf")
        self.held = False

    def busy(self, pos, foreground, user32):
        if not foreground:
            self.reset(pos)
            return True
        now = time.monotonic()
        if abs(pos[0]-self.anchor[0]) + abs(pos[1]-self.anchor[1]) >= MOVE_PX:
            if now - self.moved <= MOVE_WINDOW_S:
                self.until = now + IDLE_S
            self.anchor, self.moved = pos, now

        # Combat Assist can hold LMB without moving. Track clicks associated
        # with motion through the first sample after release.
        if self.held or now < self.until or now - self.moved <= MOVE_WINDOW_S:
            down = bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
            if down or self.held:
                self.until = now + IDLE_S
            self.held = down
        return now < self.until


def cursor():
    p = wintypes.POINT()
    inputs.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


FT_BOX, CHEST_BOX = (1900, 40, 2560, 125), (1180, 770, 1380, 830)  # "213/300" top right, "8/8" chests
CHEST_COST = 2  # Free Time per Peak chest (16 for 8, 38 for 19, 24 for 12)
_OCR = []
_OCR_LOCK = threading.Lock()


def ocr_engine():
    with _OCR_LOCK:
        if not _OCR:
            from rapidocr import RapidOCR
            # Never enlarge the short side of a 660x85 counter crop to 736 pixels.
            _OCR.append(RapidOCR(params={
                "Global.use_cls": False, "Det.limit_type": "max",
                "EngineConfig.onnxruntime.intra_op_num_threads": 2,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            }))
        return _OCR[0]


def read_fraction(f, box):
    """Recognize a fixed single line first. Run the detector only as a fallback."""
    x0, y0, x1, y1 = box
    crop = f[y0:y1, x0:x1]
    chest = box == CHEST_BOX
    # Exclude the chest drawing or the Free Time icon and plus button.
    line = crop[9:55, 21:179] if chest else crop[17:70, 428:552]
    large = cv2.resize(line, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    engine = ocr_engine()
    # A dark counter background can merge the slash with the border.
    light = cv2.threshold(large[:, :, 1], 145, 255, cv2.THRESH_BINARY)[1]
    contrast = cv2.cvtColor(light, cv2.COLOR_GRAY2BGR)
    for image, detect in ((large, False), (contrast, False), (crop, True)):
        result = engine(image, use_det=detect, use_cls=False)
        if result is None or not result.txts or result.scores is None:
            continue
        for text, confidence in zip(result.txts, result.scores):
            text = re.sub(r"\s+", "", text).replace("／", "/")
            match = re.fullmatch(r"(\d{1,3})/(\d{1,3})", text)
            if not match or confidence < .80:
                continue
            current, total = int(match[1]), int(match[2])
            if (chest and 1 <= current <= total <= 99) or (not chest and total == 300):  # refill items lift it above 300
                return current, total
    return None


def route_icon(f, box, icon, threshold):
    x0, y0, x1, y1 = box
    _, score, _, (x, y) = cv2.minMaxLoc(
        cv2.matchTemplate(f[y0:y1, x0:x1], icon, cv2.TM_CCOEFF_NORMED))
    if score >= threshold:
        return x0+x+icon.shape[1]//2, y0+y+icon.shape[0]//2


def label(f, box, word):
    """Locate a short Chinese UI label, keeping client coordinates in 2560x1440."""
    x, y, right, bottom = box
    result = ocr_engine()(f[y:bottom, x:right], use_det=True, use_cls=False)
    if result is None or getattr(result, "boxes", None) is None or not result.txts or result.scores is None:
        return None
    for points, text, score in zip(result.boxes, result.txts, result.scores):
        if score >= .70 and word in re.sub(r"\s+", "", text):
            cx, cy = np.mean(points, axis=0)
            return x+int(cx), y+int(cy)
    return None


def counter_prompt(f):
    # Language-independent cup inside the F interaction row, not the floating world marker.
    cup = route_icon(f, SEARCH["prompt_coffee"], T["prompt_coffee"][6:39,102:138], .76)
    if not cup:
        return False
    x,y = cup
    key = route_icon(f, (x-180,y-34,x-48,y+34), T["prompt_coffee"][3:40,:29], .73)
    return bool(key or label(f,(x+24,y-42,min(W,x+380),y+42),"咖啡工坊"))


def chinese_page(f):
    """Separate the two nested titles before treating the parent breadcrumb as a page."""
    if label(f,(1710,25,2500,155),"咖啡工坊"):
        travel = label(f,(1710,1210,2540,1420),"快速移动")
        if travel:
            return "travel", travel
        return "pending", None
    if label(f,(30,25,700,166),"万能事务"):
        return "cafe", (244,740)
    if label(f,(30,25,700,166),"城中动向"):
        # A small parent breadcrumb also appears above other subpages.
        target = label(f,(840,195,1720,625),"万能事务")
        if target or route_icon(f, SEARCH["ca_title"], T["ca_title"][:,:66], .76):
            return "leisure", (1282,400)
    if label(f,(210,535,805,965),"城中动向"):
        return "city", (520,770)
    return None, None


def find_marker(f, thr=0.6):
    """Centre of the floating 'Coffeehouse' marker over the counter, at any distance, or None."""
    # Crop off the English caption. White cup edges are shared by both languages.
    icon = cv2.cvtColor(T["marker"][:84,106:200], cv2.COLOR_BGR2GRAY)
    area = cv2.cvtColor(f[100:1000], cv2.COLOR_BGR2GRAY)
    best = (max(thr,.69), None)
    for s in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3):
        t = cv2.resize(icon, None, fx=s, fy=s)
        _, m, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED))
        if m > best[0]:
            best = (m, (x + t.shape[1] // 2, 100 + y + t.shape[0] // 2))
    if best[1] is not None:
        return best[1]
    # Retain the original full sign as a fallback for the English client.
    best = (thr, None)
    for scale in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3):
        t = cv2.resize(T["marker"], None, fx=scale, fy=scale)
        _, score, _, (x,y) = cv2.minMaxLoc(cv2.matchTemplate(f[100:1000], t, cv2.TM_CCOEFF_NORMED))
        if score > best[0]:
            best = (score, (x+t.shape[1]//2, 100+y+t.shape[0]//2))
    return best[1]


class Bot:
    def __init__(self, ctx, src, floor, lead, pace=1.0, stop_file=None):
        self.ctx, self.src, self.floor, self.lead, self.pace = ctx, src, floor, lead, pace
        self.stop_file = stop_file
        self.served = 0
        self.in_run, self.expect_ft = False, None
        self.last_known = self.last_esc = float("-inf")
        self.escapes = 0
        self.first_action = True
        self.arrived, self.steps_walked = 0.0, 0
        self.backed_up = False
        self.route_seen, self.unknown_snaps, self.last_unknown_snap = {}, 0, 0.0
        self.last_menu = -10.0
        self.next_scan = 0.0
        self.foam_until = self.heat_until = self.retry_until = self.claim_at = 0.0
        self.read_failures = 0
        self.route_cooldown = self.repeat_after = 0.0
        self.previous_page = None
        self.mouse = MouseYield(cursor())
        self.pause_reason = None
        self.clip_failures = 0
        self.black_ticks = 0
        self.capture_since = None
        self.last_tile, self.tile_retry_at = None, 0.0

    def user_busy(self):
        return self.mouse.busy(cursor(), window.is_foreground(self.ctx.hwnd), inputs.user32)

    def playable(self):
        if self.stop_file and Path(self.stop_file).exists():
            raise SystemExit("stopped: stop file")  # mid-drink too; tamp/froth release Space in their finally
        return self.src.unchanged() and (self.src.bg or self.ctx.dry_run or not self.user_busy())

    def guard(self):
        if not self.playable():
            raise Yield

    def key(self, down):
        if self.ctx.dry_run:
            log.info("[dry] space %s", "down" if down else "up")
            return
        # Target both halves even in front. Alt-Tab during a global key-down
        # would otherwise leave the physical keyboard state down in the next app.
        if down:
            self.guard()
            if self.src.bg:
                inputs.post_activate(self.src.hwnd)
            inputs.post_key_down(self.src.hwnd, "space")
        else:
            inputs.post_key_up(self.src.hwnd, "space")

    def close(self):
        self.src.roi.close()
        if not self.ctx.dry_run and window.is_valid(self.src.hwnd):
            # Focus can change between the last frame and exit.
            for key in ("space", "w", "a", "s", "d"):
                try:
                    inputs.post_key_up(self.src.hwnd, key)
                except OSError:
                    log.warning("Could not release %s", key)

    def think(self, lo, hi):
        """Human pause, scaled by --pace (0 = none)."""
        if self.first_action:
            self.first_action = False
            return
        if self.pace:
            time.sleep(random.uniform(lo, hi) * self.pace)

    def tap(self):
        self.press(NEXT_SPACE)

    def click(self, x, y, jitter=18, *, tile=False, require_release=False):
        """Return release certainty. ClickAborted always means no down was sent."""
        self.think(0.02, 0.08)
        self.guard()
        x, y = x + random.uniform(-jitter, jitter), y + random.uniform(-jitter, jitter)  # never the same pixel twice
        if self.ctx.dry_run:
            self.ctx.click(x / (W - 1), y / (H - 1))
            return True
        left, top, w, h = self.src.rect
        cx, cy = round(x*w/W), round(y*h/H)
        timing = {}
        if not self.src.bg:
            # Keep the foreground glide, but avoid a global button-down after Alt-Tab.
            glide = self.pace >= 1 if tile else self.pace > 0
            if glide:
                inputs.glide(left + cx, top + cy)
                self.mouse.reset(cursor())
                self.guard()
            timing = dict(hover_s=random.uniform(.02, .05), hold_s=random.uniform(.04, .09))
        try:
            certain = inputs.post_hover_click(
                self.src.hwnd, cx, cy, client_origin=(left, top), wait_buttons_s=.12,
                keep_going=self.playable, raise_on_uncertain=require_release, **timing)
        except OSError as error:
            if require_release:
                raise SystemExit(f"stopped: check the click result ({error})") from error
            certain = False
            reason = "release"
        else:
            reason = None if certain else inputs.last_hover_abort()
        finally:
            if not self.src.bg:
                self.mouse.reset(cursor())
        if not certain and reason != "release":
            if reason == "clip":
                self.clip_failures += 1
                if self.clip_failures == 3:
                    log.info("Paused: cannot position cursor for Coffeehouse, retrying")
            raise inputs.ClickAborted("Coffeehouse click interrupted")
        if self.clip_failures >= 3:
            log.info("resumed")
        self.clip_failures = 0
        return certain

    def snap(self, tag):
        if self.src.hwnd is None:
            return
        cv2.imwrite(str(LOG_DIR / f"{time.strftime('%H%M%S')}_{tag}.jpg"),
                    cv2.resize(self.src.grab(), (1280, 720)), [cv2.IMWRITE_JPEG_QUALITY, 70])

    def step(self, ctx):
        self.ctx = ctx  # runner's ctx carries the live hwnd for clicks
        if ctx.hwnd != self.src.hwnd:
            raise SystemExit("stopped: game window changed")
        try:
            self.src.begin()
            self.guard()
            if self.pause_reason:
                log.info("resumed")
                self.pause_reason = None
            self.act()
        except CapturePaused as exc:
            if self.capture_since is None:
                self.capture_since = time.monotonic()
            self.black_ticks += 1
            if exc.unavailable:
                self.black_ticks = max(15, self.black_ticks)
            if self.black_ticks == 15:
                log.info("Paused: background capture unavailable")
        except inputs.ClickAborted:
            # No mouse-down. Re-read the whole page before attempting any action.
            return
        except Yield as exc:
            reason = str(exc) or "mouse activity or game window changed"
            if self.pause_reason != reason:
                log.info("Paused: %s", reason)
            self.pause_reason = reason

    def act(self):
        f = self.src.grab()
        now = time.monotonic()
        if self.capture_since is not None:
            # A fade aborts local polling loops. Freeze the deadlines shared across dispatches too.
            delay = now - self.capture_since
            if self.arrived:
                self.arrived += delay
            self.last_known += delay
            self.last_esc += delay
            self.claim_at += delay
            self.route_cooldown += delay
            self.repeat_after += delay
            self.retry_until += delay
            self.last_menu += delay
            if self.black_ticks >= 15:
                log.info("resumed")
            self.capture_since, self.black_ticks = None, 0
        if self.dispatch(f, now):
            self.last_known, self.escapes = now, 0
            return
        # Unknown screen: loading, a cutscene, or some other menu. Never press Esc mid-run (it pauses the game).
        if not self.in_run and now - self.last_unknown_snap > 3 and self.unknown_snaps < 60:
            self.snap("unknown")  # evidence for whoever reads the log later
            self.last_unknown_snap, self.unknown_snaps = now, self.unknown_snaps + 1
        if self.in_run or now - self.last_known < 10 or now - self.last_esc < 4:
            return
        if self.arrived and now-self.arrived < 15:
            return
        if self.escapes >= 8:
            self.snap("lost")
            raise SystemExit("lost: could not find the way to the Coffeehouse")
        log.info("route: unknown screen -> Esc")
        self.press("esc")
        self.last_esc, self.escapes = now, self.escapes + 1

    def dispatch(self, f, now):
        """Act on the screen if it is one we know. False if nothing matched."""
        if zh.find(f,"refill",.83):
            raise SystemExit("stopped: refill dialog")
        if self.expect_ft is not None and time.monotonic() - self.claim_at > 10:
            raise SystemExit("stopped: claim result could not be confirmed")
        if seen(f, "hdr_beans"):
            self.in_run = True
            self.make_drink(f)
        elif seen(f, "hdr_base"):
            self.in_run = True
            self.resume_second()
        elif seen(f, "tamp_label"):
            self.in_run = True
            self.tamp()
        elif seen(f, "froth_btn"):
            self.in_run = True
            self.froth()
        elif seen(f, "claim"):  # rewards: Skip and Exit / Try Again / Claim Rewards
            self.rewards(f)
        elif seen(f, "exit2"):  # after a claim: Exit / Try Again
            self.after_claim(f)
        elif seen(f, "complete"):
            self.in_run = False
            if self.click(1280, 1100):  # "press anywhere to continue"
                self.wait_for("claim", 1.5)
        elif seen(f, "start_peak") or seen(f, "start"):
            self.menu(f, now)
        elif not self.in_run:
            return self.navigate(f, now)
        else:
            return False
        return True

    def navigate(self, f, now):
        if now < self.route_cooldown:
            return False
        if seen(f, "prompt_coffee") or counter_prompt(f):
            self.route("at the counter -> F")
            self.press("f")
            self.route_cooldown = time.monotonic() + 2.0
            return True

        hud = seen(f, "hud") or route_icon(f, SEARCH["hud"], T["hud"][:,:65], .80)
        if hud and self.arrived:
            if not self.steps_walked and now - self.arrived < 3.5 and find_marker(f) is None:
                return True  # Fast Travel can show the old HUD before loading.
            if self.steps_walked >= 12 or now - self.arrived >= 40:
                self.snap("counter_missing")
                raise SystemExit("lost: no Coffeehouse prompt after fast travel")
            self.walk(f)
            return True
        if seen(f, "map_coffee"):
            page, pos = "travel", (2156,1320)
        elif seen(f, "rp_title"):
            page, pos = "cafe", (244,740)
        elif seen(f, "ca_title"):
            page, pos = "leisure", (1282,400)
        elif seen(f, "menu_logo"):
            page, pos = "city", (520,770)
        elif hud:
            self.route("open the main menu")
            self.press("esc")
            time.sleep(random.uniform(.46, .61))
            return True
        else:
            # Slow OCR belongs only to navigation, never to timed drink preparation.
            if now < self.next_scan:
                return False
            page, pos = chinese_page(f)
            self.next_scan = time.monotonic()+.45
            if page == "pending":
                return True
            if page is None:
                return False
            # Discard stale OCR results if the menu changed while the engine loaded.
            x,y = pos
            fresh = self.src.grab()
            if cv2.absdiff(f[y-35:y+35,x-95:x+95],fresh[y-35:y+35,x-95:x+95]).mean() > 32:
                return True
        step, delay = {
            "city": ("城中动向",3.0), "leisure": ("万能事务",2.5),
            "cafe": ("咖啡工坊",3.0), "travel": ("快速移动",5.0)
        }[page]
        if page == self.previous_page and now < self.repeat_after:
            return False
        self.route(step, lambda: self.click(*pos, jitter=10))
        if page=="travel":
            self.arrived, self.steps_walked = time.monotonic(), 0
            self.backed_up = False
        # Let the next page advance immediately, but never double-click a fading source.
        self.previous_page = page
        self.repeat_after = time.monotonic() + delay
        self.route_cooldown = time.monotonic() + (1.65 if page == "travel" else random.uniform(.48, .65))
        return True

    def route(self, step, click=None):
        """Log a route step. Any step a 4th time before the café menu is reached means we are going in circles."""
        if self.route_seen.get(step, 0) >= 3:
            self.snap("lost")
            raise SystemExit(f"lost: '{step}' repeated without reaching the Coffeehouse menu")
        if click:
            click()  # Pre-down contention doesn't count as a visit.
        self.route_seen[step] = self.route_seen.get(step, 0) + 1
        log.info("route: %s", step)

    def press(self, key):
        self.think(0.04, 0.12)
        self.guard()
        if self.ctx.dry_run:
            self.ctx.tap(key)
        elif self.src.bg:
            inputs.post_activate(self.src.hwnd)
            inputs.post_key_tap(self.src.hwnd, key)
        else:
            inputs.post_key_tap(self.src.hwnd, key, hold=random.uniform(.04, .09))

    def walk(self, f):
        """Fast travel has a fixed heading. Walk first, then steer by the floating sign."""
        first = self.steps_walked == 0
        keys = ("w",)
        if not first:
            marker = find_marker(f)
            if marker is None:
                if self.backed_up:
                    return  # Wait for the sign or prompt within the arrival timeout.
                keys = ("s",)
            elif abs(marker[0] - W // 2) > 160:
                keys = ("w", "a" if marker[0] < W // 2 else "d")
        self.guard()
        if keys == ("s",):
            self.backed_up = True
        log.info("arrive: %s", "+".join(keys))
        duration = .34 if first else .22
        self.steps_walked += 1
        if not self.ctx.dry_run:
            inputs.post_keys_hold(self.src.hwnd, keys, duration, keep_going=self.playable)
        self.route_cooldown = time.monotonic() + (1.0 if first else .25)

    def menu(self, f, now):
        self.arrived = 0.0
        self.in_run, self.route_seen = False, {}
        if now - self.last_menu < 2.0:
            return
        self.guard()
        if not seen(f, "start_peak"):
            self.click(564, 166)
            if not self.wait_for("start_peak", 1.8):
                self.last_menu = time.monotonic()
                return
            f = self.src.grab()
        ft = read_fraction(f, FT_BOX)
        if ft is None:
            return self.retry_read("menu Free Time")
        self.read_failures = 0
        if self.expect_ft is not None:
            if ft[0] != self.expect_ft:
                raise SystemExit("stopped: could not verify balance on returning to menu")
            self.expect_ft = None
        if ft[0] - self.floor < CHEST_COST:
            raise SystemExit(f"done: Free Time {ft[0]} is at the floor {self.floor}")
        start = seen(self.src.grab(), "start_peak")
        if start:
            self.click(*start, require_release=True)
            self.last_menu = time.monotonic()
            log.info("menu: Peak Service -> Start")
            self.wait_for("hdr_beans", 2.6)

    def retry_read(self, name):
        self.read_failures += 1
        if self.read_failures >= 5:
            raise SystemExit(f"stopped: cannot verify {name} after five reads")
        log.warning("waiting for %s (%d/5)", name, self.read_failures)
        time.sleep(random.uniform(.20, .31))

    def rewards(self, f):
        self.in_run = False
        if self.expect_ft is not None:
            # Never send a second claim while the first may be in flight.
            if time.monotonic() - self.claim_at > 6:
                raise SystemExit("stopped: claim not acknowledged")
            return
        if self.served:
            log.info("run finished: %d drinks sent", self.served)
            self.served = 0
        ft, chests = read_fraction(f, FT_BOX), read_fraction(f, CHEST_BOX)
        if ft is None or chests is None:
            return self.retry_read("Free Time / chest selector")
        budget, total = ft[0], chests[1]
        # Respect an already reduced selection, including after a pause.
        k = min(chests[0], max(0, (budget - self.floor) // CHEST_COST))
        if k == 0:
            if seen(self.src.grab(), "claim"):
                self.click(828, 1320)
            raise SystemExit(f"done: Free Time {budget} is at the floor {self.floor}")
        for _ in range(chests[0] - k):
            certain = self.click(1060, 700, jitter=6, tile=True)
            time.sleep(random.uniform(.22, .30))
            if not certain:
                return  # Re-read the count before another decrement or Claim.
        # Confirm the count on two fresh frames. Leave the panel untouched on ambiguity.
        for _ in range(2):
            self.guard()
            current = self.src.grab()
            if not seen(current, "claim") or zh.find(current, "refill", .83):
                return
            selected = read_fraction(current, CHEST_BOX)
            balance = read_fraction(current, FT_BOX)
            if balance is None or selected is None:
                return self.retry_read("final reward selection")
            if selected != (k, total) or balance != ft:
                raise SystemExit("stopped: reward selection changed")
        if time.monotonic() < self.retry_until:
            return
        self.click(1732, 1320, jitter=6, require_release=True)
        self.expect_ft = budget - CHEST_COST * k
        self.claim_at = time.monotonic()
        self.read_failures = 0
        log.info("claim sent: %d chests, expected Free Time %d", k, self.expect_ft)
        self.wait_for("exit2", 2.4)

    def after_claim(self, f):
        if time.monotonic() < self.retry_until:
            return
        ft = read_fraction(f, FT_BOX)
        if ft is None:
            return self.retry_read("remaining Free Time")
        if self.expect_ft is not None and ft[0] != self.expect_ft:
            if time.monotonic() - self.claim_at < 3.5:
                return
            raise SystemExit("stopped: unexpected Free Time")
        self.expect_ft = None
        current = self.src.grab()
        if not seen(current, "exit2") or seen(current, "claim"):
            return
        if ft[0] - self.floor >= CHEST_COST:
            again = seen(current, "try_again")
            if not again:
                return self.retry_read("Try Again button")
            self.read_failures = 0
            self.click(*again, jitter=6, require_release=True)
            self.retry_until = time.monotonic() + 2.5
            log.info("next Peak Service run, Free Time %d", ft[0])
            self.wait_for("hdr_beans", 2.4)
            return
        self.click(940, 1320)
        raise SystemExit(f"done: Free Time {ft[0]} is at the floor {self.floor}")

    def read_order_stable(self, timeout=3.0, first_frame=None):
        end, prev = time.monotonic() + timeout, None
        while time.monotonic() < end:
            o = read_order(first_frame if first_frame is not None else self.src.grab())
            first_frame = None
            if o and o == prev:
                return o
            prev = o
            time.sleep(random.uniform(0.035, 0.055))
        return None

    def pick(self, items, header, timeout=3.0):
        """Click each tile until its radio shows selected. False if the panel never accepted them."""
        end = time.monotonic() + timeout
        todo, steady = list(items), 0
        while time.monotonic() < end:
            self.guard()
            f = self.src.panel()
            steady = steady + 1 if seen(f, header) else 0
            if steady < 2:  # panel still sliding/fading in: clicks there are often dropped
                time.sleep(0.05)
                continue
            todo = [n for n in todo if not is_selected(f, n)]
            if not todo:
                return True
            # Advance on visible selection. A slow checkmark must not trigger a double click.
            if todo[0] == self.last_tile and time.monotonic() < self.tile_retry_at:
                time.sleep(random.uniform(0.035, 0.055))
                continue
            try:
                self.click(*TILE[todo[0]], jitter=5, tile=True)
            except inputs.ClickAborted:
                self.guard()
                # Re-check the radio after contention just as after a sent click.
            self.last_tile = todo[0]
            self.tile_retry_at = time.monotonic() + random.uniform(0.29, 0.36)
            time.sleep(random.uniform(.085, .125))
        log.warning("tiles not accepted: %s", todo)
        return False

    def wait_for(self, name, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            frame = self.src.panel() if name in ("hdr_beans", "hdr_base") else self.src.grab()
            if seen(frame, name):
                return True
            self.guard()
            time.sleep(random.uniform(.035, .055))
        return False

    def resume_second(self):
        # The first order can still be visible after the click. Require stable reads.
        order = self.read_order_stable(1.0)
        f = self.src.grab()
        if not order or not seen(f,"hdr_base") or read_order(f)!=order:
            return
        need = [n for n in order if n in STEP2]
        actual = [STEP2[j] for j in zh.ingredients(f)]
        if set(actual)!=set(need) or any(is_selected(f,n) for n in STEP2 if n not in need):
            log.warning("step 2: ambiguous ingredients, no input")
            return time.sleep(.5)
        if self.pick(need,"hdr_base",4):
            check = self.src.grab()
            if (seen(check,"hdr_base") and read_order(check)==order
                    and set(need)=={n for n in STEP2 if is_selected(check,n)}):
                log.info("resuming step 2: %s",need)
                self.tap()
                self.served += 1
                time.sleep(.65)

    def make_drink(self, first_frame=None):
        order = self.read_order_stable(first_frame=first_frame)
        if not order:
            return
        log.info("order %s", "+".join(order))
        self.think(0.1, 0.3)  # read the ticket
        if random.random() < 0.04:
            self.think(0.3, 0.9)  # the occasional hesitation
        step1 = [n for n in order if n in BEANS + CUPS]
        step2 = [n for n in order if n in STEP2]
        if not self.pick(step1, "hdr_beans"):
            return self.snap("step1_fail")
        self.tap()
        if not self.wait_for("hdr_base", 4.0):
            return self.snap("no_step2")
        if step2 and not self.pick(step2, "hdr_base"):
            return self.snap("step2_fail")
        self.tap()
        self.served += 1
        # let the hand-off start before the next order is read (the old order stays visible briefly)
        end = time.monotonic() + 4.0
        time.sleep(random.uniform(.36, .44))
        while time.monotonic() < end:
            f = self.src.grab()
            if seen(f, "tamp_label"):
                self.tamp()
            elif seen(f, "froth_btn"):
                self.froth()
            elif seen(f, "hdr_beans") or seen(f, "complete"):
                return
            time.sleep(0.05)

    def tamp(self):
        """Release shortly before the moving fill reaches the centre of the notch."""
        f = self.src.grab()
        lab = seen(f, "adjust_label", .60)
        if not lab or time.perf_counter() < self.heat_until:
            return
        goal = lab[1]
        if not BAR_TOP <= goal < BAR_BOT:
            return
        lead = max(0., min(.06, self.lead))
        recent = []
        started = time.perf_counter()
        top = BAR_BOT
        self.key(True)
        try:
            while time.perf_counter() - started < 2.8:
                self.guard()
                img = self.src.grab(TAMP_BOX)
                now = time.perf_counter()
                top = fill_top(img)
                recent = [(t, v) for t, v in recent if now-t <= .09]
                recent.append((now, top))
                dt = now-recent[0][0]
                speed = max(0., (recent[0][1]-top)/dt) if dt >= .025 else 0.
                # A bounded prediction keeps a highlight or an old sample from releasing early.
                advance = min(32., speed * lead)
                if top <= goal + advance:
                    break
                if now-started > .55 and top >= BAR_BOT-2:
                    break  # input dropped during transition, let dispatch reacquire the panel
        finally:
            self.key(False)
        self.heat_until = time.perf_counter() + (.18 if top >= BAR_BOT-2 else 1.55)
        log.info("heat: target %d, release %d", goal, top)
        time.sleep(random.uniform(.18, .24))

    def froth(self):
        """Predict the crossing of the bright centre and send one short Space pulse."""
        if time.perf_counter() < self.foam_until:
            return
        start = last_seen = time.perf_counter()
        previous = None
        while time.perf_counter() - start < 4:
            self.guard()
            arrow, band = froth_read(self.src.grab(FROTH_BOX))
            now = time.perf_counter()
            if band is None:
                if now - last_seen > .22:
                    return
                time.sleep(.004)
                continue
            last_seen = now
            center = (band[0] + band[1]) / 2
            if previous is None or abs(center - previous[2]) > 10 or now - previous[0] > .10:
                previous = now, arrow, center
                continue
            dt = now - previous[0]
            if dt < .008 or arrow == previous[1]:
                time.sleep(.002)
                continue
            velocity = (arrow - previous[1]) / dt
            if abs(velocity) > 1800:  # jump to another arrow or a new target
                previous = None
                continue
            previous = now, arrow, center
            # Background scoring is on release: ~34 ms PrintWindow + 20 ms pulse.
            lead, limit = (.054, 64.) if self.src.bg else (.0133, 24.)
            predicted = arrow + max(-limit, min(limit, velocity * lead))
            radius = min(24., (band[1] - band[0]) * .32)
            if abs(predicted - center) > radius or (
                    not self.src.bg and abs(arrow-center) > (band[1]-band[0])*.5):
                time.sleep(.002)
                continue
            self.key(True)
            try:
                time.sleep(.020 if self.src.bg else random.uniform(.050, .060))
            finally:
                self.key(False)
            self.foam_until = time.perf_counter() + (.15 if self.src.bg else .78)
            log.info("foam: arrow %.1f, predicted %.1f, centre %.1f", arrow, predicted, center)
            time.sleep(random.uniform(.15, .21))
            return


# ---------------------------------------------------------------- offline replay
def replay(video):
    """Read the recording like the live bot would and print what it sees."""
    cap = cv2.VideoCapture(str(video))
    seq, prev, gap = [], None, True
    for t in np.arange(11.0, 98.0, 0.25):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        _, f = cap.read()
        o = read_order(f)
        if o is None:
            gap = True
        elif o == prev and (gap or seq[-1][1] != o):  # stable for 2 samples and new
            seq.append((round(float(t), 2), o))
            gap = False
        prev = o
    for t, o in seq:
        print(f"{t:6.2f}  {'+'.join(o)}")
    checks = {"hdr_beans": 13.2, "hdr_base": 18.3, "tamp_label": 120.6, "froth_btn": 144.6, "complete": 104,
              "try_again": 105.5, "start": 5}
    for name, t in checks.items():
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        _, f = cap.read()
        others = [n for n in checks if n != name and seen(f, n)]
        print(f"{name:12s} at {t}: {'ok' if seen(f, name) else 'MISSED'}  false hits: {others or '-'}")
    for t, picked in ((12.5, []), (13.2, ["fruity"]), (18.6, ["hazelnut"])):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        _, f = cap.read()
        hdr = "hdr_beans" if seen(f, "hdr_beans") else "hdr_base"
        names = BEANS + CUPS if hdr == "hdr_beans" else STEP2
        got = [n for n in names if is_selected(f, n)]
        print(f"selected at {t}: {got} (expected {picked})")

    def crop(t, box):
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        return cap.read()[1][box[1]:box[3], box[0]:box[2]]
    print("tamp fill top (notch ~601):", [fill_top(crop(t, TAMP_BOX)) for t in np.arange(119.4, 121.3, 0.2)])
    for t in (143.4, 143.8, 144.2, 144.6, 144.9, 145.1, 96.4):
        ay, bc = froth_read(crop(t, FROTH_BOX))
        print(f"froth {t}: arrow {ay and round(ay)} band {bc and tuple(map(int, bc))}")
    return seq


def refuse(why):
    log.info("exit: %s", why)  # the Bureau shows the last log line
    raise SystemExit(why)


def main(argv=None):
    p = argparse.ArgumentParser(prog="coffee", description=__doc__.split("\n\n")[0])
    p.add_argument("--build-templates", nargs="+", metavar="VIDEO", help="game capture, then optionally the route capture")
    p.add_argument("--self-test", action="store_true", help="verify the bundled templates offline")
    p.add_argument("--replay", metavar="VIDEO")
    p.add_argument("--floor", type=int, default=0, help="claim run after run until Free Time is down to this (default 0)")
    p.add_argument("--lead", type=float, default=0.02, help="tamping release lead in seconds (input lag)")
    p.add_argument("--pace", type=float, default=1.0, help="human pauses and mouse glides; 1 = like a person (default), lower = faster, 0 = fastest")
    p.add_argument("--log-dir", type=Path, help="where bot.log and snapshots go (default ./coffee-logs)")
    args = runner.add_common_args(p).parse_args(argv)
    if args.self_test:
        load_templates()
        if any(image is None for image in T.values()):
            raise SystemExit("Unreadable Coffeehouse template")
        print("PASS Coffeehouse templates", len(T))
        return
    global LOG_DIR
    LOG_DIR = args.log_dir or LOG_DIR
    handlers = [logging.StreamHandler()]
    if not args.no_game:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(LOG_DIR / "bot.log", encoding="utf-8"))
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname).1s %(message)s", datefmt="%H:%M:%S",
                        handlers=handlers)
    if args.build_templates:
        return build_templates(*args.build_templates[:2])
    if args.replay:
        load_templates()
        return replay(args.replay)
    hwnd = None
    if not args.no_game:
        hwnd = window.find_game_window()
        if not hwnd:
            refuse("Silver Palace window not found")
        _, _, w, h = window.client_rect(hwnd)
        if w > 0 and h > 0 and abs(w / h - 16 / 9) > 0.01:
            log.info("game window is %dx%d", w, h)
            refuse("Set the game to a 16:9 window or full screen")
    load_templates()
    # Overlap model loading with the trip to the counter.
    if args.start_enabled and not args.dry_run and not args.no_game:
        threading.Thread(target=ocr_engine, daemon=True).start()
    ctx = runner.Ctx(args.dry_run)
    bot = Bot(ctx, Screen(hwnd), args.floor, args.lead, args.pace, args.stop_file)
    try:
        runner.run(bot.step, args, interval=0.05, jitter=0.0, allow_background=True)
    except SystemExit as e:
        log.info("exit: %s", e)  # the log is all a routine leaves behind
        raise
    except Exception:
        log.exception("crashed")
        bot.snap("crash")
        raise
    finally:
        bot.close()


if __name__ == "__main__":
    main()
