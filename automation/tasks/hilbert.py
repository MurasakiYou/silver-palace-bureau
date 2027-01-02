"""Silver Palace Hilbert's Hotel Roguelike Auto-Runner (zero-injection external automation).

Completes a Hilbert's Hotel run end-to-end once you are inside the Hotel lobby/first room:
  1. Room start: steers toward the glowing hourglass and presses F on "Start Battle" / "Start Event".
  2. Combat rooms: runs our proven 60 Hz Casual Mode Combat Assist (MMB lock-on, held LMB,
     1.6 ms RMB Parry & Shift Dodge) — including seamless background fighting if you Alt-Tab.
  3. Reward screens: selects Catalyst / Privilege Card / Memento / Silvercraft cards and clicks Confirm.
  4. Random Events & Shops: resolves event dialogs; in a Supplies Shop room presses F on the clerk's "Purchase" once,
     spends the Hospitality Vouchers best quality first (gold > purple > blue > catalyst, then the dearer item,
     scrolling down for Mementos), then leaves for the doors (--skip-shop: leave without buying).
  5. Next-room navigation: locates official doorway markers (Boss > Battle > Event > Shop > Elite),
     walks through using camera-relative WASD, with visual steering as a foreground fallback.
  6. Last room: with --spend-vitality, claims the Check-In Incentives once (2x if the Vitality allows, else 1x; the
     Vitality top-up is only ever closed), then Check Out. Without it, Give Up on that popup.
  7. Results screen ("Check Out" / "Cancel Room"): clicks Exit (never Try Again) and pops a desktop toast.
  Unknown screens are logged and snapshotted to <log dir>/snaps/.

Controls:
  - F10:    Stop & exit immediately from anywhere (releases LMB/W cleanly)
  - Insert: Save a diagnostic full-frame snapshot to <log dir>/snaps/

Offline verification:
  python -m automation.tasks.hilbert --self-test
  python -m automation.tasks.hilbert --dry-run --no-game --start-enabled --max-steps 3
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import math
import dataclasses
import json
import logging
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Literal

import cv2
import numpy as np

from automation.core import capture, inputs, window
from automation.core.inputs import ClickAborted
from automation.tasks.combat import (
    KeyEdge,
    PromptDetector,
    VK_F10,
    VK_INSERT,
    is_cursor_visible,
    roi_rect,
    roi_rect_local,
)
from automation.tasks.hilbert_vision import (
    ASSETS_DIR as HILBERT_ASSETS,
    TEMPLATE_DIR,
    CARD_CLICK_Y,
    CARD_CONFIRM_XY,
    CARD_KEYWORDS,
    CARD_SLOTS_X,
    DOOR_Y0,
    DOOR_PRIORITY_ALL,
    DOOR_PRIORITY_SAFE,
    EVENT_DIALOGUE_XY,
    TIER_NAMES,
    BeaconTarget,
    DoorTarget,
    HilbertObservation,
    HilbertVision,
    OcrBox,
    RewardCard,
    ShopCard,
    ShopScan,
    best_reward,
    is_clerk_label,
    pick_card,
)

REPO = Path(__file__).resolve().parents[2]
BASE = Path(getattr(sys, "_MEIPASS", REPO))  # helper.exe (PyInstaller) unpacks its data here
LIVE_DIR = Path.cwd() / "hilbert-logs"  # the log file's folder (--log-file)
FRAMES = Path(os.environ.get("SP_FRAMES", REPO / "work"))  # real captures for --self-test, if present
SNAP_STATES = ("shop", "settlement", "event", "card_select", "entrance", "pause_menu", "tally_confirm", "redeem_popup")
UNKNOWN_SNAP_S = 2.5   # snapshot + log when nothing is recognised for this long
BATTLE_GRACE_S = 2.5   # battle cues may vanish this long (OCR dropout, camera shake) before the battle ends
MIN_BATTLE_S = 5.0     # shorter "battles" are not counted as cleared rooms
SHOP_CLOSE_XY = (0.961, 0.057)  # Store's top-right close button (real 2000x1125 capture)
DOOR_MOMENTUM_S = 2.5  # keep walking this long after the door label scrolls off the top, right at the archway
# ... this long when the label was last seen high (a close door: its label leaves the top edge a few steps early)
DOOR_MOMENTUM_HIGH_S, DOOR_HIGH_Y = 5.5, 0.22
# Shop visit caps, so it always ends: items bought, failed buys/reads, shop ticks, scrolls without a buy in between.
SHOP_MAX_BUYS, SHOP_MAX_FAILS, SHOP_MAX_TICKS, SHOP_MAX_SCROLLS = 25, 2, 80, 3
SHOP_MAX_PROMPTS = 3          # F presses on the clerk's "Purchase" per room (F may hit "Restore HP" first)
SHOP_SCROLL_XY = (0.35, 0.50)  # over the Store's item list
SHOP_SCROLL_NOTCHES = 10      # wheel notches to reach the list's top or bottom
# Unfocused game: menus are driven with PostMessageW to its window only (never SendInput, the user is in another app).
BG_MENU_STATES = ("card_select", "shop", "event", "dismiss", "settlement", "pause_menu", "tally_confirm", "start_prompt",
                  "redeem_popup", "stamina_topup")
BG_STALL_TICKS = 6  # back off for one interval, then re-read and try again
NAV_EXPORT = None
NAV_GRACE_S = 4.5
NAV_SEARCH_S = 60.0  # per room and objective, including stalls, prompt selection and sidesteps
DOOR_KINDS = {1: "battle", 2: "elite", 3: "boss", 4: "shop", 6: "event"}
BATTLE_NPCS = (7, 8, 10, 13)
NPC_LABELS = {1: "incentives", 2: "purchase", 3: "start event", 4: "restore hp", 6: "check out",
              **dict.fromkeys(BATTLE_NPCS, "start battle")}
FOCUS_TURN = "Turning the camera needs focus — refocus Silver Palace to go on"
# Camera turns, in view widths. shortcut: fixed from coffee.py's ~0.85 px per count at 2560 and the 19:00 run's circles;
# re-measuring it from two steers read 0.01..0.02 OCR jitter as turn rate (5346, 2.2x overshoots in the 23:00 run).
TURN_COUNTS_PER_VIEW, TURN_CHUNK = 2400, 48  # mouse counts per view width; counts per 10 ms step (a smooth turn)
SCAN_STEP, SCAN_STEPS = 0.76, 10  # look-around step (views overlap, no label skipped) and steps per full turn
TURN_AWAY = 1.25                 # about 110 degrees: off a wall the last walk could not pass
# Doors are walked through dead centre: at 0.08 the character grazed the frame and the swung-open door leaf (23:00 run).
STEER_GAIN, DOOR_TOL, BEACON_TOL = 1.08, 0.04, 0.055
DOOR_TOL_CLOSE, DOOR_CLOSE_Y = 0.025, 0.30  # tighter once the label is high on screen (the door is close)
# A walk burst that leaves the view above the character this unchanged (mean grey difference, 96x28) was blocked.
# shortcut: a guess (blocked ~1, free walking well above); the log prints the value under 6, tune it from a live run.
WALK_STILL_DIFF = 2.5
CARD_SETTLE_S = 0.65  # cards fly in for about 0.6 s and Timer_BanConfirm ignores Confirm for 0.5 s
# After Confirm the picked card flies off for 5..8 s with Confirm hidden (HideButton): nothing is sent meanwhile.
CARD_CLOSING_HOLD_S = 8.5
CARD_CONFIRM_RETRY_S = 2.0  # Confirm still lit this long after F: click it
CARD_BLIND_TRIES = 4        # picks that never lit Confirm (brightness misread?): confirm anyway while it shows
DISMISS_SETTLE_S = 1.0      # reward tips / the Catalyst bonus "Click anywhere to close.": let the animation end first
REDEEM_SEARCH_S = 60.0      # last room: look this long for the Check-In Incentives before checking out
REDEEM_WAIT_S = 4.0         # after a Claim click: wait this long for the game (reward tip or Vitality top-up)
REDEEM_EMPTY_TICKS = 3      # let the popup finish opening before accepting a Give Up-only read


@dataclasses.dataclass(frozen=True)
class NavDoor:
    npc_id: int
    target_event_id: int
    event_type: int
    portal_created: bool
    enabled: bool
    consumed: bool
    selected: bool
    pos: tuple[float, float, float]
    yaw: float
    ext_x: float
    ext_y: float


@dataclasses.dataclass(frozen=True)
class NavNPC:
    instance_id: int
    npc_table_id: int
    npc_type: int
    interact_id: int
    has_appearance: bool
    pos: tuple[float, float, float]


@dataclasses.dataclass(frozen=True)
class HilbertNav:
    seq: int
    step: int
    status: int
    event_id: int
    in_battle: bool
    in_fight_state: bool
    in_transmit: bool
    rooms_ready: bool
    player: tuple[float, float, float]
    fwd: tuple[float, float]
    doors: tuple[NavDoor, ...]
    npcs: tuple[NavNPC, ...]
    selected_interact_id: int
    row_interact_ids: tuple[int, ...]

    @property
    def loading(self):
        return self.in_transmit or not self.rooms_ready


def _parse_nav(lines: list[str]) -> HilbertNav | None:
    def flag(s):
        if s not in ("0", "1"):
            raise ValueError("bad flag")
        return s == "1"

    def coords(fields):
        values = tuple(map(float, fields))
        if not all(map(math.isfinite, values)):
            raise ValueError("bad coordinates")
        return values

    if len(lines) < 2 or lines[-1] != f"End\t{len(lines) - 1}":
        raise ValueError("incomplete snapshot")
    h = lines[0].split("\t")
    if h[:2] != ["BureauHilbertNav", "1"] or len(h) not in (4, 15) or int(h[2]) < 1:
        raise ValueError("bad header")
    if len(h) == 4 and h[3] == "none" and len(lines) == 2:
        return None
    if len(h) != 15 or len(lines) < 3:
        raise ValueError("missing room data")
    fwd = coords(h[13:])
    if math.hypot(*fwd) <= .001:
        raise ValueError("no horizontal heading")
    doors, npcs = [], []
    for line in lines[1:-2]:
        p = line.split("\t")
        if p[0] == "D" and len(p) == 14:
            doors.append(NavDoor(*map(int, p[1:4]), *map(flag, p[4:8]), coords(p[8:11]), *coords(p[11:])))
        elif p[0] == "N" and len(p) == 9:
            npcs.append(NavNPC(*map(int, p[1:5]), flag(p[5]), coords(p[6:])))
        else:
            raise ValueError("bad room row")
    tag, selected, count, csv = lines[-2].split("\t")
    ids = tuple(map(int, csv.split(","))) if csv else ()
    chosen = int(selected)
    if (tag != "U" or len(ids) != int(count) or any(i <= 0 for i in ids)
            or len(set(ids)) != len(ids) or (chosen and chosen not in ids)):
        raise ValueError("bad prompt list")
    return HilbertNav(*map(int, h[2:6]), *map(flag, h[6:10]), coords(h[10:13]), fwd,
                      tuple(doors), tuple(npcs), chosen, ids)


def read_nav(path=None, max_age=1.5, *, reset_after_ns=None) -> HilbertNav | Literal["none"] | None:
    """Only an explicit, complete reset written after Exit can confirm leaving the hotel."""
    path = path or NAV_EXPORT
    if path is None:
        return None
    for attempt in range(3):
        try:
            stamp = path.stat().st_mtime_ns
            lines = path.read_text(encoding="utf8").splitlines()
            if stamp == path.stat().st_mtime_ns:
                if not 0 <= time.time() - stamp / 1e9 < max_age:
                    return None
                nav = _parse_nav(lines)
                if nav is None and reset_after_ns is not None and stamp > reset_after_ns:
                    return "none"
                return nav
        except FileNotFoundError:
            return None
        except (ValueError, OSError):
            pass
        if attempt < 2:
            time.sleep(.02)
    return None


def nav_target(nav: HilbertNav, *, avoid_elite=True, shop=True, checkout=True,
               redeem=False, cleared=False) -> NavNPC | NavDoor | None:
    if nav.loading or nav.in_battle or nav.in_fight_state:
        return None
    visible = [n for n in nav.npcs if n.has_appearance]

    def nearest(types):
        return min((n for n in visible if n.npc_type in types),
                   key=lambda n: (n.interact_id not in nav.row_interact_ids, math.dist(nav.player, n.pos)),
                   default=None)

    if final := nearest((6,)):
        # Elite rooms may also have a chest. Only a Settlement marks the last room.
        if redeem and (chest := nearest((1,))):
            return chest
        return final if checkout else None
    if shop and (clerk := nearest((2,))):
        return clerk
    # EnmWantedStepStatus START=0, FINISHED=1. Starters may outlive their objective.
    if not cleared and nav.status == 0:
        starter = nearest(BATTLE_NPCS) or nearest((3,))
        if starter:
            return starter
        if not any(n.npc_type == 2 for n in visible) and (healer := nearest((4,))):
            return healer
    priority = DOOR_PRIORITY_SAFE if avoid_elite else DOOR_PRIORITY_ALL
    doors = [d for d in nav.doors if d.portal_created and d.enabled and not d.consumed]
    if avoid_elite and any(d.event_type != 2 for d in doors):
        doors = [d for d in doors if d.event_type != 2]
    return min(doors, key=lambda d: (priority.index(DOOR_KINDS[d.event_type])
                                    if d.event_type in DOOR_KINDS else len(priority),
                                    not d.selected, d.npc_id), default=None)


def nav_walk_action(fwd, dx, dy, offset=0, attempt=0):
    """UE left-handed Z-up. Offset is measured in eighth-turns from the target heading."""
    fx, fy = fwd
    forward, right = dx * fx + dy * fy, -dx * fy + dy * fx
    heading = round(math.atan2(right, forward) / (math.pi / 4))
    keys = ("w", "wd", "d", "sd", "s", "sa", "a", "wa")[(heading + offset) % 8]
    dist = math.hypot(dx, dy)
    duration = .55 if dist > 1200 else .40 if dist > 600 else .28 if dist > 260 else .18
    if dist < 125:
        duration = max(.06, dist / 750)
    if offset:
        duration = min(.65, .36 + .06 * attempt)
    return tuple(keys), duration


@dataclasses.dataclass
class NavWalk:
    target: NavNPC | NavDoor
    normal: tuple[float, float] | None = None
    crossing: bool = False
    distance: float | None = None
    stalls: int = 0
    attempts: int = 0
    diagonal: int = 0
    seq: int = -1
    last_log: float | None = None

    def waypoint(self, player):
        t = self.target
        if isinstance(t, NavNPC):
            return t.pos
        x, y, z = t.pos
        dx, dy = player[0] - x, player[1] - y
        if self.normal is None:
            # Lock the room side for this crossing, including samples just past the plane.
            yaw = math.radians(t.yaw)
            nx, ny = math.cos(yaw), math.sin(yaw)
            self.normal = (nx, ny) if dx * nx + dy * ny >= 0 else (-nx, -ny)
        nx, ny = self.normal
        lateral = abs(dx * ny - dy * nx)
        width = min(t.ext_x or 60, t.ext_y or 60)
        aligned = lateral <= max(12, min(32, width * .45))
        depth = dx * nx + dy * ny
        if self.crossing and lateral > width and depth > 0:
            self.crossing = False
            self.distance = None
        if not self.crossing and aligned and depth < 200:
            self.crossing = True
            self.distance = None
        if not self.crossing:
            return x + nx * 145, y + ny * 145, z
        if depth > 40:
            return t.pos
        beyond = max(135, 70 - depth)
        return x - nx * beyond, y - ny * beyond, z

    def burst(self, nav):
        point = self.waypoint(nav.player)
        distance = math.dist(nav.player, point)
        dx, dy = point[0] - nav.player[0], point[1] - nav.player[1]
        offset = self.diagonal
        if offset:
            self.diagonal = 0
            self.attempts += 1
        elif self.distance is not None and distance >= self.distance - 15:
            self.stalls += 1
            if self.stalls >= 2:
                self.diagonal = 1 if self.attempts % 2 == 0 else -1
                offset = 2 * self.diagonal
                self.stalls = 0
        else:
            self.stalls = 0
        self.distance, self.seq = distance, nav.seq
        keys, duration = nav_walk_action(nav.fwd, dx, dy, offset, self.attempts)
        if self.crossing and not offset:
            # A full burst at a 22-degree heading error can graze a 60 cm jamb.
            duration = min(.12, duration)
        return keys, duration


class _RetryHover(Exception):
    """Re-read the menu before attempting another background click."""


def _door_sill(frame):
    """Find a single wide blue threshold with a dark opening directly above it."""
    image = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(image.astype(np.int16))
    mask = ((b > 140) & (b - r >= 34) & (b - g >= 23) & (g > 82) & (g - r < 36) & (g - r > -12)).astype(np.uint8)
    mask[:115] = mask[310:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((4, 7), np.uint8))
    centers = []
    for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]:
        if not (34 <= w <= 124 and 1.8 * h < w < 5.5 * h and y > 135 and area > .32 * w * h):
            continue
        mid = x + w // 2
        core = image[y - round(.88 * w):y - 4, mid - w // 3:mid + w // 3]
        if .105 < mid / 640 < .895 and core[:, :, 2].mean() < 72 and core[:, :, 0].mean() < 95:
            centers.append(mid / 640)
    return centers[0] if len(centers) == 1 else None


def _opening_side(frame):
    """When blocked, look for the blue light spilling out below a door leaf."""
    small = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(small[214:306].astype(np.int16))
    glow = ((b > 93) & (b - r >= 32) & (b - g >= 24) & (g > 60) & (g - r < 39) & (g - r > -16)).astype(np.uint8)
    glow = cv2.morphologyEx(glow, cv2.MORPH_CLOSE, np.ones((7, 5), np.uint8))
    sides = set()
    for x, y, w, h, area in cv2.connectedComponentsWithStats(glow)[2][1:]:
        if 145 <= area <= 3900 and 9 <= w <= 92 and 9 <= h and area > .24 * w * h:
            mid = x + w / 2
            if 53 < mid < 195:
                sides.add("a")
            if 298 < mid < 485:
                sides.add("d")
    return next(iter(sides)) if len(sides) == 1 else None


def _view_thumb(frame: np.ndarray) -> np.ndarray:
    """Small grey copy of the view above the character and right of the left HUD (walls, ceiling), to tell a walk
    that went nowhere."""
    h, w = frame.shape[:2]
    band = cv2.cvtColor(frame[int(h * 0.04):int(h * 0.30), int(w * 0.25):], cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(cv2.resize(band, (96, 28), interpolation=cv2.INTER_AREA), (3, 3), 0)


def _card_sig(obs: HilbertObservation) -> tuple:
    """Which card set is on screen: the screen title and each card's quality and level."""
    return next((k for k in CARD_KEYWORDS if k in obs.ocr), ""), tuple((c.slot, c.tier, c.level) for c in obs.cards)


def _door_tol(door: DoorTarget) -> float:
    return DOOR_TOL_CLOSE if door.ny < DOOR_CLOSE_Y else DOOR_TOL


