"""Silver Palace Casual Mode Combat Assist (zero-injection external vision + SendInput).

How Silver Palace Casual Mode works (verified from c_UMG_FoolProof_Pop.luac,
SMC_Common_BattleDynamicUI.luac, and UMG_FoolProof_Pop.uasset):
  - Holding Basic Attack (LMB) automatically runs your character's preset combo plus
    Auto-Ultimate, Auto-Execute, and Auto-Character-Switch (~92% Classic DPS).
  - Before an enemy hit lands, Time Dilation slows combat and opens `UMG_FoolProof_Pop`
    at bottom-center (anchor 0.5, 1.0; offset Top -363 at 1080p -> y ≈ 0.664):
      * Parry (yellow flash): RightMouseButton icon (`img_shortcutkey_pc_mouse_right`) + gold "Parry" -> RMB
      * Dodge (red flash):    LeftShift icon (`img_shortcutkey_pc_shift`) + gold "Dodge" -> Left Shift

ON by default: the Bureau starts it with the game. While ON it waits for a fight:
  - In combat = the "Casual Mode ◎" badge at the top of the right-side key-hint column
    (Casual Mode / Lock-On / Parry / Dodge). It is `UMG_EasyMode` inside
    c_UMG_CharacterSkillButtonNewV3_PC, whose input binds live in InputState.Fighting; out of combat
    the column is gone and bottom-right shows Jump / Dash / Walk instead
    Only the badge's circle icon is matched, so any game text language works (checked by --self-test).
    Combat entry: Middle Mouse lock-on once, then hold LMB. Badge gone for 1.75 s: release LMB.
  - Parry / Dodge prompts are answered whenever ON.
  - Menu cursor (foreground) or minimised window: LMB released, resumes by itself.

Controls:
  - F9:     Combat Assist ON <-> OFF (with the game in front). The process stays alive (OFF = idle,
            no captures, no input) and a toast shows the new state. Esc / menus never turn it off.
  - Insert: Save a diagnostic snapshot (ROI + scores) to <log dir>/snaps/
  The Bureau switch writes <log dir>/desired.txt (`on` / `off`); F9 rewrites it too.
  The Bureau ends the process with its --stop-file (Bureau quit, game exit, Hilbert's Hotel).

Offline verification (SP_FRAMES = a folder with combat/real_frames and hilbert/real captures, optional):
  python -m automation.tasks.combat --dry-run --no-game --start-enabled --max-steps 3
  python -m automation.tasks.combat --self-test
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import logging
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time

import cv2
import numpy as np

from automation.core import capture, inputs, window

REPO = Path(__file__).resolve().parents[2]
BASE = Path(getattr(sys, "_MEIPASS", REPO))  # helper.exe (PyInstaller) unpacks its data here
ASSETS_DIR = BASE / "assets/combat"  # prompt and HUD templates, staged by scripts/release.ps1
LIVE_DIR = Path.cwd() / "combat-logs"  # the log file's folder (--log-file)
FRAMES = Path(os.environ.get("SP_FRAMES", REPO / "work"))  # real captures for --self-test, if present

# UMG_FoolProof_Pop sits dead-center (x=0.50, y≈0.65, verified on 2560x1440 live combat footage).
# Tight 14%x14% ROI keeps matching <4 ms and excludes character/floor clutter and right-side HUD.
ROI_X0, ROI_X1 = 0.43, 0.57
ROI_Y0, ROI_Y1 = 0.58, 0.72

# Multi-scale factors relative to 1080p native sprite height (68 px), evaluated in normalized
# 720p space. Live 2560x1440 footage locks at 0.53 (scores 0.81-0.87); bank spans 0.46..0.68.
SCALES_1080 = (0.46, 0.50, 0.53, 0.57, 0.62, 0.68)
NORM_HEIGHT = 720.0

SCORE_INSTANT = 0.74   # Verified live: real Parry prompts score 0.79-0.87; gameplay noise <0.66
SCORE_ASSISTED = 0.74
GOLD_MIN_RATIO = 1.0   # Pure BGR sprite correlation inside centered ROI avoids gold-floor false hits

# Combat HUD cue: the "Casual Mode ◎" badge. Boxes are in client-height units because the widget is
# right-anchored and scales with height: (left, right) measured from the right edge, then (top, bottom).
HUD_TEMPLATE = ASSETS_DIR / "hud_casual.png"
HUD_BOX = (0.1764, 0.0597, 0.4583, 0.4889)  # the badge on a 2560x1440 combat frame (template crop)
HUD_ROI = (0.24, 0.02, 0.40, 0.56)          # where to look for it
HUD_NORM = 1080.0
HUD_SCALES = (0.95, 1.0, 1.05)
HUD_SCORE = 0.60       # 51 real combat frames at 720p..2160p score 0.68-0.95; 40 out-of-combat/menu frames <= 0.48
HUD_EVERY_S = 0.2      # ~5 Hz, ~3 ms a check
HUD_HITS = 2           # consecutive hits before it counts as a fight
COMBAT_END_S = 1.75    # badge gone this long = fight over, release LMB
RELOCK_AFTER_S = 5.0   # MMB toggles lock-on: only tap it when the last fight ended this long ago

# Win32 virtual keys (avoid F1-F6 game binds, Alt cursor reveal, F11/F12)
VK_ESCAPE = 0x1B
VK_INSERT = 0x2D
VK_F9 = 0x78
VK_F10 = 0x79
CURSOR_SHOWING = 0x00000001

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short


class CURSORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hCursor", wintypes.HANDLE),
        ("ptScreenPos", wintypes.POINT),
    ]


user32.GetCursorInfo.argtypes = [ctypes.POINTER(CURSORINFO)]
user32.GetCursorInfo.restype = wintypes.BOOL


def is_cursor_visible() -> bool:
    """True when the OS mouse cursor is visible (menus, map, pause, dialogue choices)."""
    ci = CURSORINFO()
    ci.cbSize = ctypes.sizeof(CURSORINFO)
    if not user32.GetCursorInfo(ctypes.byref(ci)):
        return False
    return bool(ci.flags & CURSOR_SHOWING)


class KeyEdge:
    """Rising-edge detector for Win32 GetAsyncKeyState (reliable across elevated processes)."""

    def __init__(self, vks: tuple[int, ...]) -> None:
        self._down = {vk: False for vk in vks}

    def poll(self) -> set[int]:
        pressed: set[int] = set()
        for vk, was_down in list(self._down.items()):
            now_down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if now_down and not was_down:
                pressed.add(vk)
            self._down[vk] = now_down
        return pressed


def _crop_opaque(rgba: np.ndarray, alpha_thresh: int = 128) -> np.ndarray:
    """Tight-crop an RGBA sprite and composite onto UMG_FoolProof_Pop's dark halo (#161412)
    so OpenCV's FFT-accelerated unmasked TM_CCOEFF_NORMED runs in <4 ms across all scales."""
    alpha = rgba[:, :, 3]
    ys, xs = np.where(alpha >= alpha_thresh)
    if len(ys) == 0:
        raise ValueError("Template sprite has no opaque pixels")
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = rgba[y0:y1, x0:x1]
    a = crop[:, :, 3:4].astype(np.float32) / 255.0
    bg = np.array([18.0, 20.0, 22.0], dtype=np.float32)  # dark BGR matching T_PreventErrors_Bg01
    comp = (crop[:, :, :3].astype(np.float32) * a + bg * (1.0 - a)).astype(np.uint8)
    return comp


