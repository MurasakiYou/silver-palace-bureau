"""Coffeehouse mini-game bot. Reads the screen, clicks tiles and presses Space.

  python -m automation.tasks.coffee --build-templates VIDEO   # cut templates from a capture of the mini-game
  python -m automation.tasks.coffee --replay VIDEO            # offline self-check of the screen reader
  python -m automation.tasks.coffee --start-enabled --floor 0 # live (run elevated, like the game)

From anywhere in the game: travels to the Coffeehouse, plays Peak Service and claims each run's chests
until Free Time is down to --floor, then exits on the Coffeehouse menu.
Design and screen facts: docs/coffeehouse-notes.md. All coordinates are in 2560x1440 space.
"""
import argparse
import csv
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
TAMP_BOX = (BAR_X - 6, BAR_TOP, BAR_X + 7, BAR_BOT)
FROTH_BOX = (1610, BAR_TOP, 1925, 1140)  # arrow strip, bar and the progress ring
_ang = np.linspace(-np.pi / 2, 1.5 * np.pi, 72, endpoint=False)[4:]  # clockwise from 12 o'clock, minus the fixed tick
RING = ((1062 - BAR_TOP + 67 * np.sin(_ang)).astype(int), (1845 - 1610 + 67 * np.cos(_ang)).astype(int))


def fill_top(img):
    """Tamping: y of the top of the fill, from a TAMP_BOX grab (BAR_BOT when empty)."""
    v = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)[..., 2].mean(axis=1)
    dark = np.nonzero(v[::-1] <= 120)[0]
    return BAR_BOT - (dark[0] if len(dark) else len(v))


def froth_read(img):
    """Froth: (arrow y, (band top, band bottom), ring progress 0-1) from a FROTH_BOX grab; None where unseen."""
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(int)
    col = hsv[:BAR_BOT - BAR_TOP, BAR_X + 5 - 1610:BAR_X + 17 - 1610, 2].mean(axis=1)  # right half: the arrow tip pokes into the left
    band = np.nonzero(col > 100)[0]
    if len(band):  # longest unbroken run; the arrow's glow adds a separate bright patch
        band = max(np.split(band, np.nonzero(np.diff(band) > 3)[0] + 1), key=len)
    s, (_, y) = best(img[:BAR_BOT - BAR_TOP + 40, :1712 - 1610], "arrow")  # brass behind it defeats colour masks
    ring = float((hsv[RING[0], RING[1], 2] > 200).mean())
    return (y + 23 + BAR_TOP if s > 0.5 else None,
            (band.min() + BAR_TOP, band.max() + BAR_TOP) if len(band) else None, ring)


# ---------------------------------------------------------------- frame sources
class Screen:
    """Game client area, scaled to 2560x1440."""

    def __init__(self, hwnd):
        self.hwnd = hwnd

    def grab(self, box=(0, 0, W, H)):
        left, top, w, h = window.client_rect(self.hwnd)
        if h<1 or abs(w/h-16/9)>.01:
            raise SystemExit("stopped: need 16:9")
        s = h / H
        x0, y0, x1, y1 = box
        img = capture.capture_screen_bgr(left + round(x0 * s), top + round(y0 * s),
                                         round((x1 - x0) * s), round((y1 - y0) * s))
        if img is None:
            raise RuntimeError("screen capture failed")
        return img if s == 1 else cv2.resize(img, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)


# ---------------------------------------------------------------- live bot
class Yield(Exception):
    """The user moved the mouse or left the game: stop acting until they are idle again."""


IDLE_S = 5.0  # seconds without the user touching the mouse before the bot acts