def _notify_toast(title: str, message: str) -> None:
    script = BASE / "app/src/main/notify_toast.ps1"
    if not script.is_file():
        return
    ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    try:
        subprocess.Popen(
            [
                ps, "-STA", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
                "-File", str(script), "-Title", title, "-Message", message, "-DurationMs", "5500",
            ],
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
    except OSError:
        pass


class HilbertRunner:
    """Full-run Hilbert's Hotel state machine built on top of Casual Mode Combat Assist."""

    def __init__(
        self,
        *,
        avoid_elite: bool = True,
        auto_checkout: bool = True,
        allow_background_combat: bool = True,
        auto_shop: bool = True,
        spend_vitality: bool = False,
        dry_run: bool = False,
        no_game: bool = False,
        start_enabled: bool = True,
        max_steps: int = 0,
        stop_file: Path | None = None,
        live_dir: Path = LIVE_DIR,
    ) -> None:
        self.avoid_elite = avoid_elite
        self.auto_checkout = auto_checkout
        self.allow_background_combat = allow_background_combat
        self.auto_shop = auto_shop
        self.spend_vitality = spend_vitality
        self.dry_run = dry_run
        self.no_game = no_game
        self.max_steps = max_steps
        self.stop_file = stop_file
        self.live_dir = Path(live_dir)
        self.snaps_dir = self.live_dir / "snaps"
        self.status_file = self.live_dir / "status.json"

        self.vision = HilbertVision(use_ocr=not no_game)
        cv2.setNumThreads(2)
        self.prompt_det = PromptDetector()
        self.keys = KeyEdge((VK_F10, VK_INSERT))
        self._win_cap = capture.WindowRoiCapture()

        self.lmb_mode: str | None = None
        self._bg_hwnd = 0
        self._bg_xy = (0, 0)
        self._w_held = False

        self.phase = "starting"
        self.detail = ""
        self.rooms_cleared = 0
        self.parries = 0
        self.dodges = 0
        self.cards_picked = 0
        self.last_status_write = 0.0

        # Navigation tracking
        self._in_battle = False
        self._battle_started_at = 0.0
        self._door_searches = 0
        self._hourglass_steps = 0
        self._last_battle_seen = 0.0
        self._last_state = ""
        self._battle_intro_until = 0.
        self._unknown_since = 0.0
        self._unknown_logged = 0.0
        self._unknown_snapped = 0.0
        self._unknown_escs = 0
        self._last_esc = 0.0
        self._card_tries = 0
        self._card_pending = False
        self._shop_tries = 0
        self._shop_visit: dict | None = None  # per Store visit: see _shop_step
        self._shop_done = False  # this room's shop was visited: no F on its "Purchase" prompt until a new room
        self._shop_prompts = 0
        self._approach_kind = None
        self._check_shop_until = 0.
        self._reset_clerk()
        self.items_bought = 0
        self._sill_used = False
        self._opening_hint = None
        self._door_seen_at = 0.0
        self._door_turn_pending = False
        self._door_lost_turns = 0
        self._door_aligned = False
        self._strafe = "d"
        self._recapture_at = 0.0
        self._active_prompt: str | None = None
        self._prompt_fired_at = 0.0
        self._prompt_absent_since = 0.0
        self._last_progress = ""   # exploration HUD "N/M"; a new value is a new room
        self.vouchers: int | None = None
        self._bg_input = 0         # game hwnd while a background step runs: inputs go by PostMessageW
        self._bg_center = (0, 0)   # its client centre in screen coordinates (WM_MOUSEWHEEL)
        self._bg_sig: tuple | None = None
        self._bg_stalls = 0
        self._bg_sends = 0         # PostMessageW actions sent; a tick that sent none is no stall
        self._bg_acted = False
        self._black_frames = 0
        self._bg_hud = ()
        self._stop_reason = None
        self._nav: HilbertNav | None = None
        self._nav_room = None
        self._nav_missing_since = None
        self._nav_walk: NavWalk | None = None
        self._nav_search_since: dict[str, float] = {}
        self._prompt_seq = -1
        self._exit_clicked_ns = None
        self._exit_frames = 0
        self._cleared = ""         # "Progress N/M" of a room that showed "Select a room door to enter." ("?": unread)
        self._card_waited = False
        self._thumb: np.ndarray | None = None      # view above the character, this tick
        self._walk_from: np.ndarray | None = None  # ... when the last walk burst started
        self._turn_sign = 1
        self._turn_from: np.ndarray | None = None  # view before the last look-around turn
        self._turn_dead = False                    # ... which changed nothing: the game may not have the mouse
        self._turn_snapped = 0.0
        self._door_seen_y = 1.0
        self._hinge_retries = 0
        self._recheck_door = False
        self._door_shown = False
        # Card picks: Confirm sent, the screen closing (see the card_select branch).
        self._card_closing_until = 0.0
        self._card_confirmed_at = 0.0
        self._capture_at = 0.0
        self._next_diagnostic = 0.0
        self._pending_clear = None
        self._enemy_count = None
        self._boss_hp = None
        self._enemy_check = self._enemy_changed = 0.
        self._enemy_warned = False
        self._card_hidden = False
        self._picked_sig: tuple = ()
        self._dismiss_since = 0.0
        self._dismiss_clicked = 0.0
        # Check-In Incentives (last room): one claim per run at most.
        self._redeem_done = False
        self._redeem_empty_ticks = 0
        self._redeem_step = ""       # "2x" / "1x": the last Claim clicked
        self._redeem_clicks = 0
        self._redeem_clicked_at = 0.0
        self._redeem_topup = False   # the last Claim opened the Vitality top-up (not enough Vitality)
        self._redeem_search_since = None
        self._near_checkout_until = 0.
        self._reset_final_marker()
        self._reset_event_marker()

    def _release_all(self) -> None:
        if self._w_held:
            self._w_held = False
            if not self.dry_run:
                try:
                    inputs.key_up("w")
                except OSError:
                    pass
        if self.lmb_mode is not None:
            mode = self.lmb_mode
            self.lmb_mode = None
            if not self.dry_run:
                try:
                    if mode == "fg":
                        inputs.mouse_up("left")
                    elif mode == "bg" and self._bg_hwnd and window.is_valid(self._bg_hwnd):
                        inputs.post_mouse_up(self._bg_hwnd, "left", *self._bg_xy)
                except OSError:
                    pass

    def _hold_lmb(self, mode: str, hwnd: int, cx: int, cy: int) -> None:
        if self.lmb_mode == mode:
            return
        if self.lmb_mode is not None:
            self._release_all()
        if not self.dry_run:
            if mode == "fg":
                inputs.mouse_down("left")
            elif mode == "bg":
                self._bg_hwnd = hwnd
                self._bg_xy = (cx, cy)
                inputs.post_activate(hwnd)
                time.sleep(0.01)
                inputs.post_mouse_down(hwnd, "left", cx, cy)
        self.lmb_mode = mode

    def resume_current(self) -> bool:
        """Restore counters only after a clean stop. Never replay inputs or restore spending preferences."""
        try:
            saved = json.loads(self.status_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if not isinstance(saved, dict) or saved.get("phase") != "stopped" or saved.get("resumable") is not True:
            return False
        fields = {"roomsCleared": "rooms_cleared", "parries": "parries", "dodges": "dodges",
                  "itemsBought": "items_bought", "cardsPicked": "cards_picked"}
        progress, vouchers = saved.get("progress"), saved.get("vouchers")
        if not isinstance(progress, str) or (progress and not re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}", progress)):
            return False
        if vouchers is not None and (type(vouchers) is not int or vouchers < 0):
            return False
        if any(type(saved.get(key)) is not int or saved[key] < 0 for key in fields):
            return False
        if not isinstance(saved.get("shopDone"), bool) or not isinstance(saved.get("claimAttempted"), bool):
            return False
        for key, attr in fields.items():
            setattr(self, attr, saved[key])
        self._last_progress, self.vouchers = progress, vouchers
        self._shop_done = saved["shopDone"]
        # A previous click may have succeeded even if the reward screen was never observed.
        self._redeem_done = saved["claimAttempted"]
        return True

    def _write_status(self, phase: str, detail: str = "", *, force: bool = False, resumable: bool = False) -> None:
        self.phase = phase
        if detail:
            self.detail = detail
        now = time.monotonic()
        if not force and now - self.last_status_write < 0.5:
            return
        self.last_status_write = now
        self.live_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "phase": self.phase,
            "detail": self.detail,
            "roomsCleared": self.rooms_cleared,
            "parries": self.parries,
            "dodges": self.dodges,
            "cardsPicked": self.cards_picked,
            "itemsBought": self.items_bought,
            "vouchers": self.vouchers,
            "progress": self._last_progress,
            "avoidElite": self.avoid_elite,
            "autoCheckout": self.auto_checkout,
            "autoShop": self.auto_shop,
            "spendVitality": self.spend_vitality,
            "claimAttempted": self._redeem_done or bool(self._redeem_step),
            "updatedAt": time.strftime("%H:%M:%S"),
        }
        if phase == "stopped" and resumable:
            payload.update(resumable=True, shopDone=self._shop_done)
        if phase in ("fighting", "fighting_bg"):
            payload.update(enemies=self._enemy_count, bossHealth=self._boss_hp, stalled=self._enemy_warned)
        tmp = self.status_file.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.status_file)
        except OSError:
            pass

    def _save_snap(self, tag: str, img: np.ndarray, obs: HilbertObservation | None = None) -> None:
        """Save a 1280-wide JPEG plus the OCR boxes next to it; keeps the newest 30 snapshots."""
        try:
            self.snaps_dir.mkdir(parents=True, exist_ok=True)
            out = self.snaps_dir / f"{time.strftime('%H%M%S')}_{tag}.jpg"
            h, w = img.shape[:2]
            if w > 1280:
                img = cv2.resize(img, (1280, int(round(h * 1280 / w))), interpolation=cv2.INTER_AREA)
            cv2.imwrite(str(out), img, [cv2.IMWRITE_JPEG_QUALITY, 82])
            if obs is not None:
                lines = [f"state={obs.state} menu={obs.menu} detail={obs.detail}"]
                lines += [f"{b.cx:.3f},{b.cy:.3f} {b.score:.2f} {b.text}" for b in obs.boxes]
                out.with_suffix(".txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
            for old in sorted(self.snaps_dir.glob("*.jpg"), key=lambda p: p.stat().st_mtime)[:-30]:
                old.unlink(missing_ok=True)
                old.with_suffix(".txt").unlink(missing_ok=True)
            logging.info("snapshot %s", out.name)
        except OSError:
            pass

    def _battle_detail(self, obs, frame, now):
        """Progress reporting only. A slow wave is not evidence that combat ended."""
        if self._last_state != "battle":
            self._enemy_count = None
            self._enemy_check = 0.
            self._boss_hp = None
            self._enemy_warned = False
        if now >= self._enemy_check and not obs.detail.startswith("Battle animation"):
            self._enemy_check = now + 3.
            count = self.vision.battle_count(frame)
            if count is None and self._last_progress == "12/12":
                self._boss_hp = self.vision.boss_health(frame)
            if count is not None:
                self._boss_hp = None
                if count != self._enemy_count:
                    self._enemy_count = count
                    self._enemy_changed = now
                    self._enemy_warned = False
                    logging.info("combat objective: %d/%d", *count)
                elif count[0] < count[1] and now - self._enemy_changed >= 45 and not self._enemy_warned:
                    logging.info("combat objective unchanged for 45s: %d/%d", *count)
                    self._enemy_warned = True

    def _diagnostic_tick(self, obs: HilbertObservation, now: float) -> None:
        if now < self._next_diagnostic:
            return
        self._next_diagnostic = now + 2.8
        if not (self.live_dir / "watch-now").is_file():
            return
        target = obs.door or obs.beacon
        position = f"{target.kind}@{target.nx:.2f},{target.ny:.2f}" if target else "-"
        elapsed = now - self._capture_at if self._capture_at else 0.0
        logging.info("tick state=%s room=%s target=%s recognition=%.3fs", obs.state,
                     obs.progress or self._last_progress or "-", position, elapsed)

    def _note_state(self, obs: HilbertObservation, frame: np.ndarray) -> None:
        """Log state changes with their OCR text; snapshot key screens and long unknown stretches."""
        now = time.monotonic()
        if obs.door is not None:
            self._sill_used = False
        elif (obs.state == "select_door" and obs.objective == "door" and obs.progress == self._last_progress
              and self._approach_kind and not self._sill_used and self._door_seen_y < .29
              and now - self._door_seen_at < 5.0 and not self._shop_done and self._door_searches <= 1):
            x = _door_sill(frame)
            if x is not None and (.20 < x < .68 or self._door_searches == 1):
                self._sill_used = True
                obs.door = DoorTarget(self._approach_kind, x, .139, .80, 0)
                obs.detail = "Following visible door threshold"
                logging.info("door label occluded, visible threshold x=%.3f", x)
        self._opening_hint = (_opening_side(frame) if obs.state == "select_door" and self._door_aligned
                              and not obs.door and self._door_seen_y < DOOR_HIGH_Y else None)
        if obs.state == "battle":
            self._battle_detail(obs, frame, now)
        self._diagnostic_tick(obs, now)
        if obs.state != self._last_state:
            self._redeem_empty_ticks = 0
            if self._capture_at:
                logging.info("recognition %s %.3fs", obs.state, now - self._capture_at)
            logging.info("state %s -> %s (%s) | %s", self._last_state or "-", obs.state, obs.detail, obs.ocr[:240])
            if obs.state in SNAP_STATES:
                self._save_snap(obs.state, frame, obs)
            self._last_state = obs.state
            self._unknown_since = now if obs.state in ("unknown", "select_door") else 0.0
            self._unknown_logged = self._unknown_snapped = 0.0
            self._unknown_escs = 0
        if obs.state == "select_door" and (obs.door is not None) != self._door_shown:
            self._door_shown = obs.door is not None
            if obs.door:
                logging.info("door seen: kind=%s nx=%.2f ny=%.2f", obs.door.kind, obs.door.nx, obs.door.ny)
            else:
                logging.info("door lost")
            self._unknown_since, self._unknown_logged, self._unknown_snapped = now, 0.0, 0.0
        elif obs.state != "select_door":
            self._door_shown = False
        self._check_turn(obs, frame)
        # Long stretches with nothing to do: an unknown screen, or a door search that finds no door.
        searching = obs.state == "select_door" and obs.door is None
        if obs.state != "unknown" and not searching:
            return
        stuck = now - self._unknown_since
        first_log, first_snap = (5.0, 20.0) if searching else (UNKNOWN_SNAP_S, UNKNOWN_SNAP_S)
        if stuck >= first_snap and now - self._unknown_snapped >= 20.0:
            self._unknown_snapped = now
            self._save_snap(obs.state, frame, obs)
        if stuck >= first_log and now - self._unknown_logged >= 5.0:
            self._unknown_logged = now
            logging.info("stuck in %s %.0fs (menu=%s%s) | %s", obs.state, stuck, obs.menu, ", no door" if searching else "",
                         obs.ocr[:240])

    def _check_turn(self, obs: HilbertObservation, frame: np.ndarray) -> None:
        """A look-around turn that left the view unchanged: the mouse did not reach the game's camera (cursor not
        captured, even when GetCursorInfo says hidden). _scan_room then clicks the view to give it back."""
        before, self._turn_from = self._turn_from, None
        if (before is None or self._thumb is None or before.shape != self._thumb.shape or obs.menu
                or obs.state not in ("select_door", "find_target", "unknown")):
            return
        diff = float(cv2.absdiff(before, self._thumb).mean())
        if diff >= WALK_STILL_DIFF:
            return
        self._turn_dead = True
        logging.info("turn had no effect (view changed by %.1f): the game may not have the mouse", diff)
        now = time.monotonic()
        if now - self._turn_snapped >= 20.0:
            self._turn_snapped = now
            self._save_snap("turn_dead", frame, obs)

    def _battle_hysteresis(self, obs: HilbertObservation) -> HilbertObservation:
        """Keep fighting through short OCR dropouts; end the battle only on a real screen or a long gap."""
        now = time.monotonic()
        if obs.state == "battle":
            self._pending_clear = None
            self._check_shop_until = 0.
            self._approach_kind = None
            self._hinge_retries = 0
            self._recheck_door = False
            self._battle_intro_until = 0.
            self._last_battle_seen = now
            return obs
        if now < self._battle_intro_until and not obs.menu and obs.state in (
                "unknown", "select_door", "approach_hourglass", "start_prompt", "find_target"):
            return HilbertObservation("unknown", "Waiting for battle intro")
        # Finishers hide the timer and HUD for several seconds. Do not steer toward
        # effects during that gap. A real prompt, objective or panel still wins immediately.
        grace = BATTLE_GRACE_S if obs.progress else 7.0
        if (self._in_battle and obs.state in ("unknown", "approach_hourglass")
                and not obs.menu and not obs.objective and now - self._last_battle_seen < grace):
            return HilbertObservation("battle", "Battle animation, waiting for HUD", ocr=obs.ocr, boxes=obs.boxes)
        if self._in_battle:
            self._release_all()
            self._in_battle = False
            fought = self._last_battle_seen - self._battle_started_at
            if fought >= MIN_BATTLE_S:
                self._pending_clear = (fought, now)
        # A black transition or cutscene is not proof of a clear. Conversely, rooms
        # that open in combat still show the previous HUD counter until after rewards.
        if self._pending_clear:
            duration, ended = self._pending_clear
            if now - ended > 18 or obs.state in ("entrance", "start_prompt"):
                self._pending_clear = None
            elif (obs.state in ("card_select", "settlement") or obs.objective == "door"
                  or (obs.state == "find_target" and obs.final_room)):
                self._pending_clear = None
                self.rooms_cleared += 1
                logging.info("room cleared after %.0fs (total=%d, next=%s)", duration, self.rooms_cleared, obs.state)
        return obs

    def _keep_going(self) -> bool:
        # F10 is edge-triggered. Retain a stop observed inside a hover or key hold.
        if self.stop_file and self.stop_file.exists():
            self._stop_reason = "stop-file"
        elif VK_F10 in self.keys.poll():
            self._stop_reason = "hotkey-f10"
        return self._stop_reason is None

    def _press(self, key: str) -> None:
        if self.dry_run:
            return
        if self._bg_input:
            self._bg_sends += 1
            inputs.post_activate(self._bg_input)
            inputs.post_key_tap(self._bg_input, key, hold=random.uniform(.049, .071))
        else:
            inputs.tap(key, hold=random.uniform(.049, .071))

    def _click_norm(self, rect: tuple[int, int, int, int], nx: float, ny: float, *, spending=False) -> None:
        x, y, w, h = rect
        if self.dry_run:
            return
        if self._bg_input:
            lx, ly = int(round(w * nx)), int(round(h * ny))
            if not inputs.post_hover_click(
                self._bg_input, lx, ly, client_origin=(x, y), wait_buttons_s=.12,
                keep_going=self._keep_going, raise_on_uncertain=spending,
            ):
                raise _RetryHover(inputs.last_hover_abort())
            self._bg_sends += 1
        else:
            inputs.click(x + int(round(w * nx)), y + int(round(h * ny)), restore_cursor=False, glide_to=True)

    def _wheel(self, notches: int) -> None:
        """Wheel without moving the cursor (in the world a cursor move turns the camera)."""
        if not self.dry_run and notches:
            if self._bg_input:
                self._bg_sends += 1
                inputs.post_mouse_wheel(self._bg_input, notches, *self._bg_center)
            else:
                inputs.wheel(notches)
            time.sleep(random.uniform(.10, .14))

    def _walk_burst(self, duration: float, key: str = "w") -> None:
        if self.dry_run:
            return
        if self._bg_input:  # unfocused: the key goes to the game window only
            self._bg_sends += 1
            inputs.post_keys_hold(self._bg_input, (key,), duration, keep_going=self._keep_going)
            return
        self._walk_from = self._thumb
        if key == "w":
            self._w_held = True
        inputs.key_down(key)
        time.sleep(duration)
        inputs.key_up(key)
        if key == "w":
            self._w_held = False

    def _turn(self, views: float) -> int:
        """Turn the camera by `views` view widths (> 0: right) in small relative mouse steps; returns the counts.
        Never while unfocused: raw mouse input would go to the user's app."""
        counts = int(round(views * TURN_COUNTS_PER_VIEW))
        if self.dry_run or self._bg_input or not counts:
            return counts
        step = TURN_CHUNK if counts > 0 else -TURN_CHUNK
        n = abs(counts) // TURN_CHUNK
        for _ in range(n):
            inputs.move_rel(step, 0)
            time.sleep(random.uniform(.006, .009))
        if counts - step * n:
            inputs.move_rel(counts - step * n, 0)
        time.sleep(random.uniform(.052, .075))  # let the view settle before the next capture
        return counts

    def _steer_x(self, target_nx: float, tol: float = BEACON_TOL) -> bool:
        """Turn the camera toward target_nx (0..1). Returns True when centred within +-tol."""
        err = target_nx - 0.50
        if abs(err) <= tol:
            return True
        if not self._bg_input:
            self._turn(err * STEER_GAIN)
        return False

    def _blocked(self) -> bool:
        """The last walk burst left the view above the character unchanged: something is in the way (a pillar or
        a rope, 185830 snapshot). The character runs in place, so that part of the screen is not looked at."""
        before, self._walk_from = self._walk_from, None
        if before is None or self._thumb is None or before.shape != self._thumb.shape:
            return False
        diff = float(cv2.absdiff(before, self._thumb).mean())
        if diff < 6.0:
            logging.info("walk changed the view by %.1f%s", diff, " - blocked" if diff < WALK_STILL_DIFF else "")
        return diff < WALK_STILL_DIFF

    def _turn_away(self) -> None:
        """Blocked while searching: turn about 110 degrees (sides alternate) and walk off the wall."""
        self._turn_sign = -self._turn_sign
        logging.info("blocked: turning %s and walking on", "right" if self._turn_sign > 0 else "left")
        self._turn(TURN_AWAY * self._turn_sign)
        self._walk_burst(0.6, "w")
        self._walk_from = None  # the view changed with the turn: the next tick cannot tell a block
        self._door_searches = 0

    def _run_battle_slice(self, hwnd: int, rect: tuple[int, int, int, int], duration_s: float = 1.15) -> bool:
        """Run high-frequency Casual Mode combat (LMB hold + 1.6 ms Parry/Dodge) for `duration_s`.

        Returns False if F10 / stop_file / menu-cursor interrupted early.
        """
        x, y, w, h = rect
        cx, cy = w // 2, h // 2
        if not self._in_battle:
            self._in_battle = True
            self._battle_started_at = time.monotonic()
            self._active_prompt = None
            logging.info("entering battle room (Casual Mode auto-combat)")
            if not self.dry_run:
                if window.is_foreground(hwnd):
                    inputs.mouse_tap("middle", hold=0.055)
                    time.sleep(0.04)
                elif self.allow_background_combat:
                    inputs.post_activate(hwnd)
                    inputs.post_mouse_tap(hwnd, "middle", cx, cy, hold=0.055)
                    time.sleep(0.04)

        # The cursor can already show in the world (focus came back without the mouse, 19:04:45): only a cursor that
        # appears during the slice means a menu opened.
        shown = window.is_foreground(hwnd) and is_cursor_visible()
        next_nav_check = time.monotonic() + .10
        deadline = time.monotonic() + duration_s
        while time.monotonic() < deadline:
            if self.stop_file and self.stop_file.exists():
                return False
            if VK_F10 in self.keys.poll():
                return False
            if window.is_minimized(hwnd):
                self._release_all()
                return True
            if self._nav and self._nav.in_battle and time.monotonic() >= next_nav_check:
                fresh = read_nav()
                if fresh and (fresh.loading or not fresh.in_battle or fresh.step != self._nav.step):
                    self._release_all()
                    return True
                next_nav_check = time.monotonic() + .10

            fg = window.is_foreground(hwnd)
            now_shown = fg and is_cursor_visible()
            if now_shown and not shown:
                # Menu / card pick / settlement just opened! Exit battle slice immediately!
                self._release_all()
                return True
            shown = now_shown
            if not fg and not self.allow_background_combat:
                self._release_all()
                return True

            mode = "fg" if fg else "bg"
            if self.lmb_mode != mode:
                self._hold_lmb(mode, hwnd, cx, cy)

            t0 = time.monotonic()
            if mode == "fg":
                rx, ry, rw, rh = roi_rect(rect)
                roi = capture.capture_screen_bgr(rx, ry, rw, rh)
            else:
                rx, ry, rw, rh = roi_rect_local(w, h)
                roi = self._win_cap.capture_roi_bgr(hwnd, w, h, rx, ry, rw, rh)
            if roi is None:
                time.sleep(0.02)
                continue

            action, scores = self.prompt_det.detect(roi, h)
            now = time.monotonic()
            if self._active_prompt is not None:
                if action is None:
                    if self._prompt_absent_since == 0.0:
                        self._prompt_absent_since = now
                    elif now - self._prompt_absent_since >= 0.12:
                        self._active_prompt = None
                else:
                    self._prompt_absent_since = 0.0
                    if now - self._prompt_fired_at >= 0.55:
                        self._active_prompt = None

            if action is not None and self._active_prompt is None:
                self._release_all()
                if not self.dry_run:
                    time.sleep(0.016)
                    hold = random.uniform(0.052, 0.072)
                    if mode == "fg":
                        if action == "parry":
                            inputs.mouse_tap("right", hold=hold)
                        else:
                            inputs.tap("lshift", hold=hold)
                    else:
                        inputs.post_activate(hwnd)
                        if action == "parry":
                            inputs.post_mouse_tap(hwnd, "right", cx, cy, hold=hold)
                        else:
                            inputs.post_key_tap(hwnd, "lshift", hold=hold)
                    time.sleep(0.025)
                    self._hold_lmb(mode, hwnd, cx, cy)
                if action == "parry":
                    self.parries += 1
                else:
                    self.dodges += 1
                self._active_prompt = action
                self._prompt_fired_at = now
                self._prompt_absent_since = 0.0
                logging.info("HILBERT %s #%d [%s] %s", action.upper(), self.parries if action == "parry" else self.dodges, mode, scores)
                self._write_status("fighting_bg" if mode == "bg" else "fighting", f"{action} landed", force=True)

            elapsed = time.monotonic() - t0
            sleep_s = (0.016 if mode == "fg" else 0.025) - elapsed
            if sleep_s > 0.002:
                time.sleep(sleep_s)
        return True

    def _reset_clerk(self):
        self._shop_sweep = self._shop_turns = self._clerk_steps = 0
        self._clerk_seen_at, self._clerk_seen_y = 0., 1.
        self._clerk_aligned = False

    def _reset_final_marker(self) -> None:
        self._final_seen_at = 0.
        self._final_marker_kind = ""
        self._final_lost_steps = 0

    def _reset_event_marker(self) -> None:
        self._event_seen_at = 0.
        self._event_lost_steps = 0

    def _observe(self, obs: HilbertObservation) -> HilbertObservation:
        # Read after OCR, which can outlast several export heartbeats.
        if self._exit_clicked_ns is not None:
            # While confirming Exit, a stray HUD read must not restart movement or combat.
            self._nav = None
            if not self.no_game and read_nav(reset_after_ns=self._exit_clicked_ns) == "none":
                return HilbertObservation("exited", menu=True)
            return obs if obs.state == "settlement" else HilbertObservation("exiting", menu=True)
        nav = self._nav = None if self.no_game else read_nav()
        if nav is not None:
            self._nav_missing_since = None
            room = nav.step, nav.event_id
            if room != self._nav_room and not nav.loading:
                if self._nav_room is not None:
                    self._shop_done, self._shop_prompts, self._shop_visit = False, 0, None
                    self._redeem_search_since = None
                    self._cleared = ""
                    self._battle_intro_until = 0.
                    self._door_aligned = False
                    self.vision._route = self.vision._track = None
                self._nav_room, self._nav_walk, self._prompt_seq = room, None, -1
                self._nav_search_since.clear()
            if nav.loading and (not obs.menu or nav.in_transmit):
                self._release_all()
                self._in_battle = False
                self._nav_walk = None
                return HilbertObservation("loading", "Waiting for the next room")
            if nav.in_battle and (not obs.menu or (obs.state == "unknown" and not obs.wait_for_read)):
                if obs.state != "battle":
                    obs = dataclasses.replace(obs, state="battle", menu=False, detail="Battle in progress")
            if obs.menu or obs.state == "battle":
                self._nav_walk = None
            if obs.state == "battle":
                self._nav_search_since.clear()
        else:
            self._nav_walk = None
        return self._door_lock(self._battle_hysteresis(obs))

    def _walk_hud(self, corner):
        small = cv2.resize(corner, (224, 224), interpolation=cv2.INTER_AREA)
        return self.vision._door_hud(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))

    def _hud_still_visible(self, hwnd, w, h):
        """A modal can hide the progress HUD without changing the exported interaction list."""
        corner = self._win_cap.capture_roi_bgr(hwnd, w, h, 0, 0, round(w * 224 / 1280), round(h * 224 / 720))
        if corner is None or not corner.any():
            return False
        anchors = [(a, b) for a, b in zip(self._bg_hud, self._walk_hud(corner)) if a.std() >= 8]
        return not anchors or any(
            b[5:-5, 5:-5].std() >= 4 and cv2.matchTemplate(a, b[5:-5, 5:-5], cv2.TM_CCOEFF_NORMED).max() > .45
            for a, b in anchors)

    def _nav_step(self, nav: HilbertNav, obs: HilbertObservation, hwnd: int, rect) -> None:
        self._release_all()
        now = time.monotonic()
        if (obs.menu or obs.wait_for_read or now < self._battle_intro_until
                or nav.loading or nav.in_battle or nav.in_fight_state):
            self._write_status("waiting", "Waiting for the room or interaction to update")
            time.sleep(.12)
            return
        final = obs.final_room or any(n.npc_type == 6 and n.has_appearance for n in nav.npcs)
        if self._redeem_pending and final:
            if self._redeem_search_since is None:
                self._redeem_search_since = now
            elif now - self._redeem_search_since >= REDEEM_SEARCH_S:
                self._redeem_done = True
                self._nav_walk = None
                logging.info("Check-In Incentives unreachable after %.0fs: going to Check Out", REDEEM_SEARCH_S)
        target = nav_target(nav, avoid_elite=self.avoid_elite, shop=self._shop_prompt,
                            checkout=self.auto_checkout, redeem=self._redeem_pending,
                            cleared=bool(self._cleared) or obs.objective == "door")
        # Keep the deadline across changing positions, prompt stacks and re-created NavWalk instances.
        if self._redeem_pending and final and not (isinstance(target, NavNPC) and target.npc_type == 1):
            self._write_status("waiting", "Looking for Check-In Incentives")
            time.sleep(.12)
            return
        goal = (NPC_LABELS[target.npc_type] if isinstance(target, NavNPC) else
                "door" if isinstance(target, NavDoor) else "room interaction")
        if goal != "incentives" and now - self._nav_search_since.setdefault(goal, now) >= NAV_SEARCH_S:
            self._nav_walk = None
            if goal == "purchase":
                self._shop_done = True
                logging.info("Shop clerk unreachable after %.0fs: skipping the shop", NAV_SEARCH_S)
            else:
                self._write_status("paused", f"Could not reach {goal}. Continue manually to resume.")
            time.sleep(.25)
            return
        if target is None or nav.seq == self._prompt_seq:
            self._write_status("waiting", "Waiting for the room or interaction to update")
            time.sleep(.12)
            return
        if isinstance(target, NavNPC):
            label = NPC_LABELS[target.npc_type]
            rows, selected = nav.row_interact_ids, nav.selected_interact_id
            interact = target.interact_id
            simple_prompt = target.npc_type in (*BATTLE_NPCS, 3, 6)
            sole_row = simple_prompt and rows == (interact,)
            if interact in rows and selected != interact and not sole_row:
                # A single wheel notch, then verify the new selection on a later heartbeat.
                self._prompt_seq = nav.seq
                current = rows.index(selected) if selected else 0
                self._wheel(1 if rows.index(interact) <= current else -1)
                time.sleep(.12)
                return
            # OCR covers a late U row, but never overrides a conflicting selection,
            # a stack, or the required positive identification of the shop clerk.
            ocr = (not rows and simple_prompt
                   and obs.state == "start_prompt" and obs.interact_label == label and obs.prompt_count <= 1)
            if (interact and selected == interact and interact in rows) or sole_row or ocr:
                self._prompt_seq, self._nav_walk = nav.seq, None
                self._write_status("starting_room", f"Pressing F ({label})", force=True)
                self._press("f")
                if label == "purchase":
                    self._shop_prompts += 1
                if label == "start battle":
                    self._battle_intro_until = time.monotonic() + 3.25
                time.sleep(.65)
                return
        else:
            label = DOOR_KINDS.get(target.event_type, "room") + " door"

        if self._nav_walk is None or self._nav_walk.target != target:
            self._nav_walk = NavWalk(target)
        walk = self._nav_walk
        if nav.seq == walk.seq:
            time.sleep(.08)
            return
        keys, duration = walk.burst(nav)
        if walk.last_log is None or now - walk.last_log >= 4 or walk.stalls or walk.diagonal:
            walk.last_log = now
            ident = f"D {target.npc_id}" if isinstance(target, NavDoor) else f"N {target.instance_id}"
            motion = "sidestep" if walk.diagonal else "stall" if walk.stalls else "walk"
            logging.info("nav %s target=%s (%s) distance=%.0fcm keys=%s duration=%.2fs player=(%.0f,%.0f,%.0f)",
                         motion, ident, label, walk.distance, "".join(keys), duration, *nav.player)
        self._write_status("navigating", f"Approaching {label} ({walk.distance:.0f} cm)")

        next_hud_check = time.monotonic() + .08

        def continuing():
            nonlocal next_hud_check
            if not self._keep_going() or window.is_minimized(hwnd):
                return False
            if not self._bg_input and (not window.is_foreground(hwnd) or (not cursor and is_cursor_visible())):
                return False
            if self._bg_input and time.monotonic() >= next_hud_check:
                if not self._hud_still_visible(hwnd, *rect[2:]):
                    return False
                next_hud_check = time.monotonic() + .08
            fresh = read_nav()
            return (fresh is not None and not fresh.loading and not fresh.in_battle and not fresh.in_fight_state
                    and (fresh.step, fresh.event_id, fresh.status) == (nav.step, nav.event_id, nav.status)
                    and fresh.row_interact_ids == nav.row_interact_ids
                    and fresh.selected_interact_id == nav.selected_interact_id
                    and (target in fresh.doors if isinstance(target, NavDoor) else target in fresh.npcs))

        if not self.dry_run:
            cursor = not self._bg_input and is_cursor_visible()
            if continuing():
                if self._bg_input:
                    inputs.post_keys_hold(hwnd, keys, duration, keep_going=continuing)
                else:
                    inputs.keys_hold(keys, duration, keep_going=continuing)
        time.sleep(.08)

    def _act_on_observation(self, obs: HilbertObservation, hwnd: int, rect: tuple[int, int, int, int]) -> str | None:
        """Execute one non-battle state action. Returns exit reason string if run finished."""
        now = time.monotonic()
        if obs.state != "find_target" or not obs.final_room or self._bg_input:
            self._reset_final_marker()
        if obs.state != "find_target" or obs.final_room or self._bg_input:
            self._reset_event_marker()
        if obs.state not in ("select_door", "approach_hourglass", "find_target"):
            self._walk_from = None  # a walk is judged on the next door-search tick only
        if obs.state != "card_select":
            self._count_card(obs.state)
            self._card_tries, self._card_waited = 0, False
            if obs.state not in ("dismiss", "unknown"):
                self._card_closing_until = 0.0  # the card screen is gone
            elif self._card_closing_until:
                self._card_hidden = True  # it changed: a card screen with Confirm again is a new set
        if obs.state != "dismiss":
            self._dismiss_since = 0.0
        # A Claim click that opened no Vitality top-up and left the popup: the claim went through. One per run.
        if (self._redeem_step and not self._redeem_done and not self._redeem_topup
                and obs.state not in ("redeem_popup", "stamina_topup", "unknown")):
            self._redeem_done = True
            logging.info("Check-In Incentives claimed (%s; next=%s)", self._redeem_step, obs.state)
        if obs.state != "shop":
            self._shop_tries = 0
            if self._shop_visit is not None and obs.state not in ("dismiss", "unknown"):  # buy tips, fades
                self._shop_visit = None
                self._shop_done = True
                self._reset_clerk()
                self._approach_kind = None
                self._door_aligned = False
                self.vision._track = self.vision._route = None
        # A new room: its start prompt / event / card pick, or a new "Progress N/M" (two shop rooms in a row).
        if obs.progress and self._last_progress and "/" in self._last_progress:
            # A faint leading 1 must not turn 12/12 into 2/12.
            if int(obs.progress.split("/")[0]) < int(self._last_progress.split("/")[0]):
                obs.progress = self._last_progress
        if obs.progress and obs.progress != self._last_progress:
            self._reset_final_marker()
            self._reset_event_marker()
            if self._last_progress:
                logging.info("progress %s -> %s: new room", self._last_progress, obs.progress)
                if self._nav is None:
                    self._shop_done, self._shop_prompts = False, 0
                self._reset_clerk()
                self._check_shop_until = 0.
                if self._approach_kind == "shop" and self.auto_shop:
                    self._check_shop_until = now + 32.
                    logging.info("shop room: checking for the clerk before selecting another door")
                self._approach_kind = None
                self._hinge_retries = 0
                self._door_turn_pending = False
                self._door_lost_turns = 0
                self._recheck_door = False
                self._door_aligned = False  # no door momentum into the next room
                self._door_searches = 0
                self._walk_from = None
            self._last_progress = obs.progress
        if self._nav is None and (obs.state in ("card_select", "event") or (
                obs.state == "start_prompt" and obs.interact_label not in ("purchase", "restore hp"))):
            self._shop_done, self._shop_prompts = False, 0

        if obs.state == "settlement" or self._exit_clicked_ns is not None:
            self._release_all()
            if obs.state == "settlement" and self.auto_checkout and not self.dry_run:
                self._exit_frames = 0
                if obs.confirm_pos:
                    logging.info("settlement: clicking Exit at (%.2f, %.2f)", *obs.confirm_pos)
                    started = time.time_ns()
                    self._click_norm(rect, *obs.confirm_pos)  # Exit only
                    if self._bg_input and self._exit_clicked_ns is None:
                        self._exit_clicked_ns = started
                    time.sleep(1.0)
                elif self._bg_input or self._exit_clicked_ns is not None:
                    time.sleep(.12)
                    return None
                if self._exit_clicked_ns is not None:
                    return None
            elif self._exit_clicked_ns is not None and obs.state != "exited":
                self._exit_frames += 1
                if self._exit_frames < 2:
                    time.sleep(.12)
                    return None
            self._write_status("complete", "Hilbert's Hotel complete", force=True)
            _notify_toast(
                "Silver Palace — Hilbert's Hotel",
                f"Run complete! Rooms cleared: {self.rooms_cleared} · Parries: {self.parries} · Dodges: {self.dodges}.",
            )
            return "run-complete"

        if obs.state == "entrance":
            self._release_all()
            self._write_status("waiting", obs.detail)
            time.sleep(0.5)
            return None

        if obs.state in ("pause_menu", "tally_confirm"):
            self._release_all()
            self._write_status("menu", obs.detail, force=True)
            if now - self._last_esc >= 1.5:
                self._last_esc = now
                logging.info("Esc: closing %s", obs.state)
                self._press("esc")
            time.sleep(0.6)
            return None

        if obs.state == "dismiss":
            # Reward tip, or the Catalyst bonus ("Click anywhere to close." over Btn_Continue, which ignores clicks
            # until its slot animation ends): let it settle, then one click; F does nothing there.
            self._release_all()
            self._write_status("menu", "Closing reward tip")
            if not self._dismiss_since:
                self._dismiss_since = now
            # The Chinese completion hint only appears once the animation has settled.
            ready = now - self._dismiss_since >= DISMISS_SETTLE_S or obs.reward_ready
            if ready and now - self._dismiss_clicked >= 1.5:
                logging.info("dismiss: click to close (%s)", obs.detail)
                self._click_norm(rect, *(obs.click_pos or (0.50, 0.86)))
                self._dismiss_clicked = now
            time.sleep(0.4)
            return None

        if obs.state == "stamina_topup":
            # Opened by a Claim without enough Vitality. It spends items: close it, never confirm.
            self._release_all()
            self._redeem_topup = True
            if self._redeem_step != "2x":
                self._redeem_done = True
            self._write_status("menu", "Not enough Vitality: closing the top-up", force=True)
            if now - self._last_esc >= 1.5:
                self._last_esc = now
                logging.info("Vitality top-up after Claim (%s): Esc, never confirm%s", self._redeem_step or "-",
                             "" if self._redeem_step == "2x" else "; no more claims this run")
                self._press("esc")
            time.sleep(0.6)
            return None

        if obs.state == "redeem_popup":
            self._release_all()
            self._redeem_step_on(obs, rect, now)
            return None

        if obs.state == "card_select":
            self._release_all()
            self._door_searches = self._hourglass_steps = 0
            self._card_step(obs, rect, now)
            return None

        if obs.state == "shop":
            self._reset_clerk()
            self._check_shop_until = 0.
            self._release_all()
            if self.auto_shop and self._shop_step(obs, rect):
                return None
            self._shop_tries += 1
            self._write_status("shop", "Leaving the shop", force=True)
            if self._shop_tries <= 2:
                logging.info("shop: Esc to leave (try %d)", self._shop_tries)
                self._press("esc")  # TryExitSystem closes the shop without a confirm popup
            else:
                logging.info("shop still open: clicking its close button (try %d)", self._shop_tries)
                self._click_norm(rect, *SHOP_CLOSE_XY)
                if self._shop_tries >= 4:
                    self._shop_tries = 0
            time.sleep(1.0)
            return None

        if obs.state == "event":
            self._release_all()
            self._write_status("event", obs.detail, force=True)
            if obs.click_pos:
                self._click_norm(rect, *obs.click_pos)
            elif obs.confirm_pos:
                self._click_norm(rect, *obs.confirm_pos)
            time.sleep(random.uniform(.46, .60))
            return None

        if obs.state == "loading":
            self._write_status("waiting", obs.detail)
            time.sleep(.12)
            return None
        if self._nav is not None:
            self._nav_step(self._nav, obs, hwnd, rect)
            return None

        if obs.state == "start_prompt":
            self._release_all()
            self._hourglass_steps = 0
            if (obs.interact_label in ("incentives", "claim rewards") and not self._redeem_pending):
                return None
            if obs.interact_label == "check out" and not self.auto_checkout:
                self._write_status("waiting", "At Check Out: press F yourself (auto check-out is off)")
                time.sleep(0.5)
                return None
            if obs.interact_label == "purchase":
                self._reset_clerk()
                self._shop_sweep = 1
                self._check_shop_until = max(self._check_shop_until, now + 15.)
                self.vision._track = self.vision._route = None
            self._write_status("starting_room", f"Pressing F ({obs.interact_label})", force=True)
            if obs.interact_label == "incentives" or (obs.final_room and obs.interact_label == "claim rewards"):
                self._write_status("starting_room", "Opening the Check-In Incentives", force=True)
            verify_purchase = obs.interact_label == "purchase" and not self.no_game and not self.dry_run
            selected = False

            def purchase_frame():
                if self._bg_input:
                    w, h = rect[2:]
                    return self._win_cap.capture_roi_bgr(hwnd, w, h, 0, 0, w, h)
                return capture.capture_screen_bgr(*rect) if window.is_foreground(hwnd) else None

            if verify_purchase:
                selected = self.vision.highlighted_purchase(purchase_frame())
                if (not self._bg_input and not window.is_foreground(hwnd)) or (self.stop_file and self.stop_file.exists()):
                    return None
            if obs.prompt_index and not selected:
                # The stack selects its top row when it opens: wheel up to the top, then down to the wanted row.
                logging.info("prompt stack: wheel to row %d/%d (%s)", obs.prompt_index + 1, obs.prompt_count, obs.interact_label)
                self._wheel(obs.prompt_count)
                self._wheel(-obs.prompt_index)
                if verify_purchase:
                    time.sleep(.12)
                    selected = self.vision.highlighted_purchase(purchase_frame())
            if verify_purchase and (not selected or (not self._bg_input and not window.is_foreground(hwnd))
                                    or (self.stop_file and self.stop_file.exists())):
                logging.info("shop: purchase not highlighted%s, rechecking the clerk",
                             " after wheel" if obs.prompt_index else "")
                time.sleep(random.uniform(.14, .21))
                return None
            logging.info("pressing F for %s", obs.interact_label)
            self._press("f")
            if obs.interact_label == "purchase":
                self._shop_prompts += 1
            if obs.interact_label == "start battle":
                self._battle_intro_until = time.monotonic() + 3.25
            time.sleep(random.uniform(.75, .90) if obs.interact_label == "start battle" else random.uniform(.45, .58))
            return None

        if obs.state == "find_target":
            self._release_all()
            # Keep the last heading for one step if the table label disappears after a turn.
            if (not obs.final_room and not self._bg_input and self._event_seen_at
                    and now - self._event_seen_at < 2.5 and self._event_lost_steps < 1):
                self._event_lost_steps += 1
                logging.info("event table occluded: holding course for one step")
                self._walk_burst(random.uniform(.35, .45), "w")
                return None
            if self._redeem_pending and obs.final_room:  # Check Out is held back meanwhile (classify redeem=True)
                if self._redeem_search_since is None:
                    self._redeem_search_since = now
                    logging.info("last room: looking for the Check-In Incentives before Check Out")
                elif obs.beacon is not None and obs.beacon.kind == "reward":
                    self._redeem_search_since = now
                elif now - self._redeem_search_since > REDEEM_SEARCH_S:
                    self._redeem_done = True
                    self._reset_final_marker()
                    logging.info("Check-In Incentives not found in %.0fs: going to Check Out", REDEEM_SEARCH_S)
                    return None
            if obs.final_room and obs.beacon:
                marker = obs.beacon
                if not self._bg_input:
                    self._final_seen_at = now
                    self._final_marker_kind = marker.kind
                    self._final_lost_steps = 0
                if marker.kind != "lobby" and marker.height_720 >= (20 if marker.kind == "reward" else 115):
                    self._near_checkout_until = now + 3.5
                self._door_searches = 0
                target = {"exit": "Approaching Check Out", "reward": "Approaching Check-In Incentives"}
                self._write_status("navigating", target.get(marker.kind, "Approaching the checkout area"), force=True)
                # Near the portal the shoulder camera puts the character farther left.
                high = marker.ny < .18
                goal = .40 if high else (.445 if marker.kind == "exit" else .457)
                logging.info("final marker %s x=%.3f h=%d", marker.kind, marker.nx, marker.height_720)
                if self._steer_x(marker.nx + .5 - goal, tol=.075 if high else .067):
                    if self._blocked():
                        self._walk_burst(.19, "d")
                    else:
                        close = marker.height_720 >= (54 if marker.kind == "reward" else 184)
                        if marker.kind == "lobby":
                            self._walk_burst(random.uniform(.90, 1.08) if marker.height_720 < 96 else random.uniform(.45, .58))
                        else:
                            self._walk_burst(random.uniform(.20, .28) if close else random.uniform(.58, .72))
                return None
            # The character can hide a sign immediately after we turn toward it.
            if (obs.final_room and not self._bg_input and self._final_marker_kind
                    and now - self._final_seen_at < 3.5 and self._final_lost_steps < 2):
                self._final_lost_steps += 1
                logging.info("final marker %s occluded: approach step %d", self._final_marker_kind, self._final_lost_steps)
                if self._final_lost_steps == 1:
                    self._walk_burst(random.uniform(.55, .72), "w")
                else:
                    self._walk_burst(random.uniform(.35, .45), self._strafe)
                    self._strafe = "d" if self._strafe == "a" else "a"
                    self._walk_burst(random.uniform(.40, .52), "w")
                return None
            self._scan_room(obs.detail, rect, walk_s=2.0 if obs.final_room else 1.0)
            return None

        if obs.state == "approach_hourglass":
            self._release_all()
            event_table = obs.beacon is not None and obs.beacon.kind == "event"
            if event_table and not self._bg_input:
                self._event_seen_at = now
            self._write_status("navigating", "Approaching event table" if event_table else "Approaching hourglass")
            if obs.beacon:
                self._door_searches = 0
                if self._blocked():
                    self._unstick()
                    return None
                if self._steer_x(obs.beacon.nx + (.052 if not self._bg_input else 0), tol=.073):
                    self._hourglass_steps += 1
                    mark = obs.beacon
                    if mark.kind == "crimson":
                        duration = random.uniform(.13, .18) if mark.height_720 > 225 else random.uniform(.23, .31)
                    elif mark.kind in ("boss", "elite", "battle") and mark.ny < .165:
                        duration = random.uniform(.15, .23)
                    elif mark.kind in ("boss", "elite", "battle") and mark.ny > .285:
                        duration = random.uniform(.60, .74)
                    else:
                        duration = random.uniform(.40, .50) if mark.height_720 < 100 else random.uniform(.18, .24)
                    self._walk_burst(duration, "w")
                if self._hourglass_steps >= 14:
                    self._unstick()
            return None

        if obs.state == "select_door":
            self._release_all()
            if self._check_shop_until and (not self._shop_prompt or now >= self._check_shop_until):
                self._shop_done = True
                self._reset_clerk()
                self._check_shop_until = 0.
                self._approach_kind = None
                self._door_aligned = False
                logging.info("shop: clerk search limit reached, looking for the exit")
            if self._shop_done and obs.door and obs.door.kind == "shop" and not self._bg_input:
                # The shopkeeper uses the same name and scales icon as an entrance.
                self.vision._route = self.vision._track = None
                self._door_aligned = False
                self._scan_room("Looking for the exit past the shopkeeper", rect)
                return None
            if self._shop_prompt and now < self._check_shop_until and not self._bg_input:
                self._shop_sweep += 1
                self.vision._track = None
                self._write_status("navigating", "Looking for the shop clerk")
                # Inside a confirmed shop room the scales also label the clerk.
                # "Restore HP" on the nearby table is not a shop interaction.
                clerk = next(filter(is_clerk_label, obs.boxes), None)
                if self._shop_sweep > 55:
                    self._check_shop_until = now
                    return None
                if clerk is not None or (obs.door and obs.door.kind == "shop"):
                    # Centre distant scales first. Use the shoulder offset once the label is readable.
                    cx, cy = (clerk.cx, clerk.cy) if clerk else (obs.door.nx, obs.door.ny)
                    # Ease off the shoulder correction near the Purchase prompt.
                    offset = (.04 if cy < .16 else .08) if clerk else 0.
                    self._clerk_seen_at, self._clerk_seen_y = now, cy
                    self._clerk_steps = 0
                    self._clerk_aligned = False
                    self._write_status("navigating", "Approaching the shop clerk")
                    if self._blocked():
                        self._walk_burst(random.uniform(.23, .32), "d" if cx > .4 else "a")
                    elif self._steer_x(cx + offset, tol=.075 if cy < .16 else .064):
                        self._clerk_aligned = True
                        duration = random.uniform(.45, .58) if cy >= .26 else (
                            random.uniform(.25, .34) if cy >= .18 else random.uniform(.15, .22))
                        self._walk_burst(duration)
                elif (self._clerk_aligned and self._clerk_seen_y < .26
                      and now - self._clerk_seen_at < 2.5 and self._clerk_steps < 2):
                    self._clerk_steps += 1
                    self._walk_burst(random.uniform(.28, .38))
                elif self._shop_sweep == 1:
                    self._walk_burst(random.uniform(.36, .46))
                elif self._shop_turns < 16:
                    self._shop_turns += 1
                    self._clerk_aligned = False
                    self._turn(.62)
                else:
                    self._check_shop_until = now
                return None
            if self._blocked():
                if obs.door or self._door_aligned:
                    # The doorframe or the swung-open door leaf (23:00 run), a rope or a pillar: back off, side-step.
                    self._unstick(obs.door, at_door=True)
                    self._door_aligned = False  # no momentum walk into it again
                else:
                    self._turn_away()
                return None
            if self._recheck_door:
                self._recheck_door = False
                if not obs.door and obs.objective == "door":
                    self.vision._route = None
                    time.sleep(random.uniform(.11, .17))
                    return None
            if obs.door:
                self._approach_kind = obs.door.kind
                self._door_seen_at, self._door_seen_y = now, obs.door.ny
                self._write_status("navigating", f"Heading to {obs.door.kind} door", force=True)
                # The third-person camera is right of the character. Aiming the camera centre
                # at the door puts the character against the open left leaf on close approach.
                aim = .5 if self._bg_input else .5 - min(.093, max(.025, (.336 - obs.door.ny) * .53))
                close = obs.door.ny < .198
                near = close and obs.door.nx >= .405 and abs(obs.door.nx - aim) < .042
                # The normal tolerance around aim=.407 also admits left-side frame hits.
                correct_left = close and obs.door.nx < .405 and not self._bg_input
                if correct_left:
                    aim = max(aim, .435)
                self._door_aligned = self._steer_x(obs.door.nx + .5 - aim,
                                                   tol=0. if correct_left else _door_tol(obs.door))
                # The label will disappear above the viewport on the last approach.
                # Commit after the final small turn, rather than recapturing and rotating away.
                if near and not self._bg_input:
                    self._door_aligned = True
                    logging.info("door: committing through threshold x=%.3f", obs.door.nx)
                self._door_turn_pending = not self._door_aligned and not self._bg_input
                if self._door_aligned:
                    self._door_searches = 0
                    self._door_lost_turns = 0
                    # Never press F near doors (grapple hook prompt!); walk straight through
                    # A long hall can require more than 12 bursts even with no obstruction.
                    # Trust actual view displacement instead of forcing a sidestep at the threshold.
                    duration = random.uniform(.89, 1.03) if near else (
                        random.uniform(1.04, 1.18) if obs.door.ny > .26 else random.uniform(.57, .69))
                    self._walk_burst(duration, "w")
            elif (self._door_turn_pending and now - self._door_seen_at < 3.5 and
                  obs.objective == "door" and obs.progress and not self._bg_input):
                # A sideways view of the doorway often loses the label immediately after
                # a steer. Recheck at full resolution before scanning past it.
                self._door_lost_turns += 1
                self.vision._route = self.vision._track = None
                self.vision._sweep = 2
                if self._door_lost_turns == 1:
                    # Keep the steer pending through one stationary recheck.
                    time.sleep(random.uniform(.10, .16))
                else:
                    self._door_turn_pending = False
                    self._door_lost_turns = 0
                    if self._door_seen_y < .265:
                        self._unstick(at_door=True)
                    else:
                        logging.info("door occluded after steer: stepping %s and forward", self._strafe)
                        self._walk_burst(random.uniform(.45, .58), self._strafe)
                        self._strafe = "d" if self._strafe == "a" else "a"
                        self._walk_burst(random.uniform(.55, .70), "w")
                        self._door_searches = 0
            elif self._door_aligned and now - self._door_seen_at < self._door_momentum:
                self._write_status("navigating", "Walking through the door")
                self._walk_burst(random.uniform(.62, .75), "w")
            elif (self._door_aligned and self._door_seen_y < DOOR_HIGH_Y and not self._bg_input
                  and obs.objective == "door" and obs.progress and obs.progress == self._last_progress):
                # The sign has gone above the frame, but the same room still wants a door.
                # Step back while we are still facing it, before sweeping along the wall.
                self._door_aligned = False
                self._unstick(at_door=True)
                logging.info("threshold missed in %s: backed up for a fresh alignment", obs.progress)
            else:
                self._door_aligned = False
                self._door_turn_pending = False
                self._scan_room("Scanning room for next door", rect)
            return None

        # Unknown: loading fade, door crossing, or a screen we do not know.
        stuck = now - self._unknown_since if self._unknown_since else 0.0
        if stuck < UNKNOWN_SNAP_S:
            self._write_status("waiting", obs.detail or "Waiting for room/UI")
            time.sleep(0.3)
            return None
        if obs.menu:
            # Unrecognised menu: Esc closes most panels. At most 3 tries, 4 s apart; never a click.
            self._write_status("waiting", f"Unrecognised screen for {stuck:.0f}s (see snaps)")
            if obs.wait_for_read:
                time.sleep(.35)
                return None
            if stuck >= 6.0 and self._unknown_escs < 3 and now - self._last_esc >= 4.0:
                self._unknown_escs += 1
                self._last_esc = now
                logging.info("unknown menu for %.0fs: Esc (%d/3)", stuck, self._unknown_escs)
                self._press("esc")
            time.sleep(0.4)
            return None
        self._scan_room(f"Nothing recognised for {stuck:.0f}s: looking around", rect)
        return None

    def _count_card(self, next_state: str) -> None:
        if self._card_pending:
            self._card_pending = False
            self.cards_picked += 1
            logging.info("card confirmed #%d (next=%s)", self.cards_picked, next_state)

    def _card_step(self, obs: HilbertObservation, rect: tuple[int, int, int, int], now: float) -> None:
        """One card-pick step, keyboard first: the best card's key (1/2/3), then F once Confirm is lit. The OS cursor
        stays put while keys work (a click would leave it parked over the world); the card is clicked from the second
        try (keys only work while the game's input device is the keyboard). After F the screen closes for 5..8 s with
        Confirm hidden: nothing is sent and no try counted until it is gone or a new set flies in."""
        tag = "bg" if self._bg_input else "fg"
        sig = _card_sig(obs)
        if now < self._card_closing_until:
            if not obs.confirm_visible:
                self._card_hidden = True
                self._write_status("card_select", "Card picked: the screen is closing")
                time.sleep(0.3)
                return
            # A transient unreadable level during fade-out is not a new set of cards.
            if not self._card_hidden and (sig == self._picked_sig or (sig[0] == self._picked_sig[0]
                    and now - self._card_confirmed_at < 1.4)):  # Confirm still up right after F
                if obs.confirm_enabled and now - self._card_confirmed_at >= CARD_CONFIRM_RETRY_S:
                    confirm = obs.confirm_pos or CARD_CONFIRM_XY
                    logging.info("card pick: Confirm still lit after F: clicking it at (%.2f, %.2f) [%s]", *confirm, tag)
                    self._click_norm(rect, *confirm)
                    self._card_confirmed_at, self._card_closing_until = now, now + CARD_CLOSING_HOLD_S
                time.sleep(0.3)
                return
            logging.info("card pick: a new card set (%s) [%s]", obs.detail, tag)
            self._count_card("card_select")
            self._card_closing_until, self._card_tries, self._card_waited = 0.0, 0, False
        if not self._card_waited:
            # The cards fly in (~0.6 s) and Timer_BanConfirm ignores Confirm for 0.5 s: act on the next, settled frame.
            self._card_waited = True
            self._write_status("card_select", "Waiting for the cards to settle", force=True)
            # Include the recognition time in the animation wait. Always read a fresh settled frame.
            elapsed = max(0., time.monotonic() - self._capture_at)
            time.sleep(max(.025, CARD_SETTLE_S + random.uniform(.01, .05) - elapsed))
            return
        if (not self._card_tries and sig[0] == "reshape catalyst"
                and obs.confirm_visible and obs.confirm_enabled):
            # The Chinese two-card transform preview already has a selection.
            # Keep it instead of ranking two previews as three independent cards.
            self._card_tries = 1
        if self._card_tries and (obs.confirm_enabled or (obs.confirm_visible and self._card_tries >= CARD_BLIND_TRIES)):
            logging.info("card pick: Confirm by F%s (try %d) [%s]", "" if obs.confirm_enabled else " (Confirm not lit)",
                         self._card_tries, tag)
            self._write_status("card_select", "Confirming the card", force=True)
            self._press("f")
            self._card_pending, self._picked_sig, self._card_hidden = True, sig, False
            self._card_confirmed_at, self._card_closing_until = now, now + CARD_CLOSING_HOLD_S
            time.sleep(random.uniform(.23, .32))
            return
        self._card_tries += 1
        best = best_reward(obs.cards)
        # Best quality, then the higher catalyst level; key 1 on a tie, and after two picks that did not take
        # (a missing third card, or a misread).
        slot = best.slot if best and self._card_tries <= 2 else 1
        why = (f"{TIER_NAMES[best.tier]}{f' Lv. {best.level}' if best.level else ''}" if best and slot == best.slot
               else "fallback")
        self._write_status("card_select", f"Picking card {slot} ({why}, try {self._card_tries})", force=True)
        self._press(str(slot))
        how = "key"
        if self._card_tries >= 2:  # the key did not light Confirm (gamepad input device?): click the card too
            self._click_norm(rect, CARD_SLOTS_X[slot - 1], CARD_CLICK_Y)
            how = "key + clicked card"
        logging.info("card pick: key %d (%s; %s) %s (try %d) [%s]", slot, why,
                     " ".join(f"{c.slot}={TIER_NAMES[c.tier]}/Lv{c.level}" for c in obs.cards) or "no scan", how,
                     self._card_tries, tag)
        time.sleep(random.uniform(.14, .21) if self._card_tries <= 4 else 2.0)

    @property
    def _redeem_pending(self) -> bool:
        return self.spend_vitality and not self._redeem_done

    def _redeem_step_on(self, obs: HilbertObservation, rect: tuple[int, int, int, int], now: float) -> None:
        """Check-In Incentives popup: Claim (2x), else Claim (1x) once 2x opened the Vitality top-up; Give Up when
        Vitality is off, used, short for both, or nothing is claimable. Never two claims in a run."""
        if self._redeem_pending and not (obs.claim_1x_pos or obs.claim_2x_pos):
            self._redeem_empty_ticks += 1
        else:
            self._redeem_empty_ticks = 0
        if not obs.has_redeem_controls or 0 < self._redeem_empty_ticks < REDEEM_EMPTY_TICKS:
            self._write_status("waiting", "Reading Check-In Incentives buttons")
            time.sleep(.4)
            return
        if not self._redeem_pending:
            self._write_status("menu", "Check-In Incentives: Give Up", force=True)
            if obs.give_up_pos:
                logging.info("Check-In Incentives: Give Up at (%.2f, %.2f)%s", *obs.give_up_pos,
                             "" if self.spend_vitality else " (Spend Vitality is off)")
                self._click_norm(rect, *obs.give_up_pos)
            elif now - self._last_esc >= 1.5:
                self._last_esc = now
                logging.info("Check-In Incentives: Give Up not read: Esc")
                self._press("esc")
            time.sleep(0.8)
            return
        if self._redeem_topup:  # the last Claim needed more Vitality than there is
            step = "1x" if self._redeem_step == "2x" else ""
        elif self._redeem_step:  # clicked; no reward tip and no top-up yet
            if now - self._redeem_clicked_at < REDEEM_WAIT_S:
                self._write_status("menu", f"Check-In Incentives: claiming ({self._redeem_step})")
                time.sleep(0.4)
                return
            step = self._redeem_step if self._redeem_clicks < 2 else ""  # the click missed: once more
        else:
            step = "2x" if obs.claim_2x_pos else "1x"
        pos = obs.claim_2x_pos if step == "2x" else obs.claim_1x_pos if step == "1x" else None
        if pos is None:
            self._redeem_done = True
            logging.info("Check-In Incentives: nothing more to claim (%s)", obs.detail)
            self._redeem_step_on(obs, rect, now)  # Give Up
            return
        # A stop during the click must persist claimAttempted, even if mouse-up is uncertain.
        previous = self._redeem_step, self._redeem_clicks, self._redeem_clicked_at, self._redeem_topup
        self._redeem_clicks = self._redeem_clicks + 1 if step == self._redeem_step else 1
        self._redeem_step, self._redeem_clicked_at = step, now
        self._redeem_topup = False
        self._write_status("menu", f"Check-In Incentives: Claim ({step})", force=True)
        try:
            self._click_norm(rect, *pos, spending=True)
        except (_RetryHover, ClickAborted):
            self._redeem_step, self._redeem_clicks, self._redeem_clicked_at, self._redeem_topup = previous
            self._write_status("menu", "Check-In Incentives: waiting to retry Claim", force=True)
            raise
        except OSError as exc:
            logging.warning("Claim (%s) release uncertain, waiting for outcome: %s", step, exc)
        logging.info("Check-In Incentives: Claim (%s) at (%.2f, %.2f), click %d (%s)", step, *pos, self._redeem_clicks,
                     obs.detail)
        time.sleep(1.0)

    @staticmethod
    def _list_moved(before, after, down):
        # Ignore hover/selection colour changes and minor OCR jitter. Look for
        # a shared card displaced vertically, or a whole new set of rows.
        if not before or not after:
            return False
        shifts = [a.ny - b.ny for a in before for b in after
                  if abs(a.nx - b.nx) < .04 and a.price == b.price and a.name == b.name]
        if shifts:
            return (1 if down else -1) * float(np.median(shifts)) > .025
        return not any(a.price == b.price and abs(a.nx - b.nx) < .04 and abs(a.ny - b.ny) < .025
                       for a in before for b in after)

    def _shop_step(self, obs: HilbertObservation, rect: tuple[int, int, int, int]) -> bool:
        """One step of spending the vouchers, best quality first. An item takes two ticks: click its card, then click
        Purchase once the game shows that price in the right pane and enables the button (it greys it out when it will
        not sell). The list is seen as two views, top and scrolled to the bottom (Mementos), so a better item below
        the fold wins. Returns False when this visit is over: nothing affordable left, or a cap was hit."""
        v = self._shop_visit
        if v is None:
            v = self._shop_visit = {"view": 0, "seen": {}, "skip": set(), "selected": None, "tries": 0, "pending": None,
                                    "buys": 0, "fails": 0, "ticks": 0, "scrolls": 0, "done": False}
        scan, v["ticks"] = obs.shop, v["ticks"] + 1
        if v["done"]:
            return False
        bal = scan.balance if scan else None
        self.vouchers = bal if bal is not None else self.vouchers
        if v["pending"] and bal is not None:
            before, card = v["pending"]
            v["pending"] = None
            if bal != before:  # "Doubled Chips" raises it
                v["buys"] += 1
                self.items_bought += 1
                logging.info("shop: bought %s (%s, %d): vouchers %d -> %d", card.name, TIER_NAMES[card.tier], card.price, before, bal)
            else:
                v["fails"] += 1
                v["skip"].add(card.name)
                logging.info("shop: vouchers unchanged after buying %s: skipping it (fail %d)", card.name, v["fails"])
        if bal is None:
            v["fails"] += 1
            logging.info("shop: voucher balance not read (fail %d)", v["fails"])
        why = ("bought the cap" if v["buys"] >= SHOP_MAX_BUYS else "too many failures" if v["fails"] >= SHOP_MAX_FAILS
               else "too long" if v["ticks"] > SHOP_MAX_TICKS else "")
        if bal is None and not why:
            time.sleep(0.4)
            return True
        if not why and "scroll" in v:
            target, before, retries = v.pop("scroll")
            if self._list_moved(before, scan.cards, target):
                v.update(view=target, scrolls=v["scrolls"] + 1)
            elif retries < 2:
                v["scroll"] = target, before, retries + 1
                self._scroll(rect, -SHOP_SCROLL_NOTCHES if target else SHOP_SCROLL_NOTCHES)
                time.sleep(.32)
                return True
            else:
                logging.info("shop: list stationary after retries, using visible cards")
                v["stationary"] = True
        card = None if why else pick_card(scan.cards, bal, v["skip"])
        if not why:
            if v["view"] is not None:
                v["seen"][v["view"]] = scan.cards
            best = {k: pick_card(cards, bal, v["skip"]) for k, cards in v["seen"].items()}
            unseen = [k for k in (1, 0) if k not in v["seen"]]  # the Mementos (and "Doubled Chips") are below the fold
            target = unseen[0] if unseen else max((0, 1), key=lambda k: (best[k].rank if best[k] else (), k == v["view"]))
            if target != v["view"] and v["scrolls"] < SHOP_MAX_SCROLLS and not v.get("stationary"):
                v["selected"] = None
                if self._bg_input:
                    v["scroll"] = target, scan.cards, 0
                else:
                    v.update(view=target, scrolls=v["scrolls"] + 1)
                logging.info("shop: scrolling the list %s", "down" if target else "up")
                self._write_status("shop", f"Looking through the shop ({bal} vouchers)", force=True)
                self._scroll(rect, -SHOP_SCROLL_NOTCHES if target else SHOP_SCROLL_NOTCHES)
                time.sleep(random.uniform(.25, .33))
                return True
            why = "" if card else "nothing affordable left"
        if why:
            v["done"] = True
            logging.info("shop: spent vouchers (remaining=%s, bought=%d, %s) - leaving", bal, v["buys"], why)
            return False

        sel = v["selected"]
        same = sel is not None and sel[2] == card.price and abs(sel[0] - card.nx) < 0.02 and abs(sel[1] - card.ny) < 0.02
        if same and scan.buy_pos and scan.buy_enabled and scan.selected_price == card.price:
            logging.info("shop: Purchase %s (%s, %d of %d vouchers)", card.name, TIER_NAMES[card.tier], card.price, bal)
            self._write_status("shop", f"Buying {card.name} ({card.price})", force=True)
            v["pending"] = bal, card
            try:
                self._click_norm(rect, *scan.buy_pos, spending=True)
            except (_RetryHover, ClickAborted):
                v["pending"] = None
                raise
            except OSError as exc:
                logging.warning("Purchase release uncertain, checking vouchers: %s", exc)
            # The list may rebuild after a buy, so the scroll position is unknown until the next scroll.
            v.update(selected=None, view=None, tries=0, scrolls=0, stationary=False)
            time.sleep(random.uniform(.40, .50))
            return True
        v["tries"] = v["tries"] + 1 if same else 1
        if v["tries"] > 3:
            v["fails"] += 1
            v["skip"].add(card.name)
            v.update(selected=None, tries=0)
            logging.info("shop: %s selected but not for sale (pane price %s, button %s): skipping it (fail %d)",
                         card.name, scan.selected_price, "on" if scan.buy_enabled else "off", v["fails"])
            return True
        logging.info("shop: select %s (%s, %d; %d vouchers)", card.name, TIER_NAMES[card.tier], card.price, bal)
        self._write_status("shop", f"Picking {card.name} ({card.price})", force=True)
        self._click_norm(rect, card.nx, card.ny)
        v["selected"] = (card.nx, card.ny, card.price)
        time.sleep(random.uniform(.16, .23))
        return True

    def _bg_step(self, obs: HilbertObservation, hwnd: int, rect: tuple[int, int, int, int]) -> str | None:
        """Back off after repeated ignored messages. Reclassify after every attempt."""
        scan = obs.shop
        if obs.state == "card_select":  # its OCR flickers between frames; the cards and Confirm do not
            sig = (obs.state, obs.confirm_enabled, obs.confirm_visible, tuple((c.slot, c.tier, c.level) for c in obs.cards))
        else:
            sig = (obs.state, obs.ocr, scan and (scan.balance, scan.selected_price, scan.buy_enabled))
        if sig != self._bg_sig:
            self._bg_stalls = 0
        elif self._bg_acted:
            self._bg_stalls += 1
        self._bg_sig = sig
        if self._bg_stalls >= BG_STALL_TICKS:
            self._bg_acted, self._bg_stalls = False, 0
            self._write_status("waiting", f"Retrying {obs.state} after unchanged screen", force=True)
            time.sleep(1.)
            return None
        x, y, w, h = rect
        self._bg_input, self._bg_center = hwnd, (x + w // 2, y + h // 2)
        sends = self._bg_sends
        card_tries = self._card_tries
        try:
            return self._act_on_observation(obs, hwnd, rect)
        except (_RetryHover, ClickAborted) as exc:
            # No click was delivered on mouse contention. Don't skip a card or
            # exhaust a store visit just because the user is holding a button.
            self._card_tries = card_tries
            if isinstance(exc, ClickAborted) or str(exc) in ("mouse", "cancelled"):
                sends = self._bg_sends
                if obs.state == "shop" and self._shop_visit:
                    self._shop_visit["ticks"] -= 1
                    self._shop_visit["tries"] = max(0, self._shop_visit["tries"] - 1)
            else:
                self._bg_sends += 1
            time.sleep(.12)
            return self._stop_reason
        finally:
            self._bg_input = 0
            self._bg_acted = self._bg_sends != sends

    def _bg_can_walk(self, obs: HilbertObservation) -> bool:
        """Unfocused, W can go by PostMessageW but nothing turns the camera: walk only at a lined-up door or beacon."""
        if obs.state == "select_door":
            if obs.door:
                return abs(obs.door.nx - 0.5) <= _door_tol(obs.door)
            return self._door_aligned and time.monotonic() - self._door_seen_at < self._door_momentum
        return obs.state == "approach_hourglass" and obs.beacon is not None and abs(obs.beacon.nx - 0.5) <= BEACON_TOL

    def _shop_changed(self, hwnd, rect, frame, background=False):
        # A slow read can finish after the player closed the shop or selected another card.
        # Never act on the old price, button or balance in that case.
        if self.dry_run:
            return False
        x, y, w, h = rect
        area = self.vision._part
        fresh = (self._win_cap.capture_roi_bgr(hwnd, w, h, 0, 0, w, h)
                 if background else capture.capture_screen_bgr(x, y, w, h))
        if fresh is None or fresh.shape != frame.shape:
            return True
        for roi in ((.045, .032, .16, .087), (.858, .039, .896, .077), (.818, .825, .903, .87),
                    (.816, .899, .918, .932), (.73, .12, .90, .19)):
            diff = cv2.absdiff(area(frame, roi), area(fresh, roi))
            if float(diff.mean()) > 12.0 or np.mean(diff > 55) > .034:
                return True
        return False

    def _bg_tick(self, hwnd: int, rect: tuple[int, int, int, int], frame: np.ndarray | None) -> str | None:
        """One tick while the game is unfocused but not minimised: the frame comes from PrintWindow and every input
        goes to the game window by PostMessageW (zero SendInput). GetCursorInfo then describes the user's app, so the
        frame alone tells menus from the world (menus first, then the in-world HUD check), except mid-battle, where
        the cheap world read keeps the fight going."""
        if frame is None or not frame[::16, ::16].any():
            self._release_all()
            self._black_frames += 1
            if self._black_frames >= 15:
                self._write_status("paused", "Waiting for background capture")
            time.sleep(.13)
            return None
        self._black_frames = 0
        self._capture_at = time.monotonic()
        self._thumb = _view_thumb(frame)
        fighting = self._in_battle
        obs = self._observe(self.vision.classify(
            frame, cursor_visible=not fighting, prefer_safe_doors=self.avoid_elite,
            shop_prompt=self._shop_prompt, door_search=bool(self._cleared), redeem=self._redeem_pending))
        if self.stop_file and self.stop_file.exists():
            return "stop-file"
        if VK_F10 in self.keys.poll():
            return "hotkey-f10"
        if not self.no_game and (window.is_minimized(hwnd) or window.client_rect(hwnd) != rect):
            return None
        if obs.state == "shop" and self._shop_changed(hwnd, rect, frame, True):
            return None
        self._note_state(obs, frame)
        if fighting and not self._in_battle:
            return None  # the battle just ended on a world read of what may be a menu: read it as one next tick
        if obs.state == "battle":  # also a battle that started while unfocused (19:03:29 waited 30 s for focus)
            self._write_status("fighting_bg", obs.detail)
            return None if self._run_battle_slice(hwnd, rect, duration_s=1.2) else "stopped-in-battle"
        if (self._nav is not None or self._exit_clicked_ns is not None or obs.state in BG_MENU_STATES
                or obs.state == "entrance" or self._bg_can_walk(obs)):
            self._nav_missing_since = None
            if self._nav is not None and not obs.menu:
                h, w = frame.shape[:2]
                self._bg_hud = self._walk_hud(frame[:round(h * 224 / 720), :round(w * 224 / 1280)])
            return self._bg_step(obs, hwnd, rect)
        self._release_all()
        now = time.monotonic()
        if self._nav_missing_since is None:
            self._nav_missing_since = now
        if now - self._nav_missing_since >= NAV_GRACE_S and not obs.menu:
            self._write_status("paused", FOCUS_TURN)
        else:
            self._write_status("waiting", "Waiting for room navigation")
        time.sleep(.25)
        return None

    def _scroll(self, rect: tuple[int, int, int, int], notches: int) -> None:
        x, y, w, h = rect
        sx, sy = x + int(round(w * SHOP_SCROLL_XY[0])), y + int(round(h * SHOP_SCROLL_XY[1]))
        if self.dry_run:
            return
        if self._bg_input:
            self._bg_sends += 1
            inputs.post_activate(self._bg_input)
            inputs.post_mouse_move(self._bg_input, sx - x, sy - y)
            inputs.post_mouse_wheel(self._bg_input, notches, sx, sy)
        else:
            inputs.scroll(sx, sy, notches)

    def _unstick(self, door: DoorTarget | None = None, at_door: bool = False) -> None:
        """Get past whatever blocks the way. At a door (the doorframe or the swung-open door leaf, 23:00 run): a short
        S to pull clear, then a side-step toward the doorway's middle (the side its label is on), and the next ticks
        re-centre and walk on. Elsewhere a side-step only: a long S turns the character round to run at the camera."""
        if at_door:
            side = ("a" if door.nx < .38 else "d") if door else self._strafe
            logging.info("blocked at the door: backing up (label x=%s)", f"{door.nx:.2f}" if door else "hidden")
            # Back away from the hinge, move around the open leaf and reacquire
            # from the room side. A tiny step sideways keeps us behind the leaf.
            if door is None and self._door_seen_y < DOOR_HIGH_Y and self._last_progress:
                self._hinge_retries += 1
                self._walk_burst(random.uniform(1.00, 1.14), "s")
                # Change the approach angle instead of repeating a failed straight line.
                # The first swing is toward the open side of a left-hinged leaf.
                side = self._opening_hint or ("d" if self._hinge_retries % 2 else "a")
                self._walk_burst(random.uniform(.80, .98) if self._hinge_retries >= 3 else random.uniform(.48, .62), side)
                self._recheck_door = True
                self.vision._route = None
                logging.info("door re-approach #%d: sidestep %s", self._hinge_retries, side)
            else:
                self._walk_burst(random.uniform(.60, .70), "s")
                self._walk_burst(random.uniform(.32, .43), side)
            self._walk_from = None
            self.vision._track = None
        else:
            logging.info("stall recovery: side-step %s", self._strafe)
            self._walk_burst(.42, self._strafe)
        self._strafe = "d" if self._strafe == "a" else "a"
        self._hourglass_steps = 0

    def _recapture_cursor(self, rect: tuple[int, int, int, int], why: str = "cursor shown in world") -> None:
        """World on screen but the OS cursor shows (focus came back without the game taking the mouse), or a turn
        changed nothing, so mouse moves cannot turn the camera: click the middle of the view, at most every 3 s, and
        only if the cursor is over the game (the user may be using it elsewhere)."""
        now = time.monotonic()
        if now - self._recapture_at < 3.0:
            return
        self._recapture_at = now
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        x, y, w, h = rect
        if not (x <= pt.x < x + w and y <= pt.y < y + h):
            logging.info("%s but the cursor is outside the game window: not clicking", why)
            return
        logging.info("%s: clicking the view centre to give the mouse back to the game", why)
        self._click_norm(rect, 0.50, 0.60)

    def _scan_room(self, detail: str, rect: tuple[int, int, int, int] | None = None,
                   walk_s: float = 1.0) -> None:
        """Look around in steps of SCAN_STEP view widths (about 40 degrees: consecutive views overlap, so no label is
        skipped); after a full turn with nothing found, walk on into the room. A step that turned nothing (see
        _check_turn) first clicks the view to give the mouse back to the game."""
        if self._turn_dead and rect is not None:
            self._turn_dead = False
            self._recapture_cursor(rect, "turn had no effect")
        self._door_searches += 1
        self._write_status("navigating", detail)
        if self._door_searches <= SCAN_STEPS:
            logging.info("look-around step %d/%d (%s)", self._door_searches, SCAN_STEPS, detail)
            self._turn_from = None if self._bg_input else self._thumb
            self._turn(SCAN_STEP)
        else:
            logging.info("look-around: full turn, walking on")
            self._door_searches = 0
            self._walk_burst(walk_s, "w")

    @property
    def _door_momentum(self) -> float:
        return DOOR_MOMENTUM_HIGH_S if self._door_seen_y < DOOR_HIGH_Y else DOOR_MOMENTUM_S

    def _door_lock(self, obs: HilbertObservation) -> HilbertObservation:
        """A room that showed "Select a room door to enter." stays in the door search until its "Progress N/M" moves
        on, its objective asks for a target, or a battle, card pick, event or results screen shows: the hourglass
        finder takes blue wall sconces for the beacon (185830 snapshot), and an objective typo must not end it."""
        if obs.objective == "door":
            self._cleared = obs.progress or self._cleared or "?"
        elif self._cleared:
            if self._cleared == "?" and obs.progress:
                self._cleared = obs.progress
            if (obs.objective == "target" or obs.state in ("battle", "card_select", "event", "settlement")
                    or (obs.progress and obs.progress != self._cleared)):
                logging.info("door search over (%s, progress %s)", obs.objective or obs.state, obs.progress or "-")
                self._cleared = ""
        # unknown only with this room's HUD on screen: a door crossing (no HUD) waits as before
        if self._cleared and not obs.menu and (obs.state == "approach_hourglass" or (
                obs.state == "unknown" and obs.progress and obs.progress == self._cleared)):
            return dataclasses.replace(obs, state="select_door", detail=f"Next door (searching, {obs.state} ignored)",
                                       beacon=None)
        return obs

    @property
    def _shop_prompt(self) -> bool:
        return self.auto_shop and not self._shop_done and self._shop_prompts < SHOP_MAX_PROMPTS

    @staticmethod
    def _priority_guard(done):
        # The OCR call itself can stall for tens of seconds at idle priority. Do not
        # rely on the next capture tick to notice a demotion. Never raise above normal.
        kernel = ctypes.windll.kernel32
        proc = ctypes.c_void_p(-1)
        while not done.is_set():
            if kernel.GetPriorityClass(proc) == 0x40 and kernel.SetPriorityClass(proc, 0x20):
                logging.info("hotel worker restored from idle to normal")
            done.wait(1.0)

    def run(self) -> str:
        logging.info(
            "hilbert runner started (avoid_elite=%s checkout=%s bg_combat=%s shop=%s spend_vitality=%s dry_run=%s "
            "no_game=%s)", self.avoid_elite, self.auto_checkout, self.allow_background_combat, self.auto_shop,
            self.spend_vitality, self.dry_run, self.no_game,
        )
        self._write_status("starting", "Looking for Silver Palace", force=True)
        focus_pending = not self.dry_run and not self.no_game
        steps = 0
        exit_reason = "done"
        guard_stop = threading.Event()
        if not self.no_game and not self.dry_run:
            threading.Thread(target=self._priority_guard, args=(guard_stop,), daemon=True).start()

        try:
            while True:
                if self.stop_file and self.stop_file.exists():
                    exit_reason = "stop-file"
                    break
                pressed = self.keys.poll()
                if VK_F10 in pressed:
                    exit_reason = "hotkey-f10"
                    break

                if self.no_game:
                    steps += 1
                    logging.info("step %d (no-game, dry_run=%s)", steps, self.dry_run)
                    if self.max_steps and steps >= self.max_steps:
                        exit_reason = "max-steps"
                        break
                    time.sleep(0.05)
                    continue

                hwnd = window.find_game_window()
                if not hwnd:
                    self._release_all()
                    self._write_status("waiting", "Waiting for Silver Palace")
                    time.sleep(0.5)
                    continue

                if focus_pending:
                    focus_pending = False
                    if window.is_foreground(hwnd):
                        window.focus(hwnd)
                if window.is_minimized(hwnd):
                    self._release_all()
                    self._write_status("paused", "Window minimized — keep open behind other apps")
                    time.sleep(0.3)
                    continue

                rect = window.client_rect(hwnd)
                if not rect or rect[2] < 640 or rect[3] < 360:
                    self._release_all()
                    time.sleep(0.2)
                    continue

                if abs(rect[2] / rect[3] - 16 / 9) > .015:
                    self._release_all()
                    self._write_status("paused", "Use a 16:9 game window, such as 2560×1440")
                    time.sleep(.4)
                    continue
                self.vision.search_shop = time.monotonic() < self._check_shop_until
                self.vision.leaving_shop = self._last_progress if self._shop_done or self._shop_visit is not None else ""
                self.vision.expect_tip = self._last_state in ("shop", "dismiss", "card_select", "unknown")
                self.vision.fighting = self._in_battle
                self.vision.near_checkout = time.monotonic() < self._near_checkout_until
                self.vision.approaching_door = self._recheck_door or time.monotonic() - self._door_seen_at < 2.7
                self.vision.preferred_sign = (self._approach_kind if self._door_searches == 0
                        and self.vision.approaching_door and not self.vision.leaving_shop else None)
                fg = window.is_foreground(hwnd)
                if not fg:
                    if not self.allow_background_combat:
                        self._release_all()
                        self._write_status("paused", "Refocus Silver Palace to navigate")
                        time.sleep(0.3)
                        continue
                    frame = self._win_cap.capture_roi_bgr(hwnd, rect[2], rect[3], 0, 0, rect[2], rect[3])
                    done = self._bg_tick(hwnd, rect, frame) or self._stop_reason
                    if done:
                        exit_reason = done
                        break
                    steps += 1
                    if self.max_steps and steps >= self.max_steps:
                        exit_reason = "max-steps"
                        break
                    continue
                self._bg_sig, self._bg_stalls = None, 0
                self._nav_missing_since, self._black_frames = None, 0

                # Foreground full-frame capture & classification
                frame = capture.capture_screen_bgr(*rect)
                if frame is None:
                    time.sleep(0.1)
                    continue

                self._capture_at = time.monotonic()
                self._thumb = _view_thumb(frame)
                cursor_vis = is_cursor_visible()
                obs = self._observe(
                    self.vision.classify(
                        frame, cursor_visible=cursor_vis, prefer_safe_doors=self.avoid_elite,
                        shop_prompt=self._shop_prompt, door_search=bool(self._cleared), redeem=self._redeem_pending,
                    )
                )
                # OCR may take long enough for the user to stop the task or switch windows.
                if self.stop_file and self.stop_file.exists():
                    exit_reason = "stop-file"
                    break
                if VK_F10 in self.keys.poll():
                    exit_reason = "hotkey-f10"
                    break
                if not window.is_foreground(hwnd) or window.client_rect(hwnd) != rect:
                    self._release_all()
                    continue
                if obs.state == "shop" and self._shop_changed(hwnd, rect, frame):
                    continue
                self._note_state(obs, frame)
                if self._nav is None and cursor_vis and not obs.menu and obs.state != "battle":
                    self._recapture_cursor(rect)
                if VK_INSERT in pressed:
                    self._save_snap(f"manual_{obs.state}", frame, obs)

                if obs.state == "battle":
                    self._write_status("fighting", obs.detail)
                    ok = self._run_battle_slice(hwnd, rect, duration_s=1.15)
                    if not ok:
                        exit_reason = "stopped-in-battle"
                        break
                else:
                    done = self._act_on_observation(obs, hwnd, rect) or self._stop_reason
                    if done:
                        exit_reason = done
                        break

                steps += 1
                if self.max_steps and steps >= self.max_steps:
                    exit_reason = "max-steps"
                    break
        except Exception:
            logging.exception("unhandled error in hilbert runner")
            exit_reason = "error"
        finally:
            guard_stop.set()
            self._release_all()
            self._win_cap.close()
            if exit_reason != "run-complete":
                manual = exit_reason in ("stop-file", "hotkey-f10", "stopped-in-battle")
                self._write_status("stopped", f"Stopped ({exit_reason})", force=True, resumable=manual)
            logging.info(
                "exit: %s (rooms=%d cards=%d bought=%d parries=%d dodges=%d)",
                exit_reason, self.rooms_cleared, self.cards_picked, self.items_bought, self.parries, self.dodges,
            )
        return exit_reason


def run_self_test() -> None:
    """Offline synthetic test: doorway marker detection + English OCR menu classification."""
    from unittest.mock import patch

    vis = HilbertVision(use_ocr=True)
    rng = np.random.default_rng(7)
    base = rng.integers(25, 95, size=(720, 1280, 3), dtype=np.uint8)
    base = cv2.GaussianBlur(base, (9, 9), 0)

    # 1. Door icon detection + priority ordering (Boss > Battle > Event > Shop), when the optional sprites are there
    if all((HILBERT_ASSETS / f"door_{k}.png").is_file() for k in ("shop", "battle", "boss")):
        scene = base.copy()
        placed = [("shop", 260, 220), ("battle", 620, 210), ("boss", 980, 200)]
        for kind, cx, cy in placed:
            rgba = cv2.imread(str(HILBERT_ASSETS / f"door_{kind}.png"), cv2.IMREAD_UNCHANGED)
            rs = cv2.resize(rgba, (34, 34), interpolation=cv2.INTER_AREA)
            a = rs[:, :, 3:4].astype(np.float32) / 255.0
            roi = scene[cy - 17 : cy + 17, cx - 17 : cx + 17]
            roi[:] = (rs[:, :, :3].astype(np.float32) * a + roi.astype(np.float32) * (1.0 - a)).astype(np.uint8)

        doors = vis.find_doors(scene, prefer_safe=True)
        assert doors and doors[0].kind == "boss", f"Expected boss first, got {doors}"
        kinds = {d.kind for d in doors}
        assert {"boss", "battle", "shop"}.issubset(kinds), f"Missed door icons: {doors}"

    # 2. Blank noise -> 0 false doors
    assert len(vis.find_doors(base, prefer_safe=True)) == 0, "False positive door on blank noise"

    def ui(lines: list[tuple[str, int, int, float]], bg: np.ndarray | None = None) -> np.ndarray:
        """Synthetic 1280x720 screen with (text, x, y, scale) lines."""
        img = np.full((720, 1280, 3), (28, 22, 18), dtype=np.uint8) if bg is None else bg.copy()
        for text, x, y, sc in lines:
            cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, sc, (235, 225, 200), 2, cv2.LINE_AA)
        return img

    def menu(lines: list[tuple[str, int, int, float]]) -> HilbertObservation:
        return vis.classify(ui(lines), cursor_visible=True)

    def near(pos: tuple[float, float] | None, x: int, y: int) -> bool:
        return pos is not None and abs(pos[0] * 1280 - x) < 90 and abs(pos[1] * 720 - y) < 30

    # 3. Shops come first: section headers "Catalyst"/"Privilege Card" and a "Check Out" label must not turn a shop
    #    into a card pick or a settlement, and no button on it is ever a target.
    store = menu([("Store", 60, 50, 0.9), ("View Memento", 940, 50, 0.7), ("Catalyst", 40, 100, 0.7),
                  ("Privilege Card", 40, 330, 0.7), ("Memento", 40, 560, 0.7),
                  ("Check Out", 1040, 600, 0.8), ("Purchase", 1060, 665, 0.85)])
    assert store.state == "shop" and store.click_pos is None and store.confirm_pos is None, f"Store: {store}"
    # The Catalyst Shop's buy button reads "Confirm" (the live bug): still a shop, still no target.
    gem_shop = menu([("Catalyst Shop", 60, 50, 0.9), ("Select 1 Catalyst.", 480, 120, 0.8),
                     ("View Path", 900, 600, 0.7), ("Confirm", 1060, 665, 0.85)])
    assert gem_shop.state == "shop" and gem_shop.confirm_pos is None, f"Catalyst Shop: {gem_shop}"
    real_store = FRAMES / "hilbert/real/store.png"  # user's 2000x1125 capture of the Store
    if real_store.is_file():
        obs = vis.classify(cv2.imread(str(real_store)), cursor_visible=True)
        assert obs.state == "shop", f"Real Store capture: {obs}"
        # 3b. Its cards: prices, quality glow, Sold Out, catalyst level, vouchers, and the enabled Purchase button.
        s = obs.shop
        cards = {c.name[:8]: c for c in s.cards}
        assert s.balance == 764 and len(s.cards) == 15, f"Real Store: {s.balance} vouchers, {len(s.cards)} cards"
        assert sorted(c.price for c in s.cards) == [84] * 3 + [126] * 6 + [252] * 5 + [504], f"Prices: {s.cards}"
        tiers = {"Venator ": 4, "Overprot": 4, "Blessing": 4, "Armour P": 4, "Whirring": 4, "Mithril ": 4,
                 "Immacula": 3, "Glass Do": 3, "Unto the": 3, "Sunset S": 2, "Sealed G": 2, "Sanguine": 2,
                 "Raw Merc": 1, "Sunrise ": 1, "Fire Qua": 1}
        assert {k: cards[k].tier for k in tiers if k in cards} == tiers, f"Tiers: {s.cards}"
        assert [c.name for c in s.cards if c.sold_out] == ["Fire Quartz"] and cards["Sunrise "].level == 3, f"{s.cards}"
        assert s.selected_price == 210 and s.buy_enabled and abs(s.buy_pos[0] - 0.866) < 0.02, f"Purchase: {s}"
        picks = {b: pick_card(s.cards, b) for b in (764, 260, 150, 50)}
        assert picks[764].name == "Venator Archer", f"764: {picks[764]}"
        assert picks[260].key == (4, 252, 0) and picks[150].key == (3, 126, 0) and picks[50] is None, f"Picks: {picks}"
    real_store2 = FRAMES / "hilbert/real/store_520.jpg"  # 16:35 live snapshot: Raw Mercury just bought, so selected
    if real_store2.is_file():
        s = vis.classify(cv2.imread(str(real_store2)), cursor_visible=True).shop
        assert s and s.balance == 520 and len(s.cards) == 15 and not s.buy_enabled and s.selected_price is None, f"{s}"
        assert [c.name for c in s.cards if c.sold_out] == ["Raw Mercury"], f"Sold out: {s.cards}"
        p = pick_card(s.cards, s.balance)
        assert p.key == (4, 360, 0) and pick_card(s.cards, 720).name == "Ranger's Generosity", f"Picks: {p}"

    # 4. Results screen: title + summary rows; the target is Exit, never Try Again.
    settle = menu([("Check Out", 540, 90, 1.2), ("Points Level", 80, 300, 0.8), ("Weekly Earnings", 80, 400, 0.8),
                   ("Press anywhere to close", 430, 600, 0.7), ("Try Again", 800, 670, 0.8), ("Exit", 1100, 670, 0.8)])
    assert settle.state == "settlement" and near(settle.confirm_pos, 1130, 660), f"Settlement: {settle}"
    # The lobby's "Finish & Check Out" ends an ongoing run: recognised, never clicked.
    lobby = menu([("Hilbert's Hotel", 60, 50, 0.9), ("Check-In Incentives", 900, 520, 0.7), ("Extend Stay", 900, 600, 0.8),
                  ("Finish & Check Out", 860, 670, 0.8)])
    assert lobby.state == "entrance" and lobby.click_pos is None and lobby.confirm_pos is None, f"Lobby: {lobby}"

    # 4b. Last room's Check-In Incentives popup: Give Up, Claim (1x), Claim (2x) left to right. The Vitality top-up a
    #     Claim may open is its own state (only ever closed). cv2 has no "×": "x" stands in.
    redeem_lines = [("Check-In Incentives", 480, 70, 0.9), ("Use Vitality to obtain Check-In Incentives.", 330, 160, 0.7),
                    ("Weekly free rewards remaining: 2", 120, 560, 0.6), ("Give Up", 260, 640, 0.75),
                    ("Claim (1x)", 590, 640, 0.75), ("Claim (2x)", 920, 640, 0.75)]
    rp = menu(redeem_lines)
    assert (rp.state == "redeem_popup" and near(rp.give_up_pos, 310, 630) and near(rp.claim_1x_pos, 650, 630)
            and near(rp.claim_2x_pos, 980, 630)), f"Check-In Incentives popup: {rp}"
    rp1 = menu(redeem_lines[:3] + [("Give Up", 400, 640, 0.75), ("Claim (1x)", 760, 640, 0.75)])
    assert rp1.state == "redeem_popup" and rp1.claim_2x_pos is None and near(rp1.claim_1x_pos, 820, 630), f"1x only: {rp1}"
    topup = menu([("Check-In Incentives", 480, 70, 0.9), ("Replenish Vitality", 500, 200, 0.9), ("Exchanges: 1", 520, 450, 0.7),
                  ("Cancel", 420, 640, 0.8), ("Confirm", 780, 640, 0.8)])
    assert topup.state == "stamina_topup" and topup.click_pos is None and topup.confirm_pos is None, f"Top-up: {topup}"

    # 5. Real card pick: title + tip + Refresh/Confirm buttons -> Confirm is the target.
    card = menu([("Select Catalysts", 60, 50, 0.9), ("Select 1 Catalyst.", 480, 120, 0.8),
                 ("Refresh", 800, 665, 0.8), ("Confirm", 1060, 665, 0.85)])
    assert card.state == "card_select" and near(card.confirm_pos, 1110, 655), f"Card select: {card}"
    assert card.confirm_visible and not card.confirm_enabled, f"Dark Confirm read as lit: {card.detail}"
    assert HilbertVision._find_button([OcrBox("FConfirm", 1, 0.894, 0.916, 0.86, 0.9, 0.93, 0.93)], ("confirm",)), "FConfirm"
    tip = menu([("Catalysts Obtained", 440, 200, 1.1), ("Click anywhere to close.", 430, 650, 0.8)])
    assert tip.state == "dismiss", f"Reward tip: {tip}"
    pause = menu([("Leave for Now", 520, 300, 0.9), ("End and Tally", 520, 380, 0.9), ("Settings", 520, 460, 0.9)])
    assert pause.state == "pause_menu" and pause.click_pos is None, f"Pause menu: {pause}"

    # 6. Exploration HUD fractions ("Progress 2/8", "Floor 1/12", "Room 2/8") are not a battle.
    hud = vis.classify(ui([("Progress", 40, 110, 0.7), ("2/8", 40, 150, 0.9), ("Floor 1/12", 40, 200, 0.7),
                           ("Room 2/8", 40, 240, 0.7)], bg=base), cursor_visible=False)
    assert hud.state != "battle", f"Exploration HUD taken for a battle: {hud}"

    # 6b. Real door frames from the 16:27 live run (work/hilbert/real/, gitignored): the shop room's door label, far,
    #     close and with the OS cursor showing in the world. Expected x = the label's centre in the snapshot boxes.
    real_doors = {"door_far": 0.419, "door_close": 0.46, "door_cursor": 0.468}
    tested_doors = 0
    for name, label_x in real_doors.items():
        path = FRAMES / f"hilbert/real/{name}.jpg"
        if not path.is_file():
            continue
        img = cv2.imread(str(path))
        for cur in (False, True):
            o = vis.classify(img, cursor_visible=cur)
            assert (o.state == "select_door" and not o.menu and o.door and o.door.kind == "shop"
                    and abs(o.door.nx - label_x) < 0.04), f"{name} cursor={cur}: {o.state} {o.door} | {o.ocr}"
        tested_doors += 1

    # 6c. Door labels in priority order: Boss > Battle > Event > Shop > Elite (Elite before Event/Shop if allowed).
    hud = [("Progress", 40, 90, 0.6), ("Select a room door to enter.", 30, 205, 0.5)]
    multi = vis.classify(ui(hud + [("Supplies Shop", 300, 240, 0.6), ("Battle", 620, 225, 0.6),
                                   ("Boss Battle", 950, 215, 0.6)], bg=base), cursor_visible=False)
    assert multi.state == "select_door" and multi.door and multi.door.kind == "boss", f"Multi-door: {multi}"
    assert abs(multi.door.nx * 1280 - 1000) < 60, f"Boss label position: {multi.door}"
    shop_room = ui(hud + [("Battle", 900, 225, .6)], bg=base)
    scales = cv2.resize(cv2.imread(str(TEMPLATE_DIR / "h-shop.png")), None, fx=.5, fy=.5,
                        interpolation=cv2.INTER_AREA)
    h, w = scales.shape[:2]
    shop_room[200:200+h, 650:650+w] = scales
    shop_room[202+h:204+h, 650:650+w] = 255
    assert vis.find_door_labels(shop_room)[0][0].kind == "battle"
    vis.search_shop = True
    found = vis.classify(shop_room)
    assert found.door and found.door.kind == "shop" and not any(map(is_clerk_label, found.boxes)), found
    vis.leaving_shop = "10/12"
    assert vis.classify(shop_room).door.kind == "battle"
    vis.search_shop, vis.leaving_shop = False, ""
    elite = ui(hud + [("Elite Battle", 330, 240, 0.6), ("Supplies Shop", 900, 240, 0.6)], bg=base)
    assert vis.classify(elite).door.kind == "shop", "Elite door taken while avoiding elites"
    assert vis.classify(elite, prefer_safe_doors=False).door.kind == "elite", "Elite door not taken when allowed"
    # Before the room's event the doors are locked: "Interact with the target..." never heads for a door.
    target = vis.classify(ui([("Interact with the target to start battling.", 20, 205, 0.4),
                              ("Battle", 620, 225, 0.6)], bg=base))
    assert target.state != "select_door", f"Door chosen before the room's battle: {target}"
    event_room = ui([("Progress 7/12", 20, 150, .65),
                     ("Interact with the target to start a random event.", 20, 205, .45)])
    table = vis.classify(ui([("andom event", 240, 30, .8)], bg=event_room))
    assert table.state == "approach_hourglass" and table.beacon and table.beacon.kind == "event", table
    assert table.beacon.ny < .04, table
    # After walking past the boss hourglass, only the party portrait and blue hair may be visible.
    room = ui([("Progress 12/12", 20, 150, .65),
               ("Interact with the target to start battling.", 20, 205, .55)])
    room[480:540, 145:185] = (0, 0, 255)
    assert vis.find_hourglass_beacon(room) is None, "Party portrait mistaken for a beacon"
    room[280:370, 400:445] = (255, 190, 40)
    lost = vis.classify(room)
    assert lost.progress == "12/12" and lost.state == "find_target" and lost.beacon is None, lost
    boss = vis.classify(ui([("Boss Battle", 780, 220, .8)], bg=room))
    assert boss.progress == "12/12" and boss.state == "approach_hourglass", boss
    assert boss.beacon and boss.beacon.kind == "boss" and near((boss.beacon.nx, boss.beacon.ny), 850, 210), boss

    # The shop clerk's F prompt "Purchase" is a start prompt only while the runner wants that room's shop.
    clerk = ui([("Select a room door to enter.", 30, 205, 0.5), ("Purchase", 700, 400, 0.7)], bg=base)
    assert vis.classify(clerk, shop_prompt=True).interact_label == "purchase", "Clerk prompt missed"
    assert vis.classify(clerk).state != "start_prompt", "Clerk prompt taken after the shop was done"

    # 6d. Multi-option F prompt (clerk: "Restore HP" above "Purchase"): the wanted row and its place in the stack.
    stack = ui([("Select a room door to enter.", 30, 205, 0.5), ("Restore HP", 700, 420, 0.7), ("Purchase", 700, 470, 0.7)],
               bg=base)
    o = vis.classify(stack, shop_prompt=True)
    assert (o.state, o.interact_label, o.prompt_index, o.prompt_count) == ("start_prompt", "purchase", 1, 2), f"Stack: {o}"
    stacked_purchase = o
    floating = ui([("Select a room door to enter.", 30, 205, 0.5), ("Restore HP", 600, 320, 0.7),
                   ("Purchase", 720, 420, 0.7)], bg=base)
    single = vis.classify(floating, shop_prompt=True)
    assert (single.state, single.interact_label, single.prompt_index, single.prompt_count) == (
        "start_prompt", "purchase", 0, 1), f"Floating table label: {single}"
    assert vis.classify(stack).state != "start_prompt", "Restore HP taken outside a rest room"
    # Rest and last rooms: the NPC's prompt when it shows, else look for the NPC; never a door or the hourglass.
    heal = [("Progress 9/12", 30, 150, 0.5), ("Interact to heal.", 30, 205, 0.5)]
    o = vis.classify(ui(heal + [("Restore HP", 700, 450, 0.7)], bg=base))
    assert (o.state, o.interact_label, o.progress) == ("start_prompt", "restore hp", "9/12"), f"Rest room prompt: {o}"
    assert vis.classify(ui(heal, bg=base)).state == "find_target", "Rest room without its prompt"
    fin = [("Interact to finish this run", 20, 200, 0.45), ("and tally the results.", 20, 222, 0.45)]
    o = vis.classify(ui(fin + [("Check Out", 700, 450, 0.7)], bg=base))
    assert (o.state, o.interact_label) == ("start_prompt", "check out"), f"Check Out prompt: {o}"
    assert vis.classify(ui(fin, bg=base)).state == "find_target", "Last room without its prompt"
    # Across the boss hall even tiny pictograms need a luminous caption.
    for kind, h in (("exit", 8), ("gift", 9)):
        ref = cv2.imread(str(TEMPLATE_DIR / f"h-{kind}.png"), cv2.IMREAD_GRAYSCALE)
        w = round(ref.shape[1] * h / ref.shape[0])
        tiny = np.zeros_like(base)
        tiny[200:200+h, 500:500+w] = cv2.resize(ref, (w, h), interpolation=cv2.INTER_AREA)[:, :, None]
        assert vis.final_beacon(tiny, kind == "gift", fast=True) is None
        tiny[202+h:204+h, 500:512] = 255
        marker = vis.final_beacon(tiny, kind == "gift", fast=True)
        assert marker and marker.height_720 == round(3.65 * h) and abs(marker.nx - .395) < .01, marker
    # Distant text on either side of a 4K frame, outside the tiles' overlap.
    for x in (1210, 2810):
        distant = np.zeros((2160, 3840, 3), np.uint8)
        cv2.putText(distant, "Check Out", (x, 540), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 3, cv2.LINE_AA)
        marker = vis.final_beacon(distant, False)
        assert marker and marker.kind == "lobby" and abs(marker.nx - (x + 100) / 3840) < .01, marker
    # Grayscale room with a floating nameplate only, no template or blue hologram.
    for label, redeem in (("Check Out", False), ("Check-In Incentives", True)):
        plate = ui([("Progress 12/12", 25, 100, .6), (label, 760, 180, .8)])
        plate = cv2.cvtColor(cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
        assert vis.final_beacon(plate, redeem, fast=True) is None
        marker = vis.final_beacon(plate, redeem)
        width = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, .8, 2)[0][0]
        assert marker and marker.kind in (("reward",) if redeem else ("lobby", "exit")), marker
        assert abs(marker.nx - (760 + width / 2) / 1280) < .02 and abs(marker.ny - .24) < .02, marker
    # Room 12/12: its optional bonus-challenge door is no next door, in a door search too (the lock from room 11).
    bonus = ui(fin + [("(Optional) Select a room door to enter,", 20, 266, 0.4), ("and take on a bonus challenge.", 20, 286, 0.4),
                      ("Battle", 620, 225, 0.6)], bg=base)
    for ds in (False, True):
        o = vis.classify(bonus, door_search=ds)
        assert o.state == "find_target" and o.final_room and o.door is None, f"Bonus door taken (door_search={ds}): {o}"
    o = vis.classify(ui([("(Optional) Select a room door to enter,", 20, 205, 0.4), ("and take on a bonus challenge.", 20, 225, 0.4),
                         ("Battle", 620, 225, 0.6)], bg=base))
    assert o.state == "find_target" and o.final_room, f"Bonus line alone: {o}"
    # Mid-run Elite room (e.g. 5/12): optional Vitality chest alongside "Select a room door to enter." must stay in
    # door selection (never final_room or target_mode), and must not claim the mid-route chest.
    mid_elite = ui([("Progress", 30, 120, 0.5), ("5/12", 30, 150, 0.5), ("Select a room door to enter.", 20, 205, 0.45),
                    ("(Optional) Use Vitality to receive", 20, 228, 0.42), ("rewards.", 20, 248, 0.42),
                    ("Combat", 620, 225, 0.6)], bg=base)
    for ds in (False, True):
        o = vis.classify(mid_elite, door_search=ds, redeem=True)
        assert (o.state == "select_door" and not o.final_room and o.objective == "door"
                and o.door and o.door.kind == "battle"), f"Mid-run elite Vitality line (ds={ds}): {o}"
    # The Check-In Incentives prompt: taken first while the runner wants it (Check Out held back), else never; in a
    # stack with Check Out the wanted row's index.
    inc = ui(fin + [("Check-In Incentives", 700, 420, 0.7), ("Check Out", 700, 470, 0.7)], bg=base)
    o = vis.classify(inc, redeem=True)
    assert (o.state, o.interact_label, o.prompt_index, o.prompt_count) == ("start_prompt", "incentives", 0, 2), f"Redeem: {o}"
    o = vis.classify(inc)
    assert (o.state, o.interact_label, o.prompt_index, o.prompt_count) == ("start_prompt", "check out", 1, 2), f"No redeem: {o}"
    o = vis.classify(ui(fin + [("Check Out", 700, 450, 0.7)], bg=base), redeem=True)
    assert o.state == "find_target" and o.final_room, f"Check Out taken before the incentives: {o}"

    # 6e. Random Event panel (UMG_WP_AdventurePanel_V2): options column on the right, dialogue at the bottom centre.
    ev = menu([("Random Event", 60, 50, 0.9), ("Progress", 40, 120, 0.6), ("Accept the deal", 930, 340, 0.7),
               ("Walk away", 950, 410, 0.7), ("The clerk leans closer and smiles.", 330, 630, 0.7)])
    assert ev.state == "event" and near(ev.click_pos, 1020, 335), f"Event option: {ev}"
    ev2 = menu([("Random Event", 60, 50, 0.9), ("The clerk leans closer and smiles.", 330, 630, 0.7)])
    assert ev2.state == "event" and ev2.click_pos == EVENT_DIALOGUE_XY, f"Event dialogue: {ev2}"

    # 6f. Reward cards (UMG_WP_WPRR_*: centres x 0.30/0.50/0.70): gold beats purple and blue; a higher Lv. wins.
    def cards_screen(title: str, hues: tuple, levels: tuple = ()) -> np.ndarray:
        img = ui([(title, 60, 50, 0.9), ("Confirm", 1060, 665, 0.85)])
        for i, cx in enumerate(CARD_SLOTS_X):
            x0, x1 = int((cx - 0.065) * 1280), int((cx + 0.065) * 1280)
            cv2.rectangle(img, (x0, 160), (x1, 490), (52, 48, 46), -1)
            if hues[i] is not None:
                glow = cv2.cvtColor(np.uint8([[[hues[i], 200, 225]]]), cv2.COLOR_HSV2BGR)[0, 0].tolist()
                cv2.rectangle(img, (x0 + 6, 380), (x1 - 6, 430), glow, -1)
            if levels:
                cv2.putText(img, f"Lv. {levels[i]}", (x0 + 30, 205), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (235, 225, 200), 2, cv2.LINE_AA)
        return img

    bless = vis.classify(cards_screen("Select Privilege Cards", (109, 133, 18)), cursor_visible=True)
    assert bless.state == "card_select" and [c.tier for c in bless.cards] == [2, 3, 4], f"Card tiers: {bless}"
    assert best_reward(bless.cards).slot == 3, f"Gold card not picked: {bless.cards}"
    gems = vis.classify(cards_screen("Select Catalysts", (None, None, None), (1, 3, 2)), cursor_visible=True)
    assert [c.level for c in gems.cards] == [1, 3, 2] and best_reward(gems.cards).slot == 2, f"Catalyst levels: {gems}"
    assert best_reward([RewardCard(1, 3, 0), RewardCard(2, 3, 0), RewardCard(3, 2, 0)]).slot == 1, "Tie not kept on key 1"

    # 6g. Catalyst Shop (UMG_WP_WantedPosterGemShop: same right pane as the Store, buy button "Confirm"): catalysts with
    #     "Lv. N", prices, Sold Out, the balance and an enabled Confirm.
    def put_c(img: np.ndarray, text: str, cx: float, cy: float, sc: float = 0.6, col=(235, 225, 200)) -> None:
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, sc, 2)
        cv2.putText(img, text, (int(cx * 1280 - tw / 2), int(cy * 720 + th / 2)), cv2.FONT_HERSHEY_SIMPLEX, sc, col, 2, cv2.LINE_AA)

    gem_img = ui([("Catalyst Shop", 60, 50, 0.9), ("View Path", 900, 120, 0.6)])
    for (name, price, lv, cx, sold) in (("Iron Core", "180", 2, 0.10, False), ("Fire Quartz", "126", 1, 0.26, True),
                                        ("Raw Mercury", "126", 3, 0.42, False)):
        put_c(gem_img, f"Lv. {lv}", cx, 0.27)
        if sold:
            put_c(gem_img, "Sold Out", cx, 0.36)
        put_c(gem_img, name, cx, 0.41, 0.55)
        put_c(gem_img, price, cx, 0.45)
    put_c(gem_img, "400", 0.876, 0.056)
    put_c(gem_img, "180", 0.86, 0.845)
    cv2.rectangle(gem_img, (int(0.80 * 1280), int(0.89 * 720)), (int(0.93 * 1280), int(0.945 * 720)), (205, 225, 235), -1)
    put_c(gem_img, "Confirm", 0.866, 0.917, 0.7, (30, 30, 30))
    gs = vis.classify(gem_img, cursor_visible=True)
    gscan = gs.shop
    assert gs.state == "shop" and gscan.balance == 400 and gscan.buy_enabled and gscan.selected_price == 180, f"Gem shop: {gscan}"
    assert sorted((c.price, c.level, c.sold_out) for c in gscan.cards) == [(126, 1, True), (126, 3, False), (180, 2, False)], \
        f"Gem shop cards: {gscan.cards}"
    assert pick_card(gscan.cards, 400).price == 180 and pick_card(gscan.cards, 150).level == 3, "Catalyst pick order"
    # "Doubled Chips" (+50% vouchers) goes before every gold card it can afford.
    dc = [ShopCard("Venator Archer", 504, 4, 0, False, 0.1, 0.5), ShopCard("Doubled Chips", 210, 3, 0, False, 0.2, 0.5)]
    assert pick_card(dc, 764).name == "Doubled Chips" and pick_card(dc, 200) is None, "Doubled Chips not first"

    # 7. Real 1440p battle frame from the user's recording -> battle.
    real_f = FRAMES / "combat/real_frames/f_0001.jpg"
    if real_f.is_file():
        obs_real = vis.classify(cv2.imread(str(real_f)), cursor_visible=False)
        assert obs_real.state == "battle", f"Real combat frame misclassified: {obs_real}"

    # 7b. Live run 19:00 (work/hilbert/real/: gitignored copies of its work/hilbert/live/snaps).
    real_dir, regress, anim_obs = FRAMES / "hilbert/real", [], None

    def real_img(name: str) -> np.ndarray | None:
        path = real_dir / name
        return cv2.imread(str(path)) if path.is_file() else None

    img = real_img("door_combat.jpg")  # 185940: the first room's battle door, labelled "Combat", far left under the HUD
    if img is not None:
        for cur in (False, True):
            for ds in (False, True):
                o = vis.classify(img, cursor_visible=cur, door_search=ds)
                assert (o.state == "select_door" and o.door and o.door.kind == "battle" and abs(o.door.nx - 0.045) < 0.02
                        and o.objective == "door" and o.progress == "1/12"), f"door_combat cur={cur} ds={ds}: {o} | {o.ocr}"
        calls: list[int] = []
        ocr_region = vis.ocr_region
        vis.ocr_region = lambda *a, **k: calls.append(1) or ocr_region(*a, **k)
        try:
            vis.classify(img, door_search=True)
            fast = len(calls)
            calls.clear()
            vis.classify(img)
            full = len(calls)
        finally:
            del vis.ocr_region
        assert fast <= 2 < full, f"Door search OCR calls: cleared room {fast}, normal {full}"
        regress.append(f"Combat door x 0.045 ({fast} vs {full} OCR calls)")
    img = real_img("room1_wall.jpg")  # 185830: behind a pillar by blue wall sconces; objective read "roomdoor"
    if img is not None:
        for cur in (False, True):
            o = vis.classify(img, cursor_visible=cur)
            assert o.state == "select_door" and o.objective == "door" and o.progress == "1/12", f"room1_wall cur={cur}: {o}"
        regress.append("sconce wall -> door search")
    img = real_img("memento_obtained.jpg")  # 190244: a Memento naming the "Hospitality Voucher" + "Click anywhere to close."
    if img is not None:
        o = vis.classify(img, cursor_visible=True)
        assert o.state == "dismiss" and o.click_pos, f"Mementos Obtained: {o.state} {o.detail}"
        regress.append("Mementos Obtained -> dismiss")
    img = real_img("event_enter.jpg")  # 190232: walking into the event room, HUD faded; cursor hidden: the world, no click
    if img is not None:
        o = vis.classify(img)
        assert not o.menu and o.state != "event", f"Event room entrance: {o}"
    # Confirm lit only once a card is selected (230957, "FConfirm"); dark (231225); hidden mid-animation (231127).
    for name, lit, shown in (("card_confirm_on.jpg", True, True), ("card_confirm_off.jpg", False, True),
                             ("card_hidden.jpg", False, False)):
        img = real_img(name)
        if img is None:
            continue
        o = vis.classify(img, cursor_visible=True)
        assert (o.state, o.confirm_enabled, o.confirm_visible) == ("card_select", lit, shown), f"{name}: {o.detail}"
        assert not lit or near(o.confirm_pos, 1145, 660), f"{name}: FConfirm not read: {o.confirm_pos}"
        regress.append(f"{name} Confirm {'lit' if lit else 'shown' if shown else 'hidden'}")
    for name, slot in (("card_settled.jpg", 1), ("card_anim.jpg", 2), ("card_privilege_anim.jpg", 1)):
        img = real_img(name)  # 185609 settled, 185645 flying in ("Lv. 1 > Lv. 2" in the middle), 190414 Privilege Cards
        if img is None:
            continue
        o = vis.classify(img, cursor_visible=True)
        assert o.state == "card_select" and best_reward(o.cards).slot == slot, f"{name}: {o.state} {o.cards}"
        anim_obs = o if name == "card_anim.jpg" else anim_obs
        regress.append(f"{name} slot {slot}")

    # 8. Runner actions: shops get Esc then the close button, card picks the key then F once Confirm is lit.
    sleep, live = time.sleep, Path(tempfile.mkdtemp())
    runner = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
    clicks: list[tuple[float, float]] = []
    keys: list[str] = []
    walks: list[str] = []
    runner._click_norm = lambda rect, nx, ny: clicks.append((round(nx, 3), round(ny, 3)))
    runner._press = keys.append
    runner._walk_burst = lambda duration, key="w": walks.append(key)
    time.sleep = lambda s: None
    try:
        rect = (0, 0, 1280, 720)
        runner.auto_shop = False  # --skip-shop
        for _ in range(3):
            runner._act_on_observation(HilbertObservation("shop", menu=True), 0, rect)
        assert keys == ["esc", "esc"] and clicks == [SHOP_CLOSE_XY], f"Shop actions: {keys} {clicks}"
        keys.clear(), clicks.clear()
        runner.auto_shop = True
        runner._act_on_observation(HilbertObservation("start_prompt", interact_label="start battle"), 0, rect)
        assert not runner._shop_done and keys == ["f"], "New room did not re-arm the shop"
        assert runner._battle_intro_until > time.monotonic()
        keys.clear()

        # Shopping against a simulated Store: best quality first, card then Purchase once the game enables it, never
        # Purchase when the game would not sell, a look below the fold, then Esc when nothing is affordable.
        buy_xy = (0.866, 0.917)

        def shop_run(views: dict[int, list[ShopCard]], vouchers: int) -> dict:
            """Run the runner against a shop whose list shows views[0] (top) or views[1] (scrolled down)."""
            game: dict = {"vouchers": vouchers, "sel": None, "bought": [], "scrolls": [], "view": 0}

            def shop_obs() -> HilbertObservation:
                sel = game["sel"]
                ok = sel is not None and not sel.sold_out and sel.price <= game["vouchers"]
                cards = [dataclasses.replace(c) for c in views[game["view"]]]
                return HilbertObservation("shop", menu=True,
                                          shop=ShopScan(game["vouchers"], cards, sel.price if ok else None, buy_xy, ok))

            def shop_click(rect, nx, ny, *, spending=False) -> None:
                assert spending == ((nx, ny) == buy_xy)
                if (nx, ny) == buy_xy:
                    sel = game["sel"]
                    assert sel and not sel.sold_out and sel.price <= game["vouchers"], f"Purchase while not for sale: {sel}"
                    game["vouchers"] -= sel.price
                    if sel.name == "Doubled Chips":
                        game["vouchers"] = game["vouchers"] * 3 // 2
                    sel.sold_out = True
                    game["bought"].append(sel.name)
                else:
                    game["sel"] = next(c for c in views[game["view"]] if (c.nx, c.ny) == (nx, ny))

            def shop_scroll(rect, notches) -> None:
                game["scrolls"].append(notches)
                game["view"], game["sel"] = (1 if notches < 0 else 0), None

            runner._click_norm, runner._scroll = shop_click, shop_scroll
            for _ in range(60):
                runner._act_on_observation(shop_obs(), 0, rect)
                if keys:
                    break
            runner._act_on_observation(HilbertObservation("select_door"), 0, rect)
            return game

        def store_top() -> list[ShopCard]:
            return [ShopCard("Sunset Shores", 84, 2, 0, False, 0.24, 0.79), ShopCard("Glass Doll", 126, 3, 0, False, 0.06, 0.79),
                    ShopCard("Overprotection", 252, 4, 0, False, 0.06, 0.56), ShopCard("Fire Quartz", 126, 1, 1, True, 0.06, 0.30),
                    ShopCard("Venator Archer", 504, 4, 0, False, 0.15, 0.56)]

        top = store_top()
        game = shop_run({0: top, 1: top}, 764)
        assert game["bought"] == ["Venator Archer", "Overprotection"] and game["vouchers"] == 8, f"Bought: {game}"
        assert keys == ["esc"] and runner.items_bought == 2 and game["scrolls"], f"Shop exit: {keys} {game}"
        assert runner._shop_done and runner._shop_visit is None, "Shop not marked done after leaving"
        # Two shop rooms in a row: only "Progress N/M" tells them apart.
        runner._act_on_observation(HilbertObservation("select_door", progress="9/12"), 0, rect)
        assert runner._shop_done, "Shop re-armed without a new room"
        runner._act_on_observation(HilbertObservation("select_door", progress="10/12"), 0, rect)
        assert not runner._shop_done and runner._last_progress == "10/12", "New room (Progress 10/12) did not re-arm the shop"
        # "Doubled Chips" below the fold: the runner looks down first and buys it before the gold cards.
        keys.clear()
        memento = [ShopCard("Doubled Chips", 210, 3, 0, False, 0.10, 0.60), ShopCard("Lucky Coin", 84, 2, 0, False, 0.24, 0.60)]
        dgame = shop_run({0: store_top(), 1: memento}, 764)
        assert dgame["scrolls"][0] < 0 and dgame["bought"][:2] == ["Doubled Chips", "Venator Archer"], f"Doubled Chips: {dgame}"
        assert keys == ["esc"], f"Doubled Chips shop exit: {keys}"
        # Catalyst Shop: catalysts only (one grey quality), dearer first, then the higher level; Esc when broke.
        keys.clear()
        runner._battle_intro_until = 0.
        runner._act_on_observation(HilbertObservation("start_prompt", interact_label="start event"), 0, rect)
        assert keys == ["f"] and runner._battle_intro_until <= time.monotonic()
        keys.clear()
        cat = [ShopCard("Iron Core", 180, 1, 2, False, 0.10, 0.40), ShopCard("Raw Mercury", 126, 1, 3, False, 0.26, 0.40),
               ShopCard("Fire Quartz", 126, 1, 1, False, 0.42, 0.40)]
        cgame = shop_run({0: cat, 1: cat}, 320)
        assert cgame["bought"] == ["Iron Core", "Raw Mercury"] and keys == ["esc"], f"Catalyst Shop: {cgame} {keys}"
        assert runner.vouchers == 14, f"Voucher status: {runner.vouchers}"
        runner._click_norm = lambda rect, nx, ny, **kw: clicks.append((round(nx, 3), round(ny, 3)))
        keys.clear()
        # Card picks, keyboard first: the first frame waits for the cards to settle; then the best card's key (no click:
        # the OS cursor stays put); F once Confirm is lit; nothing at all while the screen closes (Confirm hidden).
        def card_obs(lit: bool, shown: bool = True, cards: tuple = ()) -> HilbertObservation:
            return HilbertObservation("card_select", menu=True, ocr="select catalysts", cards=list(cards),
                                      confirm_enabled=lit, confirm_visible=shown, confirm_pos=CARD_CONFIRM_XY if shown else None)

        runner._act_on_observation(card_obs(False), 0, rect)
        assert keys == [] and clicks == [], f"Card pick during the fly-in: {keys} {clicks}"
        runner._act_on_observation(card_obs(False), 0, rect)
        assert keys == ["1"] and clicks == [], f"Card key: {keys} {clicks}"
        runner._act_on_observation(card_obs(True), 0, rect)
        assert keys == ["1", "f"] and clicks == [], f"Confirm by F once lit: {keys} {clicks}"
        tries = runner._card_tries
        for _ in range(4):  # the picked card flies off, Confirm hidden: no retry, no try counted
            runner._act_on_observation(card_obs(False, shown=False), 0, rect)
        assert keys == ["1", "f"] and clicks == [] and runner._card_tries == tries, f"Closing hold: {keys} {clicks}"
        # A second set flies in (Confirm back): a new screen, the first pick counted.
        set2 = (RewardCard(1, 2, 0), RewardCard(2, 4, 0), RewardCard(3, 2, 0))
        runner._act_on_observation(card_obs(False, cards=set2), 0, rect)
        assert runner.cards_picked == 1 and keys == ["1", "f"], f"New set: {runner.cards_picked} {keys}"
        runner._act_on_observation(card_obs(False, cards=set2), 0, rect)
        assert keys[-1] == "2" and clicks == [], f"New set, gold card: {keys} {clicks}"
        # A key that did not light Confirm (gamepad input device?): the next try clicks the card too.
        runner._act_on_observation(card_obs(False, cards=set2), 0, rect)
        assert keys[-1] == "2" and clicks == [(CARD_SLOTS_X[1], CARD_CLICK_Y)], f"Card click fallback: {keys} {clicks}"
        runner._act_on_observation(card_obs(True, cards=set2), 0, rect)
        assert keys[-1] == "f", f"Second set Confirm: {keys}"
        runner._act_on_observation(card_obs(True, cards=set2), 0, rect)  # Confirm still lit right after F: wait
        assert keys[-1] == "f" and len(clicks) == 1, f"Confirm re-sent too early: {keys} {clicks}"
        runner._card_confirmed_at -= CARD_CONFIRM_RETRY_S  # ... and 2 s later: F did not take, click Confirm
        runner._act_on_observation(card_obs(True, cards=set2), 0, rect)
        assert clicks[-1] == CARD_CONFIRM_XY and keys.count("f") == 2, f"Confirm retry: {keys} {clicks}"
        runner._act_on_observation(HilbertObservation("select_door", door=None), 0, rect)
        assert runner.cards_picked == 2 and runner._card_closing_until == 0.0, "Card not counted once the screen closed"
        keys.clear(), clicks.clear()
        runner._act_on_observation(bless, 0, rect)
        runner._act_on_observation(bless, 0, rect)
        assert keys == ["3"] and clicks == [], f"Gold card (slot 3) not picked: {keys} {clicks}"
        runner._act_on_observation(HilbertObservation("select_door"), 0, rect)
        if anim_obs is not None:  # real frame: Lv. 2 in the middle; Confirm dark
            keys.clear(), clicks.clear()
            runner._card_waited = True
            runner._act_on_observation(anim_obs, 0, rect)
            assert keys == ["2"] and clicks == [], f"card_anim: {keys} {clicks}"
            runner._act_on_observation(HilbertObservation("select_door"), 0, rect)
        # Reward tips (and the Catalyst bonus' "Click anywhere to close."): one click after ~1 s, never F.
        keys.clear(), clicks.clear()
        tip_obs = HilbertObservation("dismiss", "Reward tip", menu=True, click_pos=(0.50, 0.86))
        runner._act_on_observation(tip_obs, 0, rect)
        assert clicks == [] and keys == [], f"Tip clicked before it settled: {clicks}"
        runner._dismiss_since -= DISMISS_SETTLE_S
        runner._act_on_observation(tip_obs, 0, rect)
        runner._act_on_observation(tip_obs, 0, rect)
        assert clicks == [(0.5, 0.86)] and keys == [], f"Tip: {clicks} {keys}"
        runner._act_on_observation(HilbertObservation("select_door"), 0, rect)

        # Last room, Spend Vitality on: Claim (2x); the top-up it opens (not enough Vitality) is closed with Esc, never
        # confirmed; Claim (1x); a top-up again: no more claims, Give Up.
        def at(pos: tuple[float, float]) -> tuple[float, float]:
            return round(pos[0], 3), round(pos[1], 3)

        keys.clear(), clicks.clear()
        runner.spend_vitality = True
        runner._act_on_observation(rp, 0, rect)
        assert clicks == [at(rp.claim_2x_pos)] and keys == [], f"Claim (2x): {clicks} {keys}"
        runner._act_on_observation(topup, 0, rect)
        assert keys == ["esc"] and len(clicks) == 1 and runner._redeem_pending, f"Top-up after 2x: {keys} {clicks}"
        runner._act_on_observation(rp, 0, rect)
        assert clicks[-1] == at(rp.claim_1x_pos), f"Claim (1x) after the 2x top-up: {clicks}"
        runner._last_esc -= 2.0
        runner._act_on_observation(topup, 0, rect)
        assert keys == ["esc", "esc"] and not runner._redeem_pending, f"Top-up after 1x: {keys}"
        runner._act_on_observation(rp, 0, rect)
        assert clicks[-1] == at(rp.give_up_pos) and len(clicks) == 3, f"Give Up when short of Vitality: {clicks}"
        # Enough Vitality: Claim (2x), the reward tip ends it; one claim per run, a later popup gets Give Up.
        rr = HilbertRunner(no_game=True, dry_run=True, live_dir=live, spend_vitality=True)
        rc: list[tuple[float, float]] = []
        rk: list[str] = []
        rr._click_norm, rr._press = (lambda rect, nx, ny, **kw: rc.append((round(nx, 3), round(ny, 3)))), rk.append
        rr._act_on_observation(rp1, 0, rect)  # no 2x button (rate 1): 1x
        assert rc == [at(rp1.claim_1x_pos)], f"Claim (1x) only: {rc}"
        rr._act_on_observation(rp1, 0, rect)  # the game is still working on it: no second click
        assert len(rc) == 1, f"Claim clicked twice: {rc}"
        rr._act_on_observation(HilbertObservation("dismiss", "Reward tip", menu=True, click_pos=(0.5, 0.86)), 0, rect)
        assert not rr._redeem_pending, "Claim not marked done after its reward tip"
        rr._act_on_observation(rp, 0, rect)
        assert rc[-1] == at(rp.give_up_pos) and rk == [], f"Second claim in a run: {rc} {rk}"
        # Not found within REDEEM_SEARCH_S: Check Out after all.
        last = HilbertObservation("find_target", "Last room: find the Check-In Incentives", final_room=True)
        rr2 = HilbertRunner(no_game=True, dry_run=True, live_dir=live, spend_vitality=True)
        rr2._act_on_observation(last, 0, rect)
        assert rr2._redeem_pending and rr2._redeem_search_since, "Incentives search not started"
        rr2._redeem_search_since -= REDEEM_SEARCH_S + 1
        rr2._act_on_observation(last, 0, rect)
        assert not rr2._redeem_pending, "Incentives search never gave up"
        # Spend Vitality off: Give Up at once, nothing claimed.
        off = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
        oc: list[tuple[float, float]] = []
        off._click_norm = lambda rect, nx, ny: oc.append((round(nx, 3), round(ny, 3)))
        off._act_on_observation(rp, 0, rect)
        assert oc == [at(rp.give_up_pos)], f"Spend Vitality off: {oc}"
        for r in (rr, rr2, off):
            r._win_cap.close()
        runner.spend_vitality = False
        keys.clear(), clicks.clear()

        # Door lock: a cleared room stays in the door search (never the hourglass finder: blue sconces) until its
        # Progress moves on or its objective asks for a target; a door crossing (no HUD) is left alone.
        lock = runner._door_lock
        assert lock(HilbertObservation("select_door", objective="door", progress="1/12")).state == "select_door"
        o = lock(HilbertObservation("approach_hourglass", beacon=BeaconTarget(0.3, 0.4, 60, "blue"), progress="1/12"))
        assert o.state == "select_door" and o.beacon is None and runner._cleared == "1/12", f"Sconce beacon: {o}"
        assert lock(HilbertObservation("unknown", progress="1/12")).state == "select_door", "Objective typo left the search"
        assert lock(HilbertObservation("unknown")).state == "unknown", "Door crossing taken for the search"
        assert lock(HilbertObservation("unknown", menu=True, progress="1/12")).state == "unknown", "Menu taken for the search"
        o = lock(HilbertObservation("approach_hourglass", beacon=BeaconTarget(0.5, 0.4, 60, "blue"), progress="2/12",
                                    objective="target"))
        assert o.state == "approach_hourglass" and runner._cleared == "", f"New room still locked: {o}"
        lock(HilbertObservation("select_door", objective="door", progress="2/12"))
        assert lock(HilbertObservation("battle")).state == "battle" and runner._cleared == "", "Battle did not end the lock"
        # F-prompt stack: wheel up to the top, down to "Purchase" (row 2), then F.
        keys.clear()
        wheels: list[int] = []
        runner._wheel = wheels.append
        runner._shop_done = False
        before_purchase = time.monotonic()
        runner._act_on_observation(stacked_purchase, 0, rect)
        assert wheels == [2, -1] and keys == ["f"], f"Prompt stack: {wheels} {keys}"
        assert runner._check_shop_until >= before_purchase + 15.
        # Simulate foreground checks with all captures and actions intercepted.
        shop = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
        actions = []
        shop._press = shop._wheel = actions.append
        with (patch.object(shop, "no_game", False), patch.object(shop, "dry_run", False),
              patch.object(window, "is_foreground", return_value=True),
              patch.object(capture, "capture_screen_bgr", return_value=stack) as grab):
            for prompt, highlights, expected in (
                (stacked_purchase, [True], ["f"]),
                (stacked_purchase, [False, True], [2, -1, "f"]),
                (stacked_purchase, [False, False], [2, -1]),
                (single, [False], []),
            ):
                actions.clear()
                grab.reset_mock()
                with patch.object(shop.vision, "highlighted_purchase", side_effect=highlights):
                    shop._act_on_observation(prompt, 0, rect)
                assert actions == expected and grab.call_count == len(highlights), (highlights, actions)
        shop._win_cap.close()
        runner._act_on_observation(HilbertObservation("find_target", "Rest room: find the healer"), 0, rect)
        assert keys == ["f"], f"Keys while looking for the healer: {keys}"
        # Doors: walk when lined up, keep walking once the label scrolls off the top; stuck at a door: back off (S),
        # side-step toward the label's side; stuck at the hourglass: side-step only, never S.
        assert DOOR_Y0 == 0.0, "Door tiles must start at the top edge (close doors)"
        walks.clear(), keys.clear(), clicks.clear()
        assert runner._check_shop_until > time.monotonic(), "Failed purchase prompt must re-arm the clerk"
        # Room 7: a clipped table sign steers left, one missed frame continues, then scan again.
        event = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
        turns, bursts = [], []
        event._turn = turns.append
        event._walk_burst = lambda duration, key="w": bursts.append((key, duration))
        missing = HilbertObservation("find_target", "Scanning for event table", progress="7/12")
        event._act_on_observation(table, 0, rect)
        assert len(turns) == 1 and turns[0] < 0 and not bursts
        event._act_on_observation(missing, 0, rect)
        assert len(turns) == 1 and [k for k, _ in bursts] == ["w"] and .35 <= bursts[0][1] <= .45
        event._act_on_observation(missing, 0, rect)
        assert len(turns) == 2 and len(bursts) == 1
        event._act_on_observation(table, 0, rect)
        event._act_on_observation(HilbertObservation("find_target", progress="8/12"), 0, rect)
        assert len(turns) == 4 and len(bursts) == 1
        event._unstick()
        assert bursts[-1][0] in ("a", "d") and bursts[-1][1] == .42

        # Room 12: keep the heading through two missing frames, then resume scanning.
        final = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
        turns, bursts = [], []
        final._turn = turns.append
        final._walk_burst = lambda duration, key="w": bursts.append((key, duration))

        def room12(marker=None):
            final._act_on_observation(HilbertObservation("find_target", progress="12/12", final_room=True,
                                                        beacon=marker), 0, rect)

        room12(BeaconTarget(.38, .05, 99, "lobby"))
        assert not turns and [key for key, _ in bursts] == ["w"]
        bursts.clear()
        room12(BeaconTarget(.22, .24, 88, "lobby"))
        assert len(turns) == 1 and turns[0] < 0 and not bursts
        room12()
        assert len(turns) == 1 and [k for k, _ in bursts] == ["w"] and .55 <= bursts[0][1] <= .72
        side = final._strafe
        room12()
        assert len(turns) == 1 and [k for k, _ in bursts] == ["w", side, "w"] and final._strafe != side
        assert .35 <= bursts[1][1] <= .45 and .40 <= bursts[2][1] <= .52
        room12()
        assert len(turns) == 2 and len(bursts) == 3
        room12(BeaconTarget(.46, .24, 88, "lobby"))
        assert len(bursts) == 4 and bursts[-1][0] == "w" and .90 <= bursts[-1][1] <= 1.08
        room12(BeaconTarget(.46, .24, 96, "lobby"))
        assert len(bursts) == 5 and .45 <= bursts[-1][1] <= .58
        final._final_seen_at -= 3.5
        room12()
        assert len(turns) == 3 and len(bursts) == 5

        for last, duration in ((True, 2.0), (False, 1.0)):
            scan = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
            turns, bursts = [], []
            scan._turn = turns.append
            scan._walk_burst = lambda seconds, key="w": bursts.append((key, seconds))
            for _ in range(SCAN_STEPS + 1):
                scan._act_on_observation(HilbertObservation("find_target", final_room=last), 0, rect)
            assert turns == [SCAN_STEP] * SCAN_STEPS and bursts == [("w", duration)], (turns, bursts)

        # Room 10: eight search turns, a long approach, then the label clips and disappears.
        nav = HilbertRunner(no_game=True, dry_run=True, live_dir=live)
        nav._last_progress, nav._approach_kind = "9/12", "shop"
        turns, bursts = [], []
        nav._turn = turns.append
        nav._walk_burst = lambda duration, key="w": bursts.append((key, duration))

        def room10(boxes=(), door=None):
            nav._act_on_observation(HilbertObservation("select_door", progress="10/12", objective="door",
                                                      boxes=list(boxes), door=door), 0, rect)

        close_clerk = OcrBox("Supplies Shop", .95, .49, .08, .42, .06, .56, .10)
        started = time.monotonic()
        room10([close_clerk])
        assert not turns and [k for k, _ in bursts] == ["w"], "Walk straight to the close clerk"
        assert nav._check_shop_until >= started + 32.
        for _ in range(39):
            room10([close_clerk])
        assert nav._shop_sweep == 40 and nav._check_shop_until > time.monotonic()
        assert not turns and [k for k, _ in bursts] == ["w"] * 40

        nav._last_progress, nav._approach_kind = "9/12", "shop"
        bursts.clear()
        edge = OcrBox("upplies Shop", .91, .42, .02, .35, 0., .49, .04)
        assert is_clerk_label(dataclasses.replace(edge, cx=.19, text="supphes shop"))
        assert not is_clerk_label(dataclasses.replace(edge, cx=.19, cy=.15))
        assert not is_clerk_label(dataclasses.replace(edge, text="Restore HP"))
        room10(door=DoorTarget("shop", .52, .33, .9, 20))
        assert nav._shop_turns == 0 and not turns and [k for k, _ in bursts] == ["w"] and nav._clerk_aligned
        for _ in range(8):
            room10()
        bursts.clear()
        for _ in range(10):
            room10([dataclasses.replace(edge, text="Supplies Shop", cy=.32)])
        room10([edge])
        room10()
        room10()
        assert nav._check_shop_until > time.monotonic() and nav._shop_turns == len(turns) == 8
        assert [k for k, _ in bursts] == ["w"] * 13 and all(.45 <= t <= .58 for _, t in bursts[:10])
        assert .15 <= bursts[10][1] <= .22 and all(.28 <= t <= .38 for _, t in bursts[-2:])
        room10()
        assert len(turns) == 9 and len(bursts) == 13, "Clerk momentum must stop after two steps"

        # A corrected heading hides the sign. Recheck once, then move without scanning.
        nav._check_shop_until = 0.
        for y, expected in ((.33, ["d", "w"]), (.33, ["a", "w"]), (.24, ["s", "d"])):
            turns.clear(), bursts.clear()
            nav._door_searches = 4
            room10(door=DoorTarget("battle", .58, y, .99, 0))
            room10()
            assert len(turns) == 1 and not bursts and nav._door_searches == 4 and nav.vision._sweep == 2
            room10()
            assert len(turns) == 1 and [k for k, _ in bursts] == expected, (turns, bursts)
        for nx, ny in ((.343, .12), (.395, .14), (.400, .14), (.460, .16), (.448, .16)):
            turns.clear()
            bursts.clear()
            room10(door=DoorTarget("battle", nx, ny, .99, 0))
            if nx == .448:
                assert [k for k, _ in bursts] == ["w"] and nav._door_aligned, (nx, turns, bursts)
            else:
                assert not bursts and turns and not nav._door_aligned, (nx, turns, bursts)
                assert (turns[0] < 0) == (nx < .405), (nx, turns)
                if nx == .400:
                    assert len(turns) == 1 and turns[0] <= -.03, turns
        nav._hinge_retries = 1
        for low, high in ((.48, .62), (.80, .98), (.80, .98)):
            bursts.clear()
            nav._unstick(at_door=True)
            assert len(bursts) == 2 and bursts[0][0] == "s" and bursts[1][0] in ("a", "d"), bursts
            assert low <= bursts[1][1] <= high, (nav._hinge_retries, bursts)
        nav._win_cap.close()
        runner._check_shop_until = 0.
        runner._shop_done = False
        at_door = HilbertObservation("select_door", door=DoorTarget("battle", 0.48, 0.30, 0.99, 0))
        runner._act_on_observation(at_door, 0, rect)
        runner._act_on_observation(HilbertObservation("select_door"), 0, rect)
        assert walks == ["w", "w"], f"Door walk + momentum: {walks}"
        for _ in range(12):
            runner._act_on_observation(at_door, 0, rect)
        assert "s" not in walks, "Unobstructed long walks must not trigger a retreat"
        runner._walk_from = runner._thumb = _view_thumb(base)
        runner._act_on_observation(at_door, 0, rect)
        runner._thumb = runner._walk_from = None
        i = walks.index("s")
        assert walks[i + 1] == "d" and walks.count("s") == 1, f"Door stall (label x 0.48: back off, then right): {walks}"
        walks.clear()
        for _ in range(14):
            runner._act_on_observation(HilbertObservation("approach_hourglass", beacon=BeaconTarget(0.5, 0.5, 120, "blue")), 0, rect)
        assert "s" not in walks and walks[-1] in ("a", "d"), f"Stall recovery: {walks}"
        assert keys == [] and clicks == [], f"Unexpected keys/clicks while walking: {keys} {clicks}"
        # Shoulder camera: aim farther left on approach and tighten the tolerance up close.
        walks.clear()
        for nx, ny, walk in ((0.49, 0.25, False), (0.51, 0.40, True), (0.535, 0.40, False), (0.475, 0.25, True)):
            runner._act_on_observation(HilbertObservation("select_door", door=DoorTarget("shop", nx, ny, 0.99, 0)), 0, rect)
            assert walks == (["w"] if walk else []), f"Door x {nx} y {ny}: {walks}"
            walks.clear()
        # A close door's label leaves the top edge early: 5.5 s of momentum; a far one keeps 2.5 s.
        for ny, momentum in ((0.12, True), (0.35, False)):
            runner._act_on_observation(HilbertObservation("select_door", door=DoorTarget("battle", .41 if ny < .2 else .475, ny, 1, 0)), 0, rect)
            runner._door_seen_at -= 4.0
            walks.clear()
            runner._act_on_observation(HilbertObservation("select_door"), 0, rect)
            assert walks == (["w"] if momentum else []), f"Momentum after a label at y {ny}: {walks}"
        runner._door_aligned = False

        # Camera turns: small mouse steps; a look-around of SCAN_STEPS steps, then a walk; a walk that changed
        # nothing turns about 110 degrees away (side-steps at a door); two steers at one door re-measure the rate.
        moves: list[int] = []
        move_rel = inputs.move_rel
        inputs.move_rel = lambda dx, dy: moves.append(dx)
        try:
            tr = HilbertRunner(no_game=True, dry_run=False, live_dir=live)
            tw: list[str] = []
            tr._walk_burst = lambda duration, key="w": tw.append(key)
            assert tr._turn(SCAN_STEP) == sum(moves) == round(SCAN_STEP * TURN_COUNTS_PER_VIEW) and max(map(abs, moves)) <= TURN_CHUNK, \
                f"Stepped turn: {moves}"
            moves.clear()
            for _ in range(SCAN_STEPS + 1):
                tr._act_on_observation(HilbertObservation("select_door", "Next door (searching)"), 0, rect)
            assert sum(moves) == SCAN_STEPS * round(SCAN_STEP * TURN_COUNTS_PER_VIEW) and tw == ["w"], f"Scan: {sum(moves)} {tw}"
            moves.clear(), tw.clear()
            tr._thumb = tr._walk_from = _view_thumb(base)
            tr._act_on_observation(HilbertObservation("select_door", "Next door (searching)"), 0, rect)
            assert abs(sum(moves)) == round(TURN_AWAY * TURN_COUNTS_PER_VIEW) and tw == ["w"], f"Blocked walk: {sum(moves)} {tw}"
            moves.clear(), tw.clear()
            tr._thumb = tr._walk_from = _view_thumb(base)
            tr._act_on_observation(HilbertObservation("select_door", door=DoorTarget("battle", 0.31, 0.3, 1, 0)), 0, rect)
            assert moves == [] and tw == ["s", "a"], f"Blocked at a door (swung-open leaf): {moves} {tw}"
            tw.clear()
            tr._door_aligned, tr._door_seen_at = True, time.monotonic()  # momentum walk, label already off the top
            tr._thumb = tr._walk_from = _view_thumb(base)
            tr._act_on_observation(HilbertObservation("select_door"), 0, rect)
            assert moves == [] and tw[0] == "s" and len(tw) == 2 and not tr._door_aligned, f"Blocked in the doorway: {tw}"
            # Steers use the fixed turn rate (no re-measuring from OCR jitter).
            moves.clear()
            tr._act_on_observation(HilbertObservation("select_door", door=DoorTarget("battle", 0.80, 0.3, 1, 0)), 0, rect)
            tr._act_on_observation(HilbertObservation("select_door", door=DoorTarget("battle", 0.65, 0.3, 1, 0)), 0, rect)
            assert moves and sum(moves) == round(0.325 * STEER_GAIN * TURN_COUNTS_PER_VIEW) + round(0.175 * STEER_GAIN * TURN_COUNTS_PER_VIEW), \
                f"Fixed-rate steers: {sum(moves)}"
            # A look-around turn that left the view unchanged (the game did not take the mouse): logged, snapshot,
            # and the next step clicks the view first; a turn that moved the view does not.
            recaps: list[str] = []
            tr._recapture_cursor = lambda rect, why="": recaps.append(why)
            tr._door_aligned, tr._door_searches, tr._walk_from = False, 0, None
            tr._thumb = _view_thumb(base)
            searching = HilbertObservation("select_door", "Next door (searching)")
            tr._act_on_observation(searching, 0, rect)
            assert tr._turn_from is not None, "Look-around turn not recorded"
            tr._note_state(searching, base)  # next frame: the same view
            assert tr._turn_dead, "Dead turn not noticed"
            tr._act_on_observation(searching, 0, rect)
            assert recaps == ["turn had no effect"] and not tr._turn_dead, f"Recapture: {recaps}"
            turned = base.copy()  # a wall came into view above the character
            cv2.rectangle(turned, (420, 40), (900, 200), (205, 210, 215), -1)
            tr._thumb = _view_thumb(turned)
            tr._note_state(searching, turned)
            assert not tr._turn_dead, "A turn that moved the view taken for a dead one"
            tr._win_cap.close()
        finally:
            inputs.move_rel = move_rel

        # 9. Unfocused game: hover clicks and keys to its own window, retry ignored actions.
        posts: list[tuple] = []
        saved = {n: getattr(inputs, n) for n in ("tap", "key_down", "key_up", "click", "scroll", "wheel", "move_rel",
                                                 "mouse_down", "mouse_up", "mouse_tap", "glide", "post_activate",
                                                 "post_key_tap", "post_mouse_tap", "post_mouse_move", "post_mouse_wheel", "post_hover_click",
                                                 "post_key_down", "post_key_up", "post_mouse_down", "post_mouse_up")}

        def forbidden(*a, **k):
            raise AssertionError(f"SendInput while the game is unfocused: {a}")

        try:
            for n in saved:
                setattr(inputs, n, (lambda n: lambda *a, **k: posts.append((n, *a)))(n) if n.startswith("post_") else forbidden)
            inputs.post_hover_click = lambda *a, **k: posts.append(("hover", *a, k["client_origin"])) or True
            bg = HilbertRunner(no_game=True, dry_run=False, live_dir=live)
            bg_rect = (100, 50, 1280, 720)
            gold3 = HilbertObservation("card_select", "Card selection", menu=True, ocr="select privilege cards",
                                       cards=[RewardCard(1, 2, 0), RewardCard(2, 3, 0), RewardCard(3, 4, 0)])
            bg._bg_step(gold3, 4242, bg_rect)  # the settle wait sends nothing and is no stall
            assert posts == [], f"Background card pick during the fly-in: {posts}"
            bg._bg_step(gold3, 4242, bg_rect)
            card3 = (round(CARD_SLOTS_X[2] * 1280), round(CARD_CLICK_Y * 720))
            assert ([p[2] for p in posts if p[0] == "post_key_tap"] == ["3"] and not any(p[0] == "post_mouse_tap" for p in posts)
                    and {p[1] for p in posts} == {4242}), f"Background card pick (key only): {posts}"
            # OCR flicker with the same cards is no new screen: a stall, one more try (key + card click)
            bg._bg_step(dataclasses.replace(gold3, ocr="select privilege cards | 1"), 4242, bg_rect)
            assert ("hover", 4242, *card3, (100, 50)) in posts, f"Background card click: {posts}"
            n_posts = len(posts)
            bg._bg_step(gold3, 4242, bg_rect)
            assert len(posts) > n_posts and bg.phase != "paused", f"Missing menu retry: {posts}"
            posts.clear()
            bg._bg_step(dataclasses.replace(gold3, confirm_enabled=True, confirm_visible=True), 4242, bg_rect)  # Confirm lit
            assert [p[2] for p in posts if p[0] == "post_key_tap"] == ["f"], f"Background Confirm: {posts}"
            posts.clear()
            for _ in range(3):  # closing: nothing sent, and waiting is no stall
                bg._bg_step(dataclasses.replace(gold3, confirm_visible=False), 4242, bg_rect)
            assert posts == [] and bg._bg_stalls == 0, f"Background closing hold: {posts} {bg._bg_stalls}"
            bg._dismiss_since = time.monotonic() - 5.0  # the tip has settled
            bg._bg_step(HilbertObservation("dismiss", "Reward tip", menu=True, ocr="click anywhere to close",
                                           click_pos=(0.50, 0.86)), 4242, bg_rect)
            assert ("hover", 4242, 640, 619, (100, 50)) in posts, \
                f"Background click (client coordinates): {posts}"
            bg._win_cap.close()

            # Real frames read unfocused (PrintWindow stand-ins): GetCursorInfo would describe the user's app, so it
            # must not be read. A battle starts from outside a battle (19:03:29 waited 30 s for focus), F works on a
            # start prompt, W at a lined-up door without nav, grace period at an off-axis door.
            def no_cursor() -> bool:
                raise AssertionError("GetCursorInfo read while the game is unfocused")

            icv, globals()["is_cursor_visible"] = globals()["is_cursor_visible"], no_cursor
            bg_seen: list[str] = []

            def bg_tick(frame: np.ndarray) -> tuple[list[str], HilbertRunner]:
                b = HilbertRunner(no_game=True, dry_run=False, live_dir=live)
                b.vision, seen = vis, []
                b._note_state = lambda o, f: seen.append(o.state)
                b._run_battle_slice = lambda *a, **k: seen.append("fought") or True
                posts.clear()
                # Replay the second shop capture too. The synthetic hwnd has no window to read.
                b._win_cap.capture_roi_bgr = lambda *args: frame.copy()
                b._bg_tick(4242, bg_rect, frame)
                b._win_cap.close()
                return seen, b

            try:
                for name, want in (("card_settled.jpg", "card_select"), ("memento_obtained.jpg", "dismiss"),
                                   ("store.png", "shop")):
                    if (img := real_img(name)) is not None:
                        seen, _ = bg_tick(img)
                        assert seen == [want] and {p[1] for p in posts} <= {4242}, f"Background {name}: {seen} {posts}"
                        bg_seen.append(want)
                seen, _ = bg_tick(ui([("Progress", 40, 90, 0.6), ("6/12", 40, 115, 0.7),
                                      ("Defeat all enemies: 0/12", 30, 205, 0.5)], bg=base))
                assert seen == ["battle", "fought"], f"Background battle entry: {seen}"
                bg_seen.append("battle")
                if (img := real_img("door_combat.jpg")) is not None:  # door at x 0.045: turning needs focus
                    seen, b = bg_tick(img)
                    assert seen == ["select_door"] and posts == [] and b.phase == "waiting", f"Background door: {seen} {posts}"
                    bg_seen.append("door far left: waiting for nav")
                b = HilbertRunner(no_game=True, dry_run=False, live_dir=live)
                posts.clear()
                b._bg_step(HilbertObservation("start_prompt", "Interact: start battle", interact_label="start battle",
                                              ocr="start battle"), 4242, bg_rect)
                assert [p[2] for p in posts if p[0] == "post_key_tap"] == ["f"], f"Background F: {posts}"
                posts.clear()
                lined_up = HilbertObservation("select_door", door=DoorTarget("battle", 0.52, 0.3, 1, 0), ocr="door")
                assert b._bg_can_walk(lined_up) and not b._bg_can_walk(dataclasses.replace(lined_up, door=DoorTarget("battle", 0.3, 0.3, 1, 0)))
                b._bg_step(lined_up, 4242, bg_rect)
                assert [p[0] for p in posts if p[0].startswith("post_key_")] == ["post_key_down", "post_key_up"] and \
                    all(p[1] == 4242 for p in posts), f"Background walk: {posts}"
                b._win_cap.close()
            finally:
                globals()["is_cursor_visible"] = icv
        finally:
            for n, f in saved.items():
                setattr(inputs, n, f)
    finally:
        time.sleep = sleep
        runner._win_cap.close()
        shutil.rmtree(live, ignore_errors=True)

    print(
        f"PASS: Hilbert offline self-test (0 noise doors; shops: Store/Catalyst Shop"
        f"{'/real Store' if real_store.is_file() else ''} -> shop, no target; "
        f"{'real Store cards (764 vouchers, 15 cards, gold>purple>blue, Sold Out, buy Venator Archer); ' if real_store.is_file() else ''}"
        f"{'real Store 520 (Sold Out selected, Purchase off); ' if real_store2.is_file() else ''}"
        f"shop run bought {game['bought']} then Esc; clerk prompt gated; settlement Exit={settle.confirm_pos}; "
        f"lobby -> entrance; card Confirm={card.confirm_pos}; reward tip; pause menu; HUD fractions not battle; "
        f"{tested_doors} real door frames -> shop door (cursor shown or not); door labels boss first, elite last; "
        f"no door before the room's battle; real battle frame; runner actions, door momentum, no S at the hourglass; "
        f"F-prompt stack (Purchase row 2 -> wheel up 2, down 1); rest/last room NPC prompts; event option column; "
        f"reward cards gold slot 3 / Lv. 3 slot 2 / tie key 1; Catalyst Shop scan + buys {cgame['bought']}; "
        f"Doubled Chips first {dgame['bought']}; Progress 9/12 -> 10/12 re-arms the shop; "
        f"background menus by PostMessageW only, automatic retries; "
        f"19:00/23:00 runs: {', '.join(regress) or 'no real frames'}; door lock; stepped turns, scan, blocked walk, "
        f"fixed-rate steers, dead-turn recapture; card key -> F when lit -> closing hold -> new set; dead-centre door "
        f"tolerance, close-door momentum, back-off-then-strafe at doors; last room: bonus door ignored, Check-In "
        f"Incentives 2x -> top-up Esc -> 1x -> Give Up, one claim per run, Give Up when off; "
        f"background frame-only reads {bg_seen}, F prompt, W at a lined-up door)"
    )