class PromptDetector:
    """Fast FFT BGR template matcher for Casual Mode's UMG_FoolProof_Pop (Parry / Dodge)."""

    def __init__(self, assets_dir: Path = ASSETS_DIR) -> None:
        self.assets_dir = Path(assets_dir)
        self._raw: dict[str, np.ndarray] = {}
        for kind, fname in (("parry", "rmb.png"), ("dodge", "shift.png")):
            p = self.assets_dir / fname
            if not p.is_file():
                raise FileNotFoundError(
                    f"Missing combat template {p}."
                )
            rgba = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            if rgba is None or rgba.ndim != 3 or rgba.shape[2] != 4:
                raise ValueError(f"Expected 4-channel RGBA PNG at {p}")
            self._raw[kind] = _crop_opaque(rgba)

        self._bank: dict[str, list[tuple[float, np.ndarray, np.ndarray]]] = {}
        self._preferred_scale_idx: dict[str, int] = {"parry": 2, "dodge": 2}
        self._build_bank()

    def _build_bank(self) -> None:
        """Build templates once in normalized 720p space (gray for fast sweep + BGR verify)."""
        scale_base = NORM_HEIGHT / 1080.0
        bank: dict[str, list[tuple[float, np.ndarray, np.ndarray]]] = {}
        for kind, bgr in self._raw.items():
            items: list[tuple[float, np.ndarray, np.ndarray]] = []
            oh, ow = bgr.shape[:2]
            for s in SCALES_1080:
                f = s * scale_base
                nw, nh = max(8, int(round(ow * f))), max(8, int(round(oh * f)))
                interp = cv2.INTER_AREA if f < 1.0 else cv2.INTER_LINEAR
                tb = cv2.resize(bgr, (nw, nh), interpolation=interp)
                tg = cv2.cvtColor(tb, cv2.COLOR_BGR2GRAY)
                items.append((s, tg, tb))
            bank[kind] = items
        self._bank = bank

    @staticmethod
    def _gold_caption_ratio(roi_720: np.ndarray, x: int, y: int, tw: int, th: int) -> float:
        """Check for warm-gold `Text_Tips` (#F0E5A6 -> 'Parry'/'Dodge') directly beneath the icon."""
        rh, rw = roi_720.shape[:2]
        band_h = 36  # ~5% of 720p height
        y0 = min(rh, y + th)
        y1 = min(rh, y0 + band_h)
        cx = x + tw // 2
        half_w = max(tw // 2 + 8, 36)
        x0, x1 = max(0, cx - half_w), min(rw, cx + half_w)
        if y1 - y0 < 6 or x1 - x0 < 12:
            return 0.0
        strip = roi_720[y0:y1, x0:x1]
        b = strip[:, :, 0].astype(np.int16)
        g = strip[:, :, 1].astype(np.int16)
        r = strip[:, :, 2].astype(np.int16)
        # Warm champagne gold: bright R & G, clearly warmer than B
        gold = (r >= 175) & (g >= 150) & (r - b >= 35) & (g - b >= 20) & (r >= g - 15)
        return float(gold.mean())

    def _match_one(
        self, roi_gray: np.ndarray, roi_bgr: np.ndarray, kind: str
    ) -> tuple[float, float, tuple[int, int, int, int], float]:
        """Return (bgr_score, gold_ratio, (x, y, tw, th), matched_scale)."""
        items = self._bank[kind]
        pref = self._preferred_scale_idx.get(kind, 2)
        order = [pref] + [i for i in range(len(items)) if i != pref]

        best_gray = -1.0
        best_box = (0, 0, 0, 0)
        best_scale = 0.0
        best_idx = pref
        rh, rw = roi_gray.shape[:2]

        for idx in order:
            s, tg, _ = items[idx]
            th, tw = tg.shape[:2]
            if th >= rh or tw >= rw:
                continue
            res = cv2.matchTemplate(roi_gray, tg, cv2.TM_CCOEFF_NORMED)
            _, max_val, _, max_loc = cv2.minMaxLoc(res)
            if max_val > best_gray:
                best_gray = float(max_val)
                best_box = (int(max_loc[0]), int(max_loc[1]), tw, th)
                best_scale = s
                best_idx = idx
            if idx == pref and best_gray >= SCORE_INSTANT + 0.04:
                break

        # Verify full BGR color correlation on the winning candidate patch (rejects non-gold shapes)
        best_score = best_gray
        if best_gray >= SCORE_ASSISTED - 0.05:
            x, y, tw, th = best_box
            _, _, tb = items[best_idx]
            patch = roi_bgr[y : y + th, x : x + tw]
            if patch.shape == tb.shape:
                best_score = float(cv2.matchTemplate(patch, tb, cv2.TM_CCOEFF_NORMED)[0, 0])

        gold = 0.0
        if best_score >= SCORE_ASSISTED:
            gold = self._gold_caption_ratio(roi_bgr, *best_box)
            if best_score >= SCORE_INSTANT or gold >= GOLD_MIN_RATIO:
                self._preferred_scale_idx[kind] = best_idx
        return best_score, gold, best_box, best_scale

    def detect(
        self, roi_bgr: np.ndarray, client_h: int, *, check_parry: bool = True, check_dodge: bool = True
    ) -> tuple[str | None, dict[str, float]]:
        """Detect active Casual Mode prompt in the bottom-center ROI.

        Returns `(action, debug_scores)` where action is `'parry'`, `'dodge'`, or `None`.
        """
        if client_h != int(NORM_HEIGHT):
            f = NORM_HEIGHT / float(client_h)
            nw = max(32, int(round(roi_bgr.shape[1] * f)))
            nh = max(32, int(round(roi_bgr.shape[0] * f)))
            interp = cv2.INTER_AREA if f < 1.0 else cv2.INTER_LINEAR
            roi_720 = cv2.resize(roi_bgr, (nw, nh), interpolation=interp)
        else:
            roi_720 = roi_bgr

        roi_gray = cv2.cvtColor(roi_720, cv2.COLOR_BGR2GRAY)
        scores: dict[str, float] = {}
        winner: str | None = None
        winner_score = -1.0

        for kind, enabled in (("parry", check_parry), ("dodge", check_dodge)):
            if not enabled:
                continue
            sc, gold, _, scale = self._match_one(roi_gray, roi_720, kind)
            scores[f"{kind}_score"] = round(sc, 3)
            scores[f"{kind}_gold"] = round(gold, 4)
            scores[f"{kind}_scale"] = scale
            triggered = sc >= SCORE_INSTANT or (sc >= SCORE_ASSISTED and gold >= GOLD_MIN_RATIO)
            if triggered and sc > winner_score:
                winner = kind
                winner_score = sc

        return winner, scores


def roi_rect(client_rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x, y, w, h = client_rect
    rx = x + int(round(w * ROI_X0))
    ry = y + int(round(h * ROI_Y0))
    rw = max(32, int(round(w * (ROI_X1 - ROI_X0))))
    rh = max(32, int(round(h * (ROI_Y1 - ROI_Y0))))
    return rx, ry, rw, rh


def roi_rect_local(w: int, h: int) -> tuple[int, int, int, int]:
    rx = int(round(w * ROI_X0))
    ry = int(round(h * ROI_Y0))
    rw = max(32, int(round(w * (ROI_X1 - ROI_X0))))
    rh = max(32, int(round(h * (ROI_Y1 - ROI_Y0))))
    return rx, ry, rw, rh


def hud_rect_local(w: int, h: int, box: tuple[float, float, float, float] = HUD_ROI) -> tuple[int, int, int, int]:
    """Client-relative (x, y, w, h) of a right-anchored box given in client-height units."""
    x0 = max(0, int(round(w - box[0] * h)))
    x1 = min(w, int(round(w - box[1] * h)))
    y0 = int(round(box[2] * h))
    y1 = min(h, int(round(box[3] * h)))
    return x0, y0, x1 - x0, y1 - y0


class CombatHud:
    """In combat? Looks for the "Casual Mode ◎" badge that only the fighting HUD shows."""

    def __init__(self, path: Path = HUD_TEMPLATE) -> None:
        tg = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        if tg is None:
            raise FileNotFoundError(f"Missing combat HUD template {path}.")
        # Only the circle icon: the text beside it is "Casual Mode" or "简化模式" by game language. The icon alone
        # still splits 51 combat frames (min 0.73) from 39 others (max 0.50).
        tg = tg[:, -26:]
        self._bank = [
            cv2.resize(tg, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
            for s in HUD_SCALES
        ]

    def score(self, roi_bgr: np.ndarray, client_h: int) -> float:
        g = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)
        f = HUD_NORM / float(client_h)
        if abs(f - 1.0) > 1e-3:
            g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
        best = -1.0
        for t in self._bank:
            if t.shape[0] <= g.shape[0] and t.shape[1] <= g.shape[1]:
                best = max(best, float(cv2.minMaxLoc(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED))[1]))
        return best

    def frame_score(self, frame_bgr: np.ndarray) -> float:
        h, w = frame_bgr.shape[:2]
        x, y, rw, rh = hud_rect_local(w, h)
        return self.score(frame_bgr[y : y + rh, x : x + rw], h)

    @staticmethod
    def build_template(frame_path: Path, out: Path = HUD_TEMPLATE) -> Path:
        """Crop the badge from a real in-combat frame (any 16:9 size) into the gray HUD template."""
        im = cv2.imread(str(frame_path))
        if im is None:
            raise FileNotFoundError(frame_path)
        h, w = im.shape[:2]
        x, y, rw, rh = hud_rect_local(w, h, HUD_BOX)
        g = cv2.cvtColor(im[y : y + rh, x : x + rw], cv2.COLOR_BGR2GRAY)
        f = HUD_NORM / float(h)
        g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
        out.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(out), g)
        return out