def cursor():
    p = wintypes.POINT()
    inputs.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def input_idle_seconds():
    """Seconds since the last keyboard/mouse input of any kind (only meaningful before we inject any)."""
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    li = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li))
    return (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000


FT_BOX, CHEST_BOX = (1900, 40, 2560, 125), (1180, 770, 1380, 830)  # "213/300" top right, "8/8" chests
CHEST_COST = 2  # Free Time per Peak chest (16 for 8, 38 for 19, 24 for 12)
_OCR = []


def ocr_engine():
    if not _OCR:
        from rapidocr import RapidOCR  # Load only when navigation or counters need OCR.
        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        _OCR.append(RapidOCR())
    return _OCR[0]


def read_fraction(f, box):
    """(a, b) from text like '213/300' or '8/8' inside box, or None."""
    x0, y0, x1, y1 = box
    for t in ocr_engine()(f[y0:y1, x0:x1]).txts or ():
        m = re.search(r"(\d+)\s*/\s*(\d+)", t)
        if m:
            return int(m[1]), int(m[2])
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
    result = ocr_engine()(f[y:bottom, x:right])
    if not result or result.boxes is None or not result.txts or result.scores is None:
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
        now = time.monotonic()
        self.last_known, self.last_esc, self.escapes = now, 0.0, 0
        self.arrived, self.steps_walked, self.marker_side = 0.0, 0, 1
        self.route_seen, self.unknown_snaps, self.last_unknown_snap = {}, 0, 0.0
        self.last_menu = 0.0
        self.next_scan = 0.0
        self.cursor, self.user_at, self.paused = cursor(), time.monotonic() - IDLE_S, False
        self.moved_at = 0.0

    def user_busy(self):
        """True while the user has moved the mouse in the last IDLE_S seconds or the game is not in front.
        Our clicks re-sync self.cursor; a single jump (the game re-centring the cursor on a screen change)
        is ignored, two within a second mean a hand on the mouse."""
        pos = cursor()
        if pos != self.cursor:
            now = time.monotonic()
            if now - self.moved_at < 1.0:
                self.user_at = now
            self.cursor, self.moved_at = pos, now
        return time.monotonic() - self.user_at < IDLE_S or not window.is_foreground(self.ctx.hwnd)

    def guard(self):
        if self.stop_file and Path(self.stop_file).exists():
            raise SystemExit("stopped: stop file")  # mid-drink too; tamp/froth release Space in their finally
        if not self.ctx.dry_run and self.user_busy():
            raise Yield

    def key(self, down):
        if self.ctx.dry_run:
            log.info("[dry] space %s", "down" if down else "up")
            return
        if down:
            self.guard()
        (inputs.key_down if down else inputs.key_up)("space")

    def think(self, lo, hi):
        """Human pause, scaled by --pace (0 = none)."""
        if self.pace:
            time.sleep(random.uniform(lo, hi) * self.pace)

    def tap(self):
        self.think(0.035, 0.075)
        self.guard()
        self.ctx.tap(NEXT_SPACE)

    def click(self, x, y, jitter=18, *, tile=False):
        if tile:
            self.think(0.015, 0.045)
        else:
            self.think(0.02, 0.08)
        self.guard()
        x, y = x + random.uniform(-jitter, jitter), y + random.uniform(-jitter, jitter)  # never the same pixel twice
        self.ctx.click(x / (W - 1), y / (H - 1), restore_cursor=False, glide_to=not tile and self.pace > 0)
        self.cursor = cursor()  # our own movement (and any game re-centring) is not the user

    def snap(self, tag):
        cv2.imwrite(str(LOG_DIR / f"{time.strftime('%H%M%S')}_{tag}.jpg"),
                    cv2.resize(self.src.grab(), (1280, 720)), [cv2.IMWRITE_JPEG_QUALITY, 70])

    def step(self, ctx):
        self.ctx = ctx  # runner's ctx carries the live hwnd for clicks
        if not ctx.dry_run and self.user_busy():
            if not self.paused:
                log.info("paused: you have the mouse or another window; resuming after %.0fs idle with the game in front", IDLE_S)
            self.paused = True
            return
        if self.paused:
            log.info("resumed")
            self.paused = False
        try:
            self.act()
        except Yield:
            log.info("yielded to you mid-action")

    def act(self):
        f = self.src.grab()
        now = time.monotonic()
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
            self.click(1280, 1100)  # "press anywhere to continue"
            time.sleep(1.5)
        elif seen(f, "start_peak") or seen(f, "start"):
            self.menu(f, now)
        elif not self.in_run:
            return self.navigate(f, now)
        else:
            return False
        return True

    def navigate(self, f, now):
        if seen(f, "prompt_coffee") or counter_prompt(f):
            self.route("at the counter -> F")
            self.press("f")
            time.sleep(random.uniform(1.9,2.2))
            return True

        hud = seen(f, "hud") or route_icon(f, SEARCH["hud"], T["hud"][:,:65], .80)
        if hud and self.arrived and now-self.arrived < 40 and self.steps_walked < 25:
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
            time.sleep(random.uniform(1.4,1.7))
            return True
        else:
            # Slow OCR belongs only to navigation, never to timed drink preparation.
            if now < self.next_scan:
                return False
            page, pos = chinese_page(f)
            self.next_scan = time.monotonic()+.45
            if page in (None, "pending"):
                return False
            # Discard stale OCR results if the menu changed while the engine loaded.
            x,y = pos
            fresh = self.src.grab()
            if cv2.absdiff(f[y-35:y+35,x-95:x+95],fresh[y-35:y+35,x-95:x+95]).mean() > 32:
                return False
        step, delay = {
            "city": ("城中动向",3.0), "leisure": ("万能事务",2.5),
            "cafe": ("咖啡工坊",3.0), "travel": ("快速移动",5.0)
        }[page]
        self.route(step)
        self.click(*pos,jitter=10)
        if page=="travel":
            self.arrived, self.steps_walked = time.monotonic(), 0
        time.sleep(random.uniform(delay-.1,delay+.25))
        return True

    def route(self, step):
        """Log a route step. Any step a 4th time before the café menu is reached means we are going in circles."""
        self.route_seen[step] = self.route_seen.get(step, 0) + 1
        if self.route_seen[step] > 3:
            self.snap("lost")
            raise SystemExit(f"lost: '{step}' repeated without reaching the Coffeehouse menu")
        log.info("route: %s", step)

    def press(self, key):
        self.think(0.04, 0.12)
        self.guard()
        self.ctx.tap(key)

    def walk(self, f):
        """Just fast-travelled; the arrival camera angle varies. Turn toward the floating Coffeehouse marker
        and step toward it until the F prompt shows (dispatch checks the prompt first)."""
        m = find_marker(f)
        self.guard()
        if m is not None:
            self.marker_side = 1 if m[0] >= W // 2 else -1
        if m is None:
            action, dx = "look around", 320 * self.marker_side  # back toward where it was last seen
        elif abs(m[0] - W // 2) > 160:
            action, dx = f"turn to marker at x={m[0]}", int((m[0] - W // 2) * 0.7)  # ~0.85 px of view per count
        else:
            action, dx = "step forward", 0
        log.info("arrive: %s", action)
        if not self.ctx.dry_run:
            if dx:
                for _ in range(10):  # a smooth turn, not one jump
                    inputs.move_rel(dx // 10, 0)
                    time.sleep(0.012)
            else:
                inputs.key_down("w")
                try:
                    time.sleep(random.uniform(.31,.37))
                finally:
                    inputs.key_up("w")
        self.steps_walked += 1
        time.sleep(0.25)

    def menu(self, f, now):
        self.arrived = 0.0
        self.in_run, self.route_seen = False, {}  # reached the café
        if now - self.last_menu < 8:
            return
        ft = read_fraction(f, FT_BOX)
        if ft is None:
            return log.warning("menu: could not read Free Time")
        if ft[0] - self.floor < CHEST_COST:
            raise SystemExit(f"done: Free Time {ft[0]} is at the floor {self.floor}")
        self.last_menu = now
        log.info("menu: Peak Service -> Start")
        if not seen(f, "start_peak"):
            for _ in range(2):  # the first click may only activate the window
                self.click(564, 166)
                time.sleep(random.uniform(.78,.94))
                if seen(self.src.grab(), "start_peak"):
                    break
        f = self.src.grab()
        start = seen(f, "start_peak")
        if start:
            self.click(*start)
            time.sleep(3)
            self.snap("after_start")

    def rewards(self, f):
        self.in_run = False
        if self.served:  # a run we played just ended
            log.info("run finished: %d drinks sent", self.served)
            self.snap("rewards")
            self.served = 0
        ft, chests = read_fraction(f, FT_BOX), read_fraction(f, CHEST_BOX)
        if ft is None or chests is None:
            self.snap("ocr_fail")
            return log.warning("rewards: could not read Free Time %s / chests %s", ft, chests)
        if not (0 <= ft[0] <= ft[1] == 300 and 1 <= chests[0] == chests[1] <= 99):
            raise SystemExit("stopped: inconsistent reward counters")
        ft, chests = ft[0], chests[1]
        k = min(chests, max(0, (ft - self.floor) // CHEST_COST))
        log.info("rewards: %d chests, Free Time %d, floor %d -> claim %d", chests, ft, self.floor, k)
        if k == 0:
            self.click(828, 1320)  # Skip and Exit
            raise SystemExit(f"done: Free Time {ft} is at the floor {self.floor}")
        for _ in range(chests - k):
            self.click(1060, 700, jitter=6)  # "-"
            time.sleep(0.35)
        sel = read_fraction(self.src.grab(), CHEST_BOX)
        if sel != (k, chests):  # never spend Free Time on a count we did not verify
            self.snap("claim_mismatch")
            self.click(828, 1320)
            raise SystemExit(f"stopped: chest selector shows {sel}, expected {k}/{chests}; nothing claimed")
        current = self.src.grab()
        if not seen(current,"claim") or read_fraction(current, FT_BOX)!=(ft,300) or read_fraction(current,CHEST_BOX)!=(k,chests):
            raise SystemExit("stopped: reward panel changed")
        self.expect_ft = ft - CHEST_COST * k
        self.click(1732, 1320)  # Claim Rewards
        time.sleep(2.5)
        self.snap("claimed")

    def after_claim(self, f):
        ft = read_fraction(f, FT_BOX)
        ft = ft and ft[0]
        log.info("claimed: Free Time now %s (expected %s)", ft, self.expect_ft)
        if self.expect_ft is not None and ft != self.expect_ft:
            raise SystemExit("stopped: unexpected Free Time")
        self.expect_ft = None
        if ft is not None and ft - self.floor >= CHEST_COST:
            again = seen(f, "try_again")
            self.click(*(again or (1620, 1320)))  # Try Again: straight into the next Peak run
            return time.sleep(3)
        self.click(940, 1320)  # Exit
        raise SystemExit(f"done: Free Time {ft} is at the floor {self.floor}")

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
        last_tile, retry_at = None, 0.0
        while time.monotonic() < end:
            f = self.src.grab()
            steady = steady + 1 if seen(f, header) else 0
            if steady < 2:  # panel still sliding/fading in: clicks there are often dropped
                time.sleep(0.05)
                continue
            todo = [n for n in todo if not is_selected(f, n)]
            if not todo:
                return True
            # Advance on visible selection. A slow checkmark must not trigger a double click.
            if todo[0] == last_tile and time.monotonic() < retry_at:
                time.sleep(random.uniform(0.035, 0.055))
                continue
            last_tile = todo[0]
            self.click(*TILE[last_tile], jitter=5, tile=True)
            retry_at = time.monotonic() + random.uniform(0.29, 0.36)
            time.sleep(random.uniform(0.135, 0.185))
        log.warning("tiles not accepted: %s", todo)
        return False

    def wait_for(self, name, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if seen(self.src.grab(), name):
                return True
            time.sleep(0.05)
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
        self.think(0.045, 0.105)
        if random.random() < 0.04:
            self.think(0.09, 0.19)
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
        time.sleep(0.5)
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
        """Hold Space; release when the fill reaches the notch (minus lag lead)."""
        f = self.src.grab()
        lab = seen(f, "adjust_label", 0.6)
        if not lab:
            return self.snap("tamp_no_notch")
        notch = lab[1]
        if fill_top(self.src.grab(TAMP_BOX)) < BAR_BOT - 10:  # already tamped; its result is still on screen
            return time.sleep(0.1)
        lead = self.lead + random.uniform(-0.01, 0.02) * (self.pace > 0)  # a hand is never exact
        trace, t0, presses = [], time.monotonic(), 1
        self.key(True)
        try:
            while time.monotonic() - t0 < 6:
                top = fill_top(self.src.grab(TAMP_BOX))
                now = time.monotonic() - t0
                if top >= BAR_BOT - 2 and now > 0.6 * presses and presses < 4:  # press landed before the UI took input
                    self.key(False)
                    time.sleep(0.08)
                    self.key(True)
                    presses += 1
                trace.append((now, top))
                old = [s for s in trace if now - s[0] <= 0.2]
                v = (old[0][1] - top) / max(1e-3, now - old[0][0]) if len(old) > 1 else 0
                if top - v * lead <= notch:
                    break
        finally:
            self.key(False)
        log.info("tamp: notch %d, released at fill %d after %.2fs (%d samples)", notch, top, trace[-1][0], len(trace))
        time.sleep(0.35)
        self.snap("tamp_result")

    def froth(self):
        """Hold Space while the arrow is inside the gold band (the ring only fills then, per the
        capture). If the arrow sits below the band, hold too, in case Space is what lifts it."""
        if froth_read(self.src.grab(FROTH_BOX))[2] >= 0.8:  # finished round still fading out
            return time.sleep(0.1)
        out = open(LOG_DIR / f"froth_{time.strftime('%H%M%S')}.csv", "w", newline="")
        w = csv.writer(out)
        w.writerow(["t", "arrow", "band_top", "band_bot", "ring", "hold"])
        hold, t0, gone, below_since, shot = False, time.monotonic(), 0, None, -1.0
        frames = LOG_DIR / f"froth_{time.strftime('%H%M%S')}"
        frames.mkdir(exist_ok=True)
        try:
            while time.monotonic() - t0 < 20:
                now = time.monotonic() - t0
                img = self.src.grab(FROTH_BOX)
                ay, band, ring = froth_read(img)
                if now - shot >= 0.2:  # the ring rule is still unconfirmed; keep evidence
                    cv2.imwrite(str(frames / f"{now:05.2f}_h{int(hold)}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 70])
                    shot = now
                if ay is None or band is None or ring >= 0.97:  # the arrow template is the reliable "UI is up" signal
                    gone += 1
                    if hold and ring >= 0.97:
                        self.key(False)
                        hold = False
                    if gone > 25:  # ~0.3 s
                        break
                    continue
                gone = 0
                m = (band[1] - band[0]) * 0.15
                inside = ay is not None and band[0] + m <= ay <= band[1] - m
                below = ay is not None and ay > band[1] - m  # screen y grows downward
                below_since = (below_since or now) if below else None
                want = inside or (below_since is not None and now - below_since > 0.5)
                if want != hold:
                    self.key(want)
                    hold = want
                w.writerow([round(now, 3), ay and round(ay), band[0], band[1], round(ring, 2), int(hold)])
        finally:
            if hold:
                self.key(False)
            out.close()
        log.info("froth done after %.1fs", time.monotonic() - t0)
        self.snap("froth_result")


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
        ay, bc, ring = froth_read(crop(t, FROTH_BOX))
        print(f"froth {t}: arrow {ay and round(ay)} band {bc and tuple(map(int, bc))} ring {ring:.2f}")
    return seq


def main(argv=None):
    p = argparse.ArgumentParser(prog="coffee", description=__doc__.split("\n\n")[0])
    p.add_argument("--build-templates", nargs="+", metavar="VIDEO", help="game capture, then optionally the route capture")
    p.add_argument("--replay", metavar="VIDEO")
    p.add_argument("--floor", type=int, default=0, help="claim run after run until Free Time is down to this (default 0)")
    p.add_argument("--lead", type=float, default=0.02, help="tamping release lead in seconds (input lag)")
    p.add_argument("--pace", type=float, default=1.0, help="human pauses and mouse glides; 1 = normal, 0 = fastest")
    p.add_argument("--log-dir", type=Path, help="where bot.log and snapshots go (default ./coffee-logs)")
    args = runner.add_common_args(p).parse_args(argv)
    global LOG_DIR
    LOG_DIR = args.log_dir or LOG_DIR
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname).1s %(message)s", datefmt="%H:%M:%S",
                        handlers=[logging.StreamHandler(), logging.FileHandler(LOG_DIR / "bot.log", encoding="utf-8")])
    if args.build_templates:
        return build_templates(*args.build_templates[:2])
    load_templates()
    if args.replay:
        return replay(args.replay)
    hwnd = window.find_game_window()
    if not hwnd:
        raise SystemExit("Silver Palace window not found")
    _, _, w, h = window.client_rect(hwnd)
    if h < 1 or abs(w / h - 16 / 9) > 0.01:
        raise SystemExit(f"Coffeehouse requires a 16:9 client area, got {w}x{h}")
    if not args.dry_run and input_idle_seconds() >= 10 and not window.focus(hwnd):
        log.warning("could not bring the game to the front")
    if not args.dry_run:
        def refocus():  # a routine started while you were busy takes over once you have left the PC alone
            while True:
                time.sleep(5)
                if window.is_valid(hwnd) and not window.is_foreground(hwnd) and input_idle_seconds() >= 30:
                    log.info("you have been idle 30 s: bringing the game to the front")
                    window.focus(hwnd)
        threading.Thread(target=refocus, daemon=True).start()
    ctx = runner.Ctx(args.dry_run)
    bot = Bot(ctx, Screen(hwnd), args.floor, args.lead, args.pace, args.stop_file)
    try:
        runner.run(bot.step, args, interval=0.05, jitter=0.0)
    except SystemExit as e:
        log.info("exit: %s", e)  # the log is all a routine leaves behind
        raise
    except Exception:
        log.exception("crashed")
        bot.snap("crash")
        raise
    finally:
        if not args.dry_run:
            for k in ("space", "w"):
                inputs.key_up(k)


if __name__ == "__main__":
    main()