def main() -> None:
    ap = argparse.ArgumentParser(description="Silver Palace Hilbert's Hotel Roguelike Auto-Runner")
    ap.add_argument("--dry-run", action="store_true", help="Observe only; send no keyboard/mouse input")
    ap.add_argument("--no-game", action="store_true", help="Run without requiring Silver Palace window")
    ap.add_argument("--start-enabled", action="store_true", help="Compatibility flag for standard verification")
    ap.add_argument("--max-steps", type=int, default=0, help="Stop after N ticks (0 = unlimited)")
    ap.add_argument("--allow-elite", action="store_true", help="Allow Elite Battle doors ahead of Event/Shop")
    ap.add_argument("--no-checkout", action="store_true", help="Stop on Check Out screen without clicking Check Out")
    ap.add_argument("--auto-checkout", dest="no_checkout", action="store_false", help="Check Out automatically (default)")
    ap.add_argument("--no-background", action="store_true", help="Pause when unfocused")
    ap.add_argument("--skip-shop", action="store_true", help="Leave shops without buying (default: spend the vouchers)")
    ap.add_argument("--auto-shop", dest="skip_shop", action="store_false", help="Spend Hospitality Vouchers (default)")
    ap.add_argument("--spend-vitality", action="store_true",
                    help="Last room: claim the Check-In Incentives with Vitality (2x if enough, else 1x; never top-up items)")
    ap.add_argument("--resume-current", action="store_true", help="Continue the same stay after Stop or F10")
    ap.add_argument("--stop-file", type=Path, default=None, help="Exit cleanly when this file appears")
    ap.add_argument("--nav-file", type=Path)
    ap.add_argument("--status-file", type=Path)
    ap.add_argument("--log-file", type=Path, default=LIVE_DIR / "hilbert.log")
    ap.add_argument("--self-test", action="store_true", help="Run offline door + OCR + real-battle verification")
    args = ap.parse_args()
    global NAV_EXPORT
    NAV_EXPORT = args.nav_file

    if args.self_test:
        run_self_test()
        return

    args.log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname).1s %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.FileHandler(args.log_file, encoding="utf-8"), logging.StreamHandler()],
    )

    runner = HilbertRunner(
        avoid_elite=not args.allow_elite,
        auto_checkout=not args.no_checkout,
        allow_background_combat=not args.no_background,
        auto_shop=not args.skip_shop,
        spend_vitality=args.spend_vitality,
        dry_run=args.dry_run,
        no_game=args.no_game,
        start_enabled=args.start_enabled,
        max_steps=args.max_steps,
        stop_file=args.stop_file,
        live_dir=args.log_file.parent,
    )
    if args.status_file:
        runner.status_file = args.status_file
    if args.resume_current and not runner.resume_current():
        logging.error("No valid stopped stay to resume")
        raise SystemExit(1)
    runner.run()


if __name__ == "__main__":
    main()