class CombatAssist:
    """Casual Mode Combat Assist runner: F9 ON/OFF, fights only while the combat HUD is up."""

    def __init__(
        self,
        *,
        auto_parry: bool = True,
        auto_dodge: bool = True,
        auto_lock: bool = True,
        allow_background: bool = True,
        always_hold: bool = False,
        dry_run: bool = False,
        no_game: bool = False,
        start_enabled: bool = False,
        max_steps: int = 0,
        stop_file: Path | None = None,
        live_dir: Path = LIVE_DIR,
        desired_file: Path | None = None,
    ) -> None:
        self.auto_parry = auto_parry
        self.auto_dodge = auto_dodge
        self.auto_lock = auto_lock
        self.allow_background = allow_background
        self.dry_run = dry_run
        self.no_game = no_game
        self.max_steps = max_steps
        self.stop_file = stop_file
        self.live_dir = Path(live_dir)
        self.snaps_dir = self.live_dir / "snaps"
        self.status_file = self.live_dir / "status.json"
        self.desired_file = Path(desired_file) if desired_file else self.live_dir / "desired.txt"

        self.detector = PromptDetector()
        self.hud = None if always_hold else CombatHud()  # None: hold LMB whenever ON (--always-hold)
        self.keys = KeyEdge((VK_F9, VK_INSERT))
        self._win_cap = capture.WindowRoiCapture()
        self._hud_cap = capture.WindowRoiCapture()  # own buffers: the HUD ROI has another size

        self.enabled = bool(start_enabled)
        self.toggle_seq = 0
        self.toggled_at = 0  # epoch ms of the last F9 press; the Bureau adopts newer ones
        self._desired_seen: tuple[int, int] | None = None

        self.in_combat = False
        self.hud_score = 0.0
        self._hud_hits = 0
        self._hud_seen_at = 0.0
        self._hud_checked_at = 0.0
        self._combat_ended_at = float("-inf")

        self.lmb_mode: str | None = None  # None | 'fg' | 'bg'
        self._bg_hwnd: int = 0
        self._bg_xy: tuple[int, int] = (0, 0)
        self.parries = 0
        self.dodges = 0
        self.last_action = ""
        self.last_status_write = 0.0
        self.pause_reason = ""

        # Debounce state: avoid firing repeatedly during a single slow-mo window
        self._active_prompt: str | None = None
        self._prompt_fired_at = 0.0
        self._prompt_absent_since = 0.0

    def _release_lmb(self) -> None:
        mode = self.lmb_mode
        if mode is None:
            return
        self.lmb_mode = None
        if self.dry_run:
            return
        try:
            if mode == "fg":
                inputs.mouse_up("left")
            elif mode == "bg" and self._bg_hwnd and window.is_valid(self._bg_hwnd):
                inputs.post_mouse_up(self._bg_hwnd, "left", *self._bg_xy)
        except OSError as e:
            logging.warning("LMB release (%s) failed: %s", mode, e)

    def _hold_lmb(self, mode: str, hwnd: int = 0, cx: int = 0, cy: int = 0) -> None:
        if self.lmb_mode == mode:
            return
        if self.lmb_mode is not None:
            self._release_lmb()
        if not self.dry_run:
            if mode == "fg":
                inputs.mouse_down("left")
            elif mode == "bg" and hwnd:
                self._bg_hwnd = hwnd
                self._bg_xy = (cx, cy)
                inputs.post_activate(hwnd)
                time.sleep(0.01)
                inputs.post_mouse_down(hwnd, "left", cx, cy)
        self.lmb_mode = mode

    def _write_status(self, state: str, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self.last_status_write < 0.45:
            return
        self.last_status_write = now
        self.live_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "state": state,
            "enabled": self.enabled,
            "inCombat": self.in_combat,
            "fighting": self.in_combat,
            "hudScore": round(self.hud_score, 3),
            "toggleSeq": self.toggle_seq,
            "toggledAt": self.toggled_at,
            "lmbHeld": self.lmb_mode is not None,
            "mode": self.lmb_mode or "idle",
            "parries": self.parries,
            "dodges": self.dodges,
            "lastAction": self.last_action,
            "pauseReason": self.pause_reason,
            "autoParry": self.auto_parry,
            "autoDodge": self.auto_dodge,
            "autoLock": self.auto_lock,
            "allowBackground": self.allow_background,
            "alwaysHold": self.hud is None,
            "updatedAt": time.strftime("%H:%M:%S"),
        }
        tmp = self.status_file.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            tmp.replace(self.status_file)
        except OSError:
            pass

    def _save_snap(self, tag: str, roi_bgr: np.ndarray, scores: dict[str, float]) -> None:
        try:
            self.snaps_dir.mkdir(parents=True, exist_ok=True)
            ts = time.strftime("%H%M%S")
            ms = int((time.time() % 1) * 1000)
            out = self.snaps_dir / f"{ts}_{ms:03d}_{tag}.png"
            cv2.imwrite(str(out), roi_bgr)
            snaps = sorted(self.snaps_dir.glob("*.png"))
            for old in snaps[:-24]:
                old.unlink(missing_ok=True)
            logging.info("snap %s scores=%s", out.name, scores)
        except OSError:
            pass

    # ---------- ON / OFF ----------
    def _idle_state(self) -> str:
        return "watching" if self.enabled else "off"

    def set_enabled(self, on: bool, source: str) -> None:
        """F9 or desired.txt. OFF releases LMB and idles; the process keeps running either way."""
        if on == self.enabled:
            return
        self.enabled = on
        if not on:
            self._exit_combat(quiet=True)
        self._hud_hits = 0
        self._active_prompt = None
        self.pause_reason = ""
        if source == "f9":
            self.toggle_seq += 1
            self.toggled_at = int(time.time() * 1000)
            self._write_desired(on)
            self._toast(on)
        logging.info("combat assist %s (%s)", "ON" if on else "OFF", source)
        self._write_status(self._idle_state(), force=True)

    def _write_desired(self, on: bool) -> None:
        try:
            self.desired_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.desired_file.with_suffix(".tmp")
            tmp.write_text("on" if on else "off", encoding="utf-8")
            tmp.replace(self.desired_file)
            st = self.desired_file.stat()
            self._desired_seen = (st.st_mtime_ns, st.st_size)
        except OSError as e:
            logging.warning("could not write %s: %s", self.desired_file, e)

    def _poll_desired(self) -> None:
        """Apply desired.txt (`on` / `off`) whenever the Bureau (or F9) rewrites it."""
        try:
            st = self.desired_file.stat()
        except OSError:
            return
        key = (st.st_mtime_ns, st.st_size)
        if key == self._desired_seen:
            return
        self._desired_seen = key
        try:
            want = self.desired_file.read_text(encoding="utf-8").strip().lower()
        except OSError:
            return
        if want in ("on", "off"):
            self.set_enabled(want == "on", "desired.txt")

    def _toast(self, on: bool) -> None:
        """Non-focus-stealing Bureau toast so F9 needs no Alt-Tab to confirm."""
        if self.dry_run:
            return
        ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        args = [
            str(ps), "-STA", "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
            "-File", str(BASE / "app/src/main/notify_toast.ps1"),
            "-Title", f"Combat Assist: {'ON' if on else 'OFF'}",
            "-Message", "Press F9 to turn it off." if on else "Press F9 to turn it back on.",
            "-DurationMs", "1800",
        ]
        icon = BASE / "app/src/renderer/assets/tray.png"
        if icon.is_file():
            args += ["-IconPng", str(icon)]
        try:
            subprocess.Popen(
                args, creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError as e:
            logging.warning("toast failed: %s", e)

    # ---------- combat HUD ----------
    def _check_hud(self, mode: str, hwnd: int, rect: tuple[int, int, int, int], now: float) -> None:
        if self.hud is None or now - self._hud_checked_at < HUD_EVERY_S:
            return
        self._hud_checked_at = now
        w, h = rect[2], rect[3]
        x, y, rw, rh = hud_rect_local(w, h)
        if mode == "fg":
            roi = capture.capture_screen_bgr(rect[0] + x, rect[1] + y, rw, rh)
        else:
            roi = self._hud_cap.capture_roi_bgr(hwnd, w, h, x, y, rw, rh)
        if roi is not None:
            self._note_hud(self.hud.score(roi, h), now)

    def _note_hud(self, score: float, now: float) -> None:
        self.hud_score = score
        if score >= HUD_SCORE:
            self._hud_hits += 1
            self._hud_seen_at = now
        else:
            self._hud_hits = 0

    def _update_combat(self, mode: str, hwnd: int, cx: int, cy: int, now: float) -> None:
        """Fight while the badge is up (2 hits to start, 1.75 s gone to stop); always with --always-hold."""
        if self.hud is None:
            fight = True
        elif self.in_combat:
            fight = now - self._hud_seen_at < COMBAT_END_S
        else:
            fight = self._hud_hits >= HUD_HITS
        if fight and not self.in_combat:
            self._enter_combat(mode, hwnd, cx, cy)
        elif not fight and self.in_combat:
            self._exit_combat()
        elif fight and self.lmb_mode != mode:
            logging.info("holding LMB again (%s)", mode)  # back from a menu, or fg <-> bg
            self._hold_lmb(mode, hwnd, cx, cy)

    def _enter_combat(self, mode: str, hwnd: int, cx: int, cy: int) -> None:
        self.in_combat = True
        relock = self.auto_lock and time.monotonic() - self._combat_ended_at >= RELOCK_AFTER_S
        logging.info("combat started (hud=%.2f lock=%s %s)", self.hud_score, relock, mode)
        if relock and not self.dry_run:
            if mode == "fg":
                inputs.mouse_tap("middle", hold=0.055)
            else:
                inputs.post_activate(hwnd)
                inputs.post_mouse_tap(hwnd, "middle", cx, cy, hold=0.055)
            time.sleep(0.04)
        self._hold_lmb(mode, hwnd, cx, cy)
        self._write_status("fighting_bg" if mode == "bg" else "fighting", force=True)

    def _exit_combat(self, quiet: bool = False) -> None:
        self._release_lmb()
        if not self.in_combat:
            return
        self.in_combat = False
        self._combat_ended_at = time.monotonic()
        if not quiet:
            logging.info("combat ended (hud=%.2f)", self.hud_score)
            self._write_status("watching", force=True)

    def _trigger_defense(
        self, action: str, roi_bgr: np.ndarray, scores: dict[str, float],
        mode: str, hwnd: int, cx: int, cy: int,
    ) -> None:
        now = time.monotonic()
        was_holding = self.lmb_mode is not None
        self._release_lmb()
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
            if was_holding and self.enabled and self.in_combat:
                self._hold_lmb(mode, hwnd, cx, cy)

        if action == "parry":
            self.parries += 1
        else:
            self.dodges += 1
        self.last_action = f"{action} [{mode}] (p={scores.get('parry_score', 0):.2f} d={scores.get('dodge_score', 0):.2f})"
        self._active_prompt = action
        self._prompt_fired_at = now
        self._prompt_absent_since = 0.0
        logging.info(
            "TRIGGER %s #%d [%s] %s",
            action.upper(), self.parries if action == "parry" else self.dodges, mode, scores,
        )
        self._save_snap(f"{action}_{mode}", roi_bgr, scores)
        self._write_status("fighting_bg" if mode == "bg" else "fighting", force=True)

    def run(self) -> str:
        logging.info(
            "combat assist ready (on=%s dry_run=%s no_game=%s parry=%s dodge=%s lock=%s bg=%s hud=%s)",
            self.enabled, self.dry_run, self.no_game, self.auto_parry, self.auto_dodge, self.auto_lock,
            self.allow_background, "always-hold" if self.hud is None else "casual-mode badge",
        )
        self._poll_desired()
        self._write_status(self._idle_state(), force=True)
        steps = 0
        exit_reason = "done"

        try:
            while True:
                if self.stop_file and self.stop_file.exists():
                    exit_reason = "stop-file"
                    break

                pressed = self.keys.poll()
                self._poll_desired()

                if self.no_game:
                    if VK_F9 in pressed:
                        self.set_enabled(not self.enabled, "f9")
                    steps += 1
                    logging.info("step %d (no-game, on=%s)", steps, self.enabled)
                    if self.max_steps and steps >= self.max_steps:
                        exit_reason = "max-steps"
                        break
                    time.sleep(0.05)
                    continue

                hwnd = window.find_game_window()
                if not hwnd:
                    self._exit_combat(quiet=True)
                    self.pause_reason = "waiting for Silver Palace"
                    self._write_status("waiting" if self.enabled else "off")
                    time.sleep(0.4)
                    continue

                fg = window.is_foreground(hwnd)
                if VK_F9 in pressed and fg:  # F9 typed in another app is not for us
                    self.set_enabled(not self.enabled, "f9")
                if not self.enabled:
                    self._release_lmb()
                    self.pause_reason = ""
                    self._write_status("off")
                    if VK_INSERT in pressed and not window.is_minimized(hwnd):
                        rect = window.client_rect(hwnd)
                        if rect and rect[2] >= 320 and rect[3] >= 240:
                            if fg:
                                rx, ry, rw, rh = roi_rect(rect)
                                roi = capture.capture_screen_bgr(rx, ry, rw, rh)
                            else:
                                rx, ry, rw, rh = roi_rect_local(rect[2], rect[3])
                                roi = self._win_cap.capture_roi_bgr(hwnd, rect[2], rect[3], rx, ry, rw, rh)
                            if roi is not None:
                                _, sc = self.detector.detect(roi, rect[3])
                                self._save_snap("manual", roi, sc)
                    time.sleep(0.06)
                    continue

                if window.is_minimized(hwnd):
                    self._release_lmb()
                    self.pause_reason = "window minimized (keep open behind other apps)"
                    self._write_status("paused")
                    time.sleep(0.15)
                    continue

                rect = window.client_rect(hwnd)
                if not rect or rect[2] < 320 or rect[3] < 240:
                    self._release_lmb()
                    time.sleep(0.1)
                    continue

                cx, cy = rect[2] // 2, rect[3] // 2
                if fg:
                    if is_cursor_visible():
                        self._release_lmb()
                        self.pause_reason = "menu / cursor visible"
                        self._write_status("paused")
                        time.sleep(0.08)
                        continue
                    mode = "fg"
                else:
                    if not self.allow_background:
                        self._release_lmb()
                        self.pause_reason = "game unfocused"
                        self._write_status("paused")
                        time.sleep(0.12)
                        continue
                    mode = "bg"

                self.pause_reason = ""
                t0 = time.monotonic()
                self._check_hud(mode, hwnd, rect, t0)
                self._update_combat(mode, hwnd, cx, cy, t0)

                if mode == "fg":
                    rx, ry, rw, rh = roi_rect(rect)
                    roi = capture.capture_screen_bgr(rx, ry, rw, rh)
                else:
                    rx, ry, rw, rh = roi_rect_local(rect[2], rect[3])
                    roi = self._win_cap.capture_roi_bgr(hwnd, rect[2], rect[3], rx, ry, rw, rh)
                if roi is None:
                    time.sleep(0.025)
                    continue

                action, scores = self.detector.detect(
                    roi, rect[3], check_parry=self.auto_parry, check_dodge=self.auto_dodge
                )
                scores["hud"] = round(self.hud_score, 3)

                if VK_INSERT in pressed:
                    self._save_snap(f"manual_{mode}", roi, scores)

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
                    self._trigger_defense(action, roi, scores, mode, hwnd, cx, cy)

                steps += 1
                if self.max_steps and steps >= self.max_steps:
                    exit_reason = "max-steps"
                    break

                if self.in_combat:
                    self._write_status("fighting_bg" if mode == "bg" else "fighting")
                else:
                    self._write_status("watching")
                elapsed = time.monotonic() - t0
                # Out of a fight a prompt is rare (only before the badge is confirmed): poll slower.
                period = (0.016 if mode == "fg" else 0.025) if self.in_combat else 0.05
                if period - elapsed > 0.002:
                    time.sleep(period - elapsed)
        except Exception:
            logging.exception("unhandled error in combat assist")
            exit_reason = "error"
        finally:
            self._release_lmb()
            self._win_cap.close()
            self._hud_cap.close()
            self.in_combat = False
            self._write_status("stopped", force=True)
            logging.info("exit: %s (parries=%d dodges=%d)", exit_reason, self.parries, self.dodges)
        return exit_reason


def run_self_test() -> None:
    """Synthesize 1080p, 1440p, and 2160p UMG_FoolProof_Pop frames and benchmark detection."""
    det = PromptDetector()
    bg_path = ASSETS_DIR / "bg01.png"
    bg_rgba = cv2.imread(str(bg_path), cv2.IMREAD_UNCHANGED) if bg_path.is_file() else None
    rmb_rgba = cv2.imread(str(ASSETS_DIR / "rmb.png"), cv2.IMREAD_UNCHANGED)
    shift_rgba = cv2.imread(str(ASSETS_DIR / "shift.png"), cv2.IMREAD_UNCHANGED)

    rng = np.random.default_rng(42)

    def composite(canvas: np.ndarray, sprite: np.ndarray, cx: int, cy: int, scale: float) -> None:
        sh, sw = sprite.shape[:2]
        nw, nh = max(4, int(round(sw * scale))), max(4, int(round(sh * scale)))
        rs = cv2.resize(sprite, (nw, nh), interpolation=cv2.INTER_AREA)
        ch, cw = canvas.shape[:2]
        x0, y0 = cx - nw // 2, cy - nh // 2
        sx0, sy0 = max(0, -x0), max(0, -y0)
        dx0, dy0 = max(0, x0), max(0, y0)
        dx1, dy1 = min(cw, x0 + nw), min(ch, y0 + nh)
        sx1, sy1 = sx0 + (dx1 - dx0), sy0 + (dy1 - dy0)
        if dx1 <= dx0 or dy1 <= dy0:
            return
        roi = canvas[dy0:dy1, dx0:dx1]
        sub = rs[sy0:sy1, sx0:sx1]
        a = sub[:, :, 3:4].astype(np.float32) / 255.0
        roi[:] = (sub[:, :, :3].astype(np.float32) * a + roi.astype(np.float32) * (1.0 - a)).astype(np.uint8)

    total = 0
    times_ms: list[float] = []
    for res_w, res_h in ((1920, 1080), (2560, 1440), (3840, 2160)):
        scale_h = res_h / 1080.0
        rw = int(round(res_w * (ROI_X1 - ROI_X0)))
        rh = int(round(res_h * (ROI_Y1 - ROI_Y0)))
        cx, cy = rw // 2, rh // 2

        # 1. Clean noise / textured background -> must NOT false-trigger!
        blank = rng.integers(30, 190, size=(rh, rw, 3), dtype=np.uint8)
        blank = cv2.GaussianBlur(blank, (7, 7), 0)
        act, sc = det.detect(blank, res_h)
        assert act is None, f"False positive on blank {res_w}x{res_h}: {act} {sc}"
        total += 1

        # 2. Composite Parry (RMB) & Dodge (Shift) at realistic live RichText scales (0.48..0.64)
        for expected, sprite, caption in (("parry", rmb_rgba, "Parry"), ("dodge", shift_rgba, "Dodge")):
            for sprite_scale in (0.48, 0.53, 0.62):
                frame = blank.copy()
                if bg_rgba is not None:
                    composite(frame, bg_rgba, cx, cy, scale_h * 0.95)
                composite(frame, sprite, cx, cy - int(12 * scale_h), scale_h * sprite_scale)
                # Draw warm-gold caption underneath (#F0E5A6 -> BGR (166, 229, 240))
                cv2.putText(
                    frame, caption, (cx - int(36 * scale_h), cy + int(42 * scale_h)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85 * scale_h, (166, 229, 240), max(1, int(2 * scale_h)),
                    cv2.LINE_AA,
                )
                t0 = time.perf_counter()
                act, sc = det.detect(frame, res_h)
                times_ms.append((time.perf_counter() - t0) * 1000.0)
                assert act == expected, f"Missed {expected} at {res_w}x{res_h} s={sprite_scale}: got {act} {sc}"
                total += 1

    print(
        f"PASS: {total}/{total} synthetic prompt tests (1080p/1440p/2160p, 0 false positives) "
        f"median={np.median(times_ms):.2f} ms  max={np.max(times_ms):.2f} ms"
    )
    _self_test_hud()
    _self_test_engage()
    _self_test_toggle()


def _self_test_hud() -> None:
    """The combat HUD cue on real frames: every combat frame in, every out-of-combat frame out."""
    hud = CombatHud()
    pos = sorted((FRAMES / "combat/real_frames").glob("*.jpg"))
    real = FRAMES / "hilbert/real"
    neg = sorted(real.glob("*.jpg")) + [real / "store.png"] + sorted((FRAMES / "hilbert/live/snaps").glob("*.jpg"))
    if not (pos and list(real.glob("door_*.jpg")) and (real / "store.png").is_file()):
        print(f"SKIP: combat HUD cue (no real frames under {FRAMES})")
        return
    pos_scores, times_ms = [], []
    for p in pos:
        im = cv2.imread(str(p))
        for size in (None, (1280, 720), (1920, 1080), (3840, 2160)):
            frame = im if size is None else cv2.resize(im, size, interpolation=cv2.INTER_AREA)
            t0 = time.perf_counter()
            sc = hud.frame_score(frame)
            times_ms.append((time.perf_counter() - t0) * 1000.0)
            assert sc >= HUD_SCORE, f"combat HUD missed on {p.name} {frame.shape[1]}x{frame.shape[0]}: {sc:.3f}"
            pos_scores.append(sc)
    neg_scores = []
    for p in neg:
        sc = hud.frame_score(cv2.imread(str(p)))
        assert sc < HUD_SCORE, f"combat HUD false positive on {p.name}: {sc:.3f}"
        neg_scores.append(sc)
    print(
        f"PASS: combat HUD cue on {len(pos_scores)} combat frames (min {min(pos_scores):.2f}) and "
        f"{len(neg_scores)} out-of-combat frames (max {max(neg_scores):.2f}), threshold {HUD_SCORE}, "
        f"median={np.median(times_ms):.2f} ms"
    )


def _self_test_engage() -> None:
    """Hold LMB only in a fight: real combat / out-of-combat frames fed at the 5 Hz HUD rate."""
    hud = CombatHud()
    fight_p, calm_p = FRAMES / "combat/real_frames/f_0001.jpg", FRAMES / "hilbert/real/door_far.jpg"
    if fight_p.is_file() and calm_p.is_file():
        fight, calm = hud.frame_score(cv2.imread(str(fight_p))), hud.frame_score(cv2.imread(str(calm_p)))
    else:
        fight, calm = HUD_SCORE + 0.2, HUD_SCORE - 0.2
    with tempfile.TemporaryDirectory() as td:
        a = CombatAssist(dry_run=True, no_game=True, start_enabled=True, live_dir=Path(td))
        held: list[bool] = []
        for i, score in enumerate([calm] + [fight] * 2 + [calm] * 9 + [fight] * 2):
            a._note_hud(score, i * HUD_EVERY_S)
            a._update_combat("fg", 0, 0, 0, i * HUD_EVERY_S)
            held.append(a.lmb_mode == "fg")
        # t: 0.0 calm, 0.2 one hit, 0.4 second hit -> hold; last badge 0.4 -> release at 2.2 (>= 1.75 s);
        # badge back at 2.4 (one hit) and 2.6 (hold again)
        want = [False, False, True] + [True] * 8 + [False, False, True]
        assert held == want, f"LMB held {held} != {want}"
        a._update_combat("bg", 0, 0, 0, 2.7)
        assert a.lmb_mode == "bg", "fg -> bg switch keeps holding"
        a.set_enabled(False, "test")
        assert a.lmb_mode is None and not a.in_combat, "OFF releases LMB"
    print("PASS: LMB held only while the combat HUD is up (2 hits in, 1.75 s out), OFF releases it")


def _self_test_toggle() -> None:
    """F9 flips ON/OFF without exiting, Esc changes nothing, desired.txt switches it too."""
    with tempfile.TemporaryDirectory() as td:
        live = Path(td)
        a = CombatAssist(dry_run=True, no_game=True, start_enabled=True, max_steps=7, live_dir=live)
        desired = live / "desired.txt"
        seen: list[bool] = []
        script = {1: {VK_ESCAPE}, 2: {VK_F9}, 3: {VK_F9}}

        class Keys:
            n = 0

            def poll(self) -> set[int]:
                seen.append(a.enabled)
                n, self.n = self.n, self.n + 1
                if n == 4:
                    desired.write_text("off", encoding="utf-8")
                if n == 5:
                    desired.write_text("on", encoding="utf-8")
                return set(script.get(n, ()))

        a.keys = Keys()
        reason = a.run()
        seen.append(a.enabled)
        # poll:  0 start, 1 Esc, 2 F9, 3 F9, 4 desired off, 5 desired on, 6, end
        want = [True, True, True, False, True, False, True, True]
        assert seen == want, f"ON/OFF sequence {seen} != {want}"
        assert reason == "max-steps", f"process exited early: {reason}"
        st = json.loads((live / "status.json").read_text(encoding="utf-8"))
        assert st["enabled"] is True and st["toggleSeq"] == 2 and st["toggledAt"] > 0, st
        assert desired.read_text(encoding="utf-8") == "on"
    print("PASS: F9 toggles ON/OFF/ON without exiting, Esc leaves it ON, desired.txt off/on applied")


def main() -> None:
    ap = argparse.ArgumentParser(description="Silver Palace Casual Mode Combat Assist")
    ap.add_argument("--dry-run", action="store_true", help="Detect only; send no keyboard/mouse input")
    ap.add_argument("--no-game", action="store_true", help="Run without requiring Silver Palace window")
    ap.add_argument("--start-enabled", action="store_true", help="Start ON (desired.txt, if present, wins)")
    ap.add_argument("--max-steps", type=int, default=0, help="Stop after N ticks (0 = unlimited)")
    ap.add_argument("--no-parry", action="store_true", help="Disable auto-parry (RMB)")
    ap.add_argument("--no-dodge", action="store_true", help="Disable auto-dodge (Left Shift)")
    ap.add_argument("--no-lock", action="store_true", help="Disable auto lock-on (Middle Mouse) when a fight starts")
    ap.add_argument("--no-background", action="store_true", help="Pause when Silver Palace is unfocused")
    ap.add_argument("--stop-file", type=Path, default=None, help="Exit cleanly when this file appears")
    ap.add_argument("--log-file", type=Path, default=LIVE_DIR / "combat.log")
    ap.add_argument("--always-hold", action="store_true", help="Hold LMB whenever ON (skip the combat HUD check)")
    ap.add_argument("--desired-file", type=Path, default=None, help="on/off control file (default <log dir>/desired.txt)")
    ap.add_argument("--self-test", action="store_true", help="Run synthetic prompt + real-frame HUD + ON/OFF tests")
    ap.add_argument("--build-hud-template", type=Path, metavar="FRAME", help="Write the HUD template from a combat frame")
    args = ap.parse_args()

    if args.self_test:
        run_self_test()
        return
    if args.build_hud_template:
        print(CombatHud.build_template(args.build_hud_template))
        return

    args.log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname).1s %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.FileHandler(args.log_file, encoding="utf-8"), logging.StreamHandler()],
    )

    assist = CombatAssist(
        auto_parry=not args.no_parry,
        auto_dodge=not args.no_dodge,
        auto_lock=not args.no_lock,
        allow_background=not args.no_background,
        always_hold=args.always_hold,
        dry_run=args.dry_run,
        no_game=args.no_game,
        start_enabled=args.start_enabled,
        max_steps=args.max_steps,
        stop_file=args.stop_file,
        live_dir=args.log_file.parent,
        desired_file=args.desired_file,
    )
    assist.run()


if __name__ == "__main__":
    main()
