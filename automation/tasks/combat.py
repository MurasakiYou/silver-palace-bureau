"""Silver Palace Casual Mode Combat Assist (zero-injection external vision + SendInput).

How Silver Palace Casual Mode works (verified from c_UMG_FoolProof_Pop.luac,
SMC_Common_BattleDynamicUI.luac, and UMG_FoolProof_Pop.uasset):
  - Holding Basic Attack (LMB) automatically runs your character's preset combo plus
    Auto-Ultimate, Auto-Execute, and Auto-Character-Switch (~92% Classic DPS).
  - Before an enemy hit lands, Time Dilation slows combat and opens `UMG_FoolProof_Pop`
    at bottom-center (anchor 0.5, 1.0; offset Top -363 at 1080p -> y ≈ 0.664):
      * Parry (yellow flash): RightMouseButton icon (`img_shortcutkey_pc_mouse_right`) + gold "Parry" -> RMB
      * Dodge (red flash):    LeftShift icon (`img_shortcutkey_pc_shift`) + gold "Dodge" -> Left Shift
      * With a gamepad the same prompt shows Xbox LB / A or PlayStation L1 / Cross icons
        (DT_RichImageData / DT_RichImageData_PS); they are matched too and answered with RMB / Shift.

ON by default: the Bureau starts it with the game. While ON it waits for a fight:
  - The right-side combat column shows Lock-On / Dodge / Parry (锁定 / 闪避 / 化解).
    Match available key-hint templates, then fall back to the language-independent circle icon
    of the "Casual Mode ◎" badge (`UMG_EasyMode` inside c_UMG_CharacterSkillButtonNewV3_PC).
  - Parry / Dodge prompts are answered only while the combat HUD is up (seen within 1.75 s): on their own, scenery
    such as a railing scores up to 0.77 as the RMB icon and made the character attack in town (live 2026-12-22).
  - Visible foreground cursor: pause on Alt or missing combat HUD, otherwise post to the game.
  - During foreground controller play or a visible-cursor return, refresh a potentially stale attack hold.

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

# (device, sprite stem, score threshold). Both Fighting presets in 1.0.1.26 use
# LeftShoulder and FaceButton_Bottom. Keep the older LeftTrigger as a fallback.
PROMPTS: dict[str, tuple[tuple[str, str, float], ...]] = {
    "parry": (("pc", "rmb", 0.74), ("xbox", "xbox_lb", 0.65), ("ps", "ps_lb", 0.65),
              ("xbox", "xbox_lt", 0.65), ("ps", "ps_lt", 0.65)),
    "dodge": (("pc", "shift", 0.74), ("xbox", "xbox_a", 0.65), ("ps", "ps_a", 0.65)),
}
PAD_SNAP_SCORE = 0.55  # --dry-run: save the ROI when a gamepad icon scores this high (calibration frames)

# Combat HUD cue: the "Casual Mode ◎" badge (adaptive modes) plus the three right-side combat key-hint
# labels ("Lock-On", "Dodge", "Parry" — always shown in InputState.Fighting on PC and controller, even
# when Casual Mode ◎ is hidden in open-world fights). Masked to glyph + 1px dark outline so bright walls
# and sky never pull the match down (204 combat frames >= 0.793 across 720p-4K; 47 non-combat <= 0.290).
# Boxes are in client-height units because the widget is right-anchored and scales with height:
# (left, right) measured from the right edge, then (top, bottom).
HUD_TEMPLATE = ASSETS_DIR / "hud_casual.png"
HUD_TEXT_TEMPLATES = (
    "hud_lockon.png", "hud_dodge.png", "hud_parry.png",
    "hud_lockon_zh.png", "hud_dodge_zh.png", "hud_parry_zh.png",
)
HUD_BOX = (0.1764, 0.0597, 0.4583, 0.4889)  # the badge on a 2560x1440 combat frame (template crop)
HUD_ROI = (0.24, 0.02, 0.40, 0.65)          # covers Casual Mode ◎, Lock-On, Parry, and Dodge
HUD_NORM = 1080.0
HUD_SCALES = (0.95, 1.0, 1.05)
HUD_SCORE = 0.60       # masked combat labels >= 0.79 (non-combat <= 0.29); Casual Mode >= 0.68 (non-combat <= 0.48)
HUD_FAST_PASS = 0.72   # short-circuit remaining masked HUD templates once we have a decisive hit
HUD_EVERY_S = 0.15     # ~6.7 Hz (~2.6 ms in combat, ~6 ms idle) -> 2 hits engage in 0.15-0.30 s
HUD_HITS = 2           # consecutive hits before it counts as a fight
HUD_BLINK_S = 0.45      # HUD back after this long mid-fight (ultimate, character switch): press LMB afresh
COMBAT_END_S = 1.75    # badge gone this long = fight over, release LMB
RELOCK_AFTER_S = 5.0   # MMB toggles lock-on: only tap it when the last fight ended this long ago
REPRESS_LMB_AFTER_S = 0.55       # fresh LMB rising edge after Parry/Dodge counter finishes so Casual Mode resumes combos
FOCUS_SETTLE_S = (0.15, 0.45)  # UE can flush held buttons on either side of Alt-Tab
BG_FOCUS_REPRESS_S = 0.15        # quick bg LMB refresh when another foreground window changes while fighting in bg
LMB_WATCH_S = 0.35               # min interval between foreground VK_LBUTTON re-hold checks
HOLD_REFRESH_S = 1.25            # avoid interrupting combos on every gamepad packet

# Win32 virtual keys (avoid F1-F6 game binds, Alt cursor reveal, F11/F12)
VK_LBUTTON = 0x01
VK_MENU = 0x12
VK_ESCAPE = 0x1B
VK_INSERT = 0x2D
VK_F9 = 0x78
VK_F10 = 0x79
CURSOR_SHOWING = 0x00000001

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND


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


class _XInputState(ctypes.Structure):
    _fields_ = [
        ("packet", wintypes.DWORD), ("buttons", wintypes.WORD),
        ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
        ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short),
    ]

    def active(self) -> bool:
        # XInput's trigger threshold and thumbstick dead zones exclude idle drift.
        return bool(self.buttons or max(self.lt, self.rt) > 30
                    or self.lx**2 + self.ly**2 > 7849**2 or self.rx**2 + self.ry**2 > 8689**2)


class GamepadActivity:
    """Read-only XInput. Poll connected slots at HUD cadence and back off on empty slots."""

    def __init__(self) -> None:
        self._read = None
        self._retry_at = [0.0] * 4
        for dll in ("xinput1_4", "xinput9_1_0"):
            try:
                self._read = ctypes.WinDLL(dll).XInputGetState
            except (OSError, AttributeError):
                continue
            self._read.argtypes = [wintypes.DWORD, ctypes.POINTER(_XInputState)]
            self._read.restype = wintypes.DWORD
            break

    def active(self, now: float) -> bool:
        if self._read is None:
            return False
        state = _XInputState()
        for slot, retry in enumerate(self._retry_at):
            if now < retry:
                continue
            if self._read(slot, ctypes.byref(state)) != 0:
                self._retry_at[slot] = now + 3.0
            elif state.active():
                return True
        return False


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


def _crop_opaque(rgba: np.ndarray, alpha_thresh: int = 128) -> tuple[np.ndarray, np.ndarray]:
    """Tight-crop an RGBA sprite and composite onto UMG_FoolProof_Pop's dark halo (#161412)
    so OpenCV's FFT-accelerated unmasked TM_CCOEFF_NORMED runs in <4 ms across all scales.
    Returns (BGR composite, cropped alpha)."""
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
    return comp, crop[:, :, 3]


def _masked_ccoeff(patch: np.ndarray, tmpl: np.ndarray, mask: np.ndarray) -> float:
    """TM_CCOEFF_NORMED over the icon's opaque pixels only."""
    if patch.shape != tmpl.shape:
        return -1.0
    p = patch[mask].astype(np.float32)
    t = tmpl[mask].astype(np.float32)
    p -= p.mean(0)
    t -= t.mean(0)
    d = float(np.sqrt((p * p).sum() * (t * t).sum()))
    return float((p * t).sum()) / d if d > 0 else 0.0


class PromptDetector:
    """Fast FFT BGR template matcher for Casual Mode's UMG_FoolProof_Pop (Parry / Dodge; PC, Xbox, PS icons)."""

    def __init__(self, assets_dir: Path = ASSETS_DIR) -> None:
        self.assets_dir = Path(assets_dir)
        self._raw: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._pad: set[str] = set()
        missing: list[str] = []
        for dev, name, _ in (c for checks in PROMPTS.values() for c in checks):
            p = self.assets_dir / f"{name}.png"
            if not p.is_file():
                if dev != "pc":  # gamepad icons are optional: older asset folders only hold rmb/shift
                    missing.append(name)
                    continue
                raise FileNotFoundError(
                    f"Missing combat template {p}."
                )
            rgba = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            if rgba is None or rgba.ndim != 3 or rgba.shape[2] != 4:
                raise ValueError(f"Expected 4-channel RGBA PNG at {p}")
            self._raw[name] = _crop_opaque(rgba)
            if dev != "pc":
                self._pad.add(name)
        if missing:
            logging.warning(
                "gamepad prompt icons missing (%s): only keyboard prompts are answered", ", ".join(missing)
            )

        self._bank: dict[str, list[tuple[float, np.ndarray, np.ndarray, np.ndarray | None]]] = {}
        self._preferred_scale_idx: dict[str, int] = {name: 2 for name in self._raw}
        self._build_bank()

    def _build_bank(self) -> None:
        """Build templates once in normalized 720p space (gray for fast sweep + BGR verify; gamepad icons also
        get an opaque-pixel mask)."""
        scale_base = NORM_HEIGHT / 1080.0
        bank: dict[str, list[tuple[float, np.ndarray, np.ndarray, np.ndarray | None]]] = {}
        for name, (bgr, alpha) in self._raw.items():
            items: list[tuple[float, np.ndarray, np.ndarray, np.ndarray | None]] = []
            oh, ow = bgr.shape[:2]
            for s in SCALES_1080:
                f = s * scale_base
                nw, nh = max(8, int(round(ow * f))), max(8, int(round(oh * f)))
                interp = cv2.INTER_AREA if f < 1.0 else cv2.INTER_LINEAR
                tb = cv2.resize(bgr, (nw, nh), interpolation=interp)
                tg = cv2.cvtColor(tb, cv2.COLOR_BGR2GRAY)
                m = cv2.resize(alpha, (nw, nh), interpolation=interp) >= 128 if name in self._pad else None
                if m is not None and name.endswith("_lb"):
                    # The shoulder's rim picks up the flash through its translucent
                    # border. Score the lettering and dark key face inside it.
                    m[:2, :] = m[-2:, :] = m[:, :2] = m[:, -2:] = False
                items.append((s, tg, tb, m))
            bank[name] = items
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
        self, roi_gray: np.ndarray, roi_bgr: np.ndarray, name: str, thresh: float
    ) -> tuple[float, float, tuple[int, int, int, int], float]:
        """Return (bgr_score, gold_ratio, (x, y, tw, th), matched_scale) for one template."""
        items = self._bank[name]
        pref = self._preferred_scale_idx.get(name, 2)
        order = [pref] + [i for i in range(len(items)) if i != pref]

        best_score = -1.0
        best_box = (0, 0, 0, 0)
        best_scale = 0.0
        best_idx = pref
        rh, rw = roi_gray.shape[:2]

        for idx in order:
            s, tg, tb, m = items[idx]
            th, tw = tg.shape[:2]
            if th >= rh or tw >= rw:
                continue
            # Normalized real prompts are centered within 1 px horizontally
            # and 2-3 px below center. Allow for animation and pixel rounding.
            # Searching the full diagnostic crop matched scenery (155915_931).
            x0, y0 = max(0, (rw - tw) // 2 - 8), max(0, (rh - th) // 2 - 12)
            area = roi_gray[y0:(rh + th) // 2 + 12, x0:(rw + tw) // 2 + 8]
            res = cv2.matchTemplate(area, tg, cv2.TM_CCOEFF_NORMED)
            _, sc, _, (x, y) = cv2.minMaxLoc(res)
            x, y = x + x0, y + y0
            patch = roi_bgr[y : y + th, x : x + tw]
            if m is not None:
                if sc < 0.30:  # skip the more expensive color check on weak gray peaks
                    continue
                # Gamepad icons are round / slanted: their transparent corners show the game scene, which drags
                # the unmasked score of a hit down to 0.52-0.66. Re-score this scale's peak on the opaque pixels.
                sc = _masked_ccoeff(patch, tb, m)
            elif sc >= thresh - 0.05 and patch.shape == tb.shape:
                # Verify full BGR color correlation at this scale's peak (rejects non-gold shapes). Per scale, so
                # a gray early exit can no longer hide the scale that verifies (live snap 232836: 0.73 vs 0.77).
                sc = float(cv2.matchTemplate(patch, tb, cv2.TM_CCOEFF_NORMED)[0, 0])
            if sc > best_score:
                best_score = float(sc)
                best_box = (int(x), int(y), tw, th)
                best_scale = s
                best_idx = idx
            if idx == pref and best_score >= thresh + (0.15 if m is not None else 0.04):
                break

        gold = 0.0
        if best_score >= thresh:
            gold = self._gold_caption_ratio(roi_bgr, *best_box)  # logged only
            self._preferred_scale_idx[name] = best_idx
        return best_score, gold, best_box, best_scale

    def detect(
        self, roi_bgr: np.ndarray, client_h: int, *, check_parry: bool = True, check_dodge: bool = True
    ) -> tuple[str | None, dict[str, float | str]]:
        """Detect active Casual Mode prompt in the bottom-center ROI.

        Returns `(action, debug_scores)` where action is `'parry'`, `'dodge'`, or `None`. Per action the
        scores hold the winning (or best) template's `_score/_gold/_scale/_dev/_icon`; `pad_score` is the best
        gamepad icon score of this frame.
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
        scores: dict[str, float | str] = {"pad_score": 0.0}
        winner: str | None = None
        winner_score = -1.0

        for kind, enabled in (("parry", check_parry), ("dodge", check_dodge)):
            if not enabled:
                continue
            # Compare all pad icons on this frame. Xbox LB also scores 0.667
            # against PS L2, so the first device over threshold can be wrong.
            best = (-1.0, 0.0, 0.0, "pc", "")
            hit = False
            for dev, name, thresh in PROMPTS[kind]:
                if name not in self._bank:
                    continue
                sc, gold, _, scale = self._match_one(roi_gray, roi_720, name, thresh)
                if dev != "pc":
                    scores["pad_score"] = round(max(float(scores["pad_score"]), sc), 3)
                if (sc >= thresh, sc) > (hit, best[0]):
                    best = (sc, gold, scale, dev, name)
                    hit = sc >= thresh
            sc, gold, scale, dev, name = best
            scores[f"{kind}_score"] = round(sc, 3)
            scores[f"{kind}_gold"] = round(gold, 4)
            scores[f"{kind}_scale"] = scale
            scores[f"{kind}_dev"] = dev
            scores[f"{kind}_icon"] = name
            if hit and sc > winner_score:
                winner, winner_score = kind, sc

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
    """Match masked combat hints (English and optional Simplified Chinese) or the Casual Mode badge."""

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
        # Masked text+outline templates (glyph > 110 dilated 3x3 -> white letters + 1px dark stroke only)
        self._masked_bank: list[tuple[np.ndarray, np.ndarray]] = []
        kernel = np.ones((3, 3), np.uint8)
        for name in HUD_TEXT_TEMPLATES:
            tp = path.parent / name
            if not tp.is_file():
                continue
            tm = cv2.imread(str(tp), cv2.IMREAD_GRAYSCALE)
            if tm is None:
                continue
            mask = cv2.dilate((tm > 110).astype(np.uint8) * 255, kernel)
            self._masked_bank.append((tm, mask))

    def score(self, roi_bgr: np.ndarray, client_h: int) -> float:
        g = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)
        f = HUD_NORM / float(client_h)
        if abs(f - 1.0) > 1e-3:
            g = cv2.resize(g, None, fx=f, fy=f, interpolation=cv2.INTER_AREA if f < 1 else cv2.INTER_LINEAR)
        best = -1.0
        for t, m in self._masked_bank:
            if t.shape[0] <= g.shape[0] and t.shape[1] <= g.shape[1]:
                r = cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED, mask=m)
                r = np.nan_to_num(r, nan=0.0, posinf=0.0, neginf=0.0)
                best = max(best, float(r.max()))
                if best >= HUD_FAST_PASS:
                    return best
        if best < HUD_SCORE:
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
        assets_dir: Path = ASSETS_DIR,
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

        self.detector = PromptDetector(assets_dir)
        # None: hold LMB whenever ON (--always-hold)
        self.hud = None if always_hold else CombatHud(Path(assets_dir) / HUD_TEMPLATE.name)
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
        self._hud_roi: np.ndarray | None = None
        self._hud_checked_at = 0.0
        self._combat_ended_at = float("-inf")
        self._repress_times: list[float] = []  # sorted timestamps to re-tap LMB (post-Parry / fg->bg settle)
        self._repress_count = 0
        self._last_bg_fg_hwnd = 0
        self._lmb_watch_at = 0.0
        self._gamepad = GamepadActivity()
        self._refresh_after = 0.0
        self._pad_activity = False
        self._pad_snap_at = 0.0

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

    def _pause(self, reason: str) -> None:
        changed = self.pause_reason != reason
        if changed:
            logging.info("paused: %s (mode=%s hud=%.2f)", reason, self.lmb_mode, self.hud_score)
        self._release_lmb()
        self._repress_times.clear()
        self.pause_reason = reason
        self._write_status("paused", force=changed)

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
                # Focus may have changed during capture, a defense tap or the up/down delay.
                if not window.is_foreground(hwnd) or is_cursor_visible():
                    return
                inputs.mouse_down("left")
            elif mode == "bg" and hwnd:
                self._bg_hwnd = hwnd
                self._bg_xy = (cx, cy)
                inputs.post_activate(hwnd)
                time.sleep(0.01)
                inputs.post_mouse_down(hwnd, "left", cx, cy)
        self.lmb_mode = mode
        self._refresh_after = time.monotonic() + HOLD_REFRESH_S
        self._pad_activity = False

    def _refresh_foreground_hold(self, mode: str, hwnd: int, cx: int, cy: int, now: float) -> None:
        """Called after a fresh fighting HUD and no defense, only with the game in front.

        VK_LBUTTON cannot tell whether UE still sees the down, and posted
        holds have no OS button state. Retain T80's posted path while visible.
        """
        if not self.in_combat or self.lmb_mode != mode or self._repress_times:
            return
        if mode == "fg" and self._gamepad.active(now):
            self._pad_activity = True
        if now < self._refresh_after or (mode == "fg" and not self._pad_activity):
            return
        if not window.is_foreground(hwnd) or user32.GetAsyncKeyState(VK_MENU) & 0x8000:
            return
        if is_cursor_visible() != (mode == "bg"):
            return
        logging.debug("refreshing foreground LMB (%s)", "visible cursor" if mode == "bg" else "controller")
        self._repress_lmb(mode, hwnd, cx, cy)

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
            snaps = sorted(self.snaps_dir.glob("*.png"), key=lambda p: p.stat().st_mtime)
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
    def _check_hud(self, mode: str, hwnd: int, rect: tuple[int, int, int, int], now: float,
                   *, force: bool = False) -> bool:
        """Return True only for a fresh combat HUD hit."""
        if self.hud is None or (not force and now - self._hud_checked_at < HUD_EVERY_S):
            return False
        self._hud_checked_at = now
        w, h = rect[2], rect[3]
        x, y, rw, rh = hud_rect_local(w, h)
        if mode == "fg":
            roi = capture.capture_screen_bgr(rect[0] + x, rect[1] + y, rw, rh)
        else:
            roi = self._hud_cap.capture_roi_bgr(hwnd, w, h, x, y, rw, rh)
        self._hud_roi = roi
        self._note_hud(self.hud.score(roi, h) if roi is not None else 0.0, now)
        return self.hud_score >= HUD_SCORE

    def _note_hud(self, score: float, now: float) -> None:
        self.hud_score = score
        if score >= HUD_SCORE:
            if self.in_combat and now - self._hud_seen_at >= HUD_BLINK_S:
                self._schedule_repress(now)  # the game may have dropped the held button while the HUD was hidden
            self._hud_hits += 1
            self._hud_seen_at = now
        else:
            self._hud_hits = 0

    def _schedule_repress(self, at: float) -> None:
        if any(abs(t - at) < 0.06 for t in self._repress_times):
            return
        self._repress_times.append(at)
        self._repress_times.sort()
        if len(self._repress_times) > 4:
            self._repress_times = self._repress_times[:4]

    def _repress_lmb(self, mode: str, hwnd: int, cx: int, cy: int) -> None:
        self._release_lmb()
        if not self.dry_run:
            time.sleep(0.025)
        self._hold_lmb(mode, hwnd, cx, cy)
        if self.lmb_mode == mode:
            self._repress_count += 1

    def _update_combat(
        self, mode: str, hwnd: int, cx: int, cy: int, now: float, fg_hwnd: int = 0
    ) -> None:
        """Fight while the combat HUD is up (2 hits to start, 1.75 s gone to stop); always with --always-hold."""
        if self.hud is None:
            fight = True
        elif self.in_combat:
            fight = now - self._hud_seen_at < COMBAT_END_S
        else:
            fight = self._hud_hits >= HUD_HITS
        if fight and not self.in_combat:
            self._enter_combat(mode, hwnd, cx, cy, now=now, fg_hwnd=fg_hwnd)
        elif not fight and self.in_combat:
            self._exit_combat()
        elif fight and self.lmb_mode != mode:
            logging.info("holding LMB again (%s)", mode)  # back from a menu, or fg <-> bg
            self._hold_lmb(mode, hwnd, cx, cy)
            # VK_LBUTTON can stay down even when the game discarded the first press.
            self._last_bg_fg_hwnd = fg_hwnd if mode == "bg" else 0
            self._repress_times.clear()
            for delay in FOCUS_SETTLE_S:
                self._schedule_repress(now + delay)
            self._write_status("fighting_bg" if mode == "bg" else "fighting", force=True)
        elif fight and self._repress_times and now >= self._repress_times[0]:
            while self._repress_times and now >= self._repress_times[0]:
                self._repress_times.pop(0)
            if self.hud is None or self.hud_score >= HUD_SCORE:
                self._repress_lmb(mode, hwnd, cx, cy)
        elif fight and mode == "bg" and fg_hwnd and fg_hwnd != self._last_bg_fg_hwnd:
            self._last_bg_fg_hwnd = fg_hwnd
            self._schedule_repress(now + BG_FOCUS_REPRESS_S)
        elif (
            fight and mode == "fg" and not self.dry_run
            and now - self._lmb_watch_at >= LMB_WATCH_S
            and not (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
        ):
            self._lmb_watch_at = now
            self.lmb_mode = None
            logging.info("re-holding LMB (fg released)")
            self._hold_lmb(mode, hwnd, cx, cy)

    def _enter_combat(
        self, mode: str, hwnd: int, cx: int, cy: int, prompt: str = "",
        now: float | None = None, fg_hwnd: int = 0,
    ) -> None:
        self.in_combat = True
        now = time.monotonic() if now is None else now
        relock = self.auto_lock and now - self._combat_ended_at >= RELOCK_AFTER_S
        cause = f"prompt={prompt} " if prompt else ""
        logging.info("combat started (%shud=%.2f lock=%s %s)", cause, self.hud_score, relock, mode)
        if relock and not self.dry_run:
            if mode == "fg":
                inputs.mouse_tap("middle", hold=0.055)
            else:
                inputs.post_activate(hwnd)
                inputs.post_mouse_tap(hwnd, "middle", cx, cy, hold=0.055)
            time.sleep(0.04)
        self._hold_lmb(mode, hwnd, cx, cy)
        if mode == "bg":
            self._last_bg_fg_hwnd = fg_hwnd
            for delay in FOCUS_SETTLE_S:
                self._schedule_repress(now + delay)
        else:
            self._last_bg_fg_hwnd = 0
        self._write_status("fighting_bg" if mode == "bg" else "fighting", force=True)

    def _exit_combat(self, quiet: bool = False) -> None:
        self._release_lmb()
        self._repress_times.clear()
        self._last_bg_fg_hwnd = 0
        if not self.in_combat:
            return
        self.in_combat = False
        self._combat_ended_at = time.monotonic()
        if not quiet:
            logging.info("combat ended (hud=%.2f)", self.hud_score)
            if self._hud_roi is not None:  # shows whether the HUD was really gone or just not recognised
                self._save_snap("hud_lost", self._hud_roi, {"hud": round(self.hud_score, 3)})
            self._write_status("watching", force=True)

    def _trigger_defense(
        self, action: str, roi_bgr: np.ndarray, scores: dict[str, float | str],
        mode: str, hwnd: int, cx: int, cy: int, now: float,
    ) -> None:
        if self.hud is not None and now - self._hud_seen_at >= COMBAT_END_S:
            return  # no combat HUD: scenery that looks like the icon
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
        if self.in_combat:
            self._hold_lmb(mode, hwnd, cx, cy)
        else:  # one HUD sighting plus a prompt: no need to wait for the second sighting
            self._enter_combat(mode, hwnd, cx, cy, prompt=action, now=now)
        self._schedule_repress(now + REPRESS_LMB_AFTER_S)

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
        cursor_hwnd = 0

        try:
            while True:
                if self.stop_file and self.stop_file.exists():
                    exit_reason = "stop-file"
                    break

                previous_cursor_hwnd, cursor_hwnd = cursor_hwnd, 0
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

                fg_hwnd = int(user32.GetForegroundWindow() or 0)
                fg = fg_hwnd == hwnd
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
                    self._pause("window minimized (keep open behind other apps)")
                    time.sleep(0.15)
                    continue

                rect = window.client_rect(hwnd)
                if not rect or rect[2] < 320 or rect[3] < 240:
                    self._pause("invalid client area")
                    time.sleep(0.1)
                    continue

                cx, cy = rect[2] // 2, rect[3] // 2
                if not fg and not self.allow_background:
                    self._pause("game unfocused")
                    time.sleep(0.12)
                    continue

                visible = fg and is_cursor_visible()
                if visible and user32.GetAsyncKeyState(VK_MENU) & 0x8000:
                    self._pause("Alt held / cursor visible")
                    time.sleep(0.08)
                    continue

                # Alt-Tab can restore focus without capturing the pointer. Read the
                # screen normally, but target the client center with window messages.
                capture_mode = "fg" if fg else "bg"
                input_mode = "fg" if fg and not visible else "bg"
                t0 = time.monotonic()
                if visible:
                    cursor_hwnd = hwnd
                fresh_hud = self._check_hud(capture_mode, hwnd, rect, t0, force=visible and previous_cursor_hwnd != hwnd)
                if visible and (self.hud is None or not self.hud_score >= HUD_SCORE):
                    self._pause("menu / cursor visible")
                    time.sleep(0.08)
                    continue

                if self.pause_reason:
                    logging.info("resumed %s after %s (foreground=%s cursor=%s)",
                                 input_mode, self.pause_reason, fg, visible)
                elif self.in_combat and bool(previous_cursor_hwnd) != visible:
                    logging.info("combat input %s (foreground=%s cursor=%s)", input_mode, fg, visible)
                self.pause_reason = ""
                self._update_combat(input_mode, hwnd, cx, cy, t0, fg_hwnd=fg_hwnd)

                if fg:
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
                    self._save_snap(f"manual_{capture_mode}", roi, scores)
                    hx, hy, hw, hh = hud_rect_local(rect[2], rect[3])
                    hroi = (
                        capture.capture_screen_bgr(rect[0] + hx, rect[1] + hy, hw, hh)
                        if fg
                        else self._hud_cap.capture_roi_bgr(hwnd, rect[2], rect[3], hx, hy, hw, hh)
                    )
                    if hroi is not None:
                        self._save_snap(f"manual_hud_{capture_mode}", hroi, scores)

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
                    self._trigger_defense(action, roi, scores, input_mode, hwnd, cx, cy, now)
                elif fg and fresh_hud and not self.dry_run and action is None and self._active_prompt is None:
                    self._refresh_foreground_hold(input_mode, hwnd, cx, cy, now)
                elif (
                    self.dry_run and float(scores["pad_score"]) >= PAD_SNAP_SCORE and now - self._pad_snap_at >= 1.0
                ):  # gamepad calibration frames without Insert (a key press would flip the icons back to PC)
                    self._pad_snap_at = now
                    self._save_snap(f"pad_{capture_mode}", roi, scores)

                steps += 1
                if self.max_steps and steps >= self.max_steps:
                    exit_reason = "max-steps"
                    break

                if self.in_combat:
                    self._write_status("fighting_bg" if input_mode == "bg" else "fighting")
                else:
                    self._write_status("watching")
                elapsed = time.monotonic() - t0
                # Out of a fight a prompt is rare (only before the badge is confirmed): poll slower.
                period = (0.016 if fg else 0.025) if self.in_combat else 0.05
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


def run_self_test(assets_dir: Path = ASSETS_DIR, work_dir: Path = FRAMES) -> None:
    """Synthesize 1080p, 1440p, and 2160p UMG_FoolProof_Pop frames (PC, Xbox, PS icons) and benchmark detection."""
    det = PromptDetector(assets_dir)
    bg_path = assets_dir / "bg01.png"
    bg_rgba = cv2.imread(str(bg_path), cv2.IMREAD_UNCHANGED) if bg_path.is_file() else None
    icons = [(kind, dev, name) for kind, checks in PROMPTS.items() for dev, name, _ in checks]
    missing = [name for _, _, name in icons if not (assets_dir / f"{name}.png").is_file()]
    assert not missing, f"templates missing in {assets_dir}: {missing} (run tools.extract.combat_templates)"
    sprites = {name: cv2.imread(str(assets_dir / f"{name}.png"), cv2.IMREAD_UNCHANGED) for _, _, name in icons}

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
    idle_ms: list[float] = []
    for res_w, res_h in ((1920, 1080), (2560, 1440), (3840, 2160)):
        scale_h = res_h / 1080.0
        rw = int(round(res_w * (ROI_X1 - ROI_X0)))
        rh = int(round(res_h * (ROI_Y1 - ROI_Y0)))
        cx, cy = rw // 2, rh // 2

        # 1. Clean noise / textured background -> must NOT false-trigger!
        blank = rng.integers(30, 190, size=(rh, rw, 3), dtype=np.uint8)
        blank = cv2.GaussianBlur(blank, (7, 7), 0)
        t0 = time.perf_counter()
        act, sc = det.detect(blank, res_h)
        idle_ms.append((time.perf_counter() - t0) * 1000.0)
        assert act is None, f"False positive on blank {res_w}x{res_h}: {act} {sc}"
        total += 1

        # 2. Composite every Parry / Dodge icon (PC, Xbox, PS) at realistic live RichText scales (0.48..0.64)
        for expected, dev, name in icons:
            caption = expected.capitalize()
            for sprite_scale in (0.48, 0.53, 0.62):
                frame = blank.copy()
                if bg_rgba is not None:
                    composite(frame, bg_rgba, cx, cy, scale_h * 0.95)
                composite(frame, sprites[name], cx, cy - int(12 * scale_h), scale_h * sprite_scale)
                # Draw warm-gold caption underneath (#F0E5A6 -> BGR (166, 229, 240))
                cv2.putText(
                    frame, caption, (cx - int(36 * scale_h), cy + int(42 * scale_h)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.85 * scale_h, (166, 229, 240), max(1, int(2 * scale_h)),
                    cv2.LINE_AA,
                )
                t0 = time.perf_counter()
                act, sc = det.detect(frame, res_h)
                times_ms.append((time.perf_counter() - t0) * 1000.0)
                assert act == expected and sc[f"{act}_dev"] == dev and sc[f"{act}_icon"] == name, (
                    f"Missed {expected}/{name} at {res_w}x{res_h} s={sprite_scale}: got {act} {sc}"
                )
                total += 1

    print(
        f"PASS: {total}/{total} synthetic prompt tests ({len(icons)} icons: PC/Xbox/PS, 1080p/1440p/2160p, "
        f"each found on the first frame, 0 false positives) per frame median={np.median(times_ms):.2f} ms "
        f"max={np.max(times_ms):.2f} ms, no prompt median={np.median(idle_ms):.2f} ms"
    )
    _self_test_real_prompts(assets_dir, work_dir)
    _self_test_hud(assets_dir, work_dir)
    _self_test_engage(assets_dir, work_dir)
    _self_test_cursor(assets_dir)
    _self_test_toggle(assets_dir)


def _self_test_real_prompts(assets_dir: Path, work_dir: Path) -> None:
    """Real frames: KB/M combat frames never trigger a gamepad icon, out-of-combat frames trigger nothing,
    and every live Parry / Dodge snap (ROI crops in work/combat/live/snaps, if any) still detects its action."""
    det = PromptDetector(assets_dir)
    pad_min = min(t for checks in PROMPTS.values() for dev, _, t in checks if dev != "pc")
    real = work_dir / "hilbert/real"
    combat = sorted((work_dir / "combat/real_frames").glob("*.jpg"))
    calm = sorted(real.glob("*.jpg")) + [real / "store.png"] + sorted((work_dir / "hilbert/live/snaps").glob("*.jpg"))
    if not (combat and (real / "store.png").is_file()):
        print(f"SKIP: real prompt frames (none under {work_dir})")
        return

    def roi(p: Path) -> tuple[np.ndarray, int]:
        im = cv2.imread(str(p))
        x, y, rw, rh = roi_rect_local(im.shape[1], im.shape[0])
        return im[y : y + rh, x : x + rw], im.shape[0]

    pad_max, prompts = 0.0, 0
    for p in combat:
        act, sc = det.detect(*roi(p))
        index = int(p.stem.removeprefix("f_"))
        expected = "parry" if 5 <= index <= 25 or 39 <= index <= 51 else None
        assert act == expected and (not act or sc[f"{act}_dev"] == "pc"), f"KB/M frame {p.name}: {act} {sc}"
        pad_max = max(pad_max, float(sc["pad_score"]))
        prompts += act is not None
    for p in calm:
        act, sc = det.detect(*roi(p))
        assert act is None, f"prompt false positive on {p.name}: {act} {sc}"
        pad_max = max(pad_max, float(sc["pad_score"]))
    assert pad_max < pad_min, f"gamepad icon score {pad_max:.2f} on a real frame without one (threshold {pad_min})"
    # Live snaps in time order through a fresh detector, as live: the scale it tries first is the last hit's.
    det, snaps = PromptDetector(assets_dir), 0
    # The live folder rotates. Include archived controller regressions when present.
    crops = {p.name: p for folder in ("combat/controller/snaps", "combat/live/snaps")
             for p in (work_dir / folder).glob("*.png")}
    for p in sorted(crops.values(), key=lambda p: p.name):
        want = next((k for k in PROMPTS if f"_{k}_fg." in p.name or f"_{k}_bg." in p.name), None)
        im = cv2.imread(str(p))
        h = next((h for h in (720, 1080, 1440, 2160) if roi_rect_local(16 * h // 9, h)[3] == im.shape[0]), 0)
        if want is None or not h:  # manual / pad snaps, or a window size we cannot tell from the crop
            continue
        act, sc = det.detect(im, h)
        if p.name == "155915_931_parry_bg.png":  # purple effects, no prompt
            assert act is None, f"false Parry on {p.name}: {act} {sc}"
            print(f"PASS: rejected off-center false Parry {p.name}")
            continue
        if p.name == "155933_471_parry_fg.png":
            assert sc["parry_icon"] == "xbox_lb" and sc["parry_score"] >= .78, sc
            print(f"PASS: {p.name} Xbox LB score={sc['parry_score']}")
        assert act == want, f"live {want} snap {p.name} @{h}p: got {act} {sc}"
        snaps += 1
    print(
        f"PASS: real frames: {len(combat)} KB/M combat frames ({prompts} PC prompts, no gamepad hit), "
        f"{len(calm)} frames with no prompt, {snaps} live Parry/Dodge snaps re-detected; "
        f"best gamepad icon score {pad_max:.2f} (thresholds >= {pad_min})"
    )


def _self_test_hud(assets_dir: Path, work_dir: Path) -> None:
    """The combat HUD cue on real frames: every combat frame in, every out-of-combat frame out."""
    hud = CombatHud(assets_dir / HUD_TEMPLATE.name)
    pos = sorted((work_dir / "combat/real_frames").glob("*.jpg"))
    real = work_dir / "hilbert/real"
    neg = sorted(real.glob("*.jpg")) + [real / "store.png"] + sorted((work_dir / "hilbert/live/snaps").glob("*.jpg"))
    if not (pos and list(real.glob("door_*.jpg")) and (real / "store.png").is_file()):
        print(f"SKIP: combat HUD cue (no real frames under {work_dir})")
        return
    pos_scores, times_ms = [], []
    for p in pos:
        im = cv2.imread(str(p))
        h, w = im.shape[:2]
        for height in (h, 720, 1080, 2160):
            size = (round(w * height / h), height)
            frame = im if height == h else cv2.resize(im, size, interpolation=cv2.INTER_AREA)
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


def _self_test_engage(assets_dir: Path, work_dir: Path) -> None:
    """Hold LMB only in a fight: real combat / out-of-combat frames fed at the 5 Hz HUD rate."""
    hud = CombatHud(assets_dir / HUD_TEMPLATE.name)
    fight_p, calm_p = work_dir / "combat/real_frames/f_0001.jpg", work_dir / "hilbert/real/door_far.jpg"
    if fight_p.is_file() and calm_p.is_file():
        fight, calm = hud.frame_score(cv2.imread(str(fight_p))), hud.frame_score(cv2.imread(str(calm_p)))
    else:
        fight, calm = HUD_SCORE + 0.2, HUD_SCORE - 0.2
    with tempfile.TemporaryDirectory() as td:
        a = CombatAssist(dry_run=True, no_game=True, start_enabled=True, live_dir=Path(td), assets_dir=assets_dir)
        held: list[bool] = []
        # With HUD_EVERY_S=0.15: 2 hits engage at 0.30, last badge at 0.30 -> release at 2.10 (>= 1.75 s);
        # badge back at 2.25 (one hit) and 2.40 (hold again)
        for i, score in enumerate([calm] + [fight] * 2 + [calm] * 12 + [fight] * 2):
            a._note_hud(score, i * HUD_EVERY_S)
            a._update_combat("fg", 0, 0, 0, i * HUD_EVERY_S)
            held.append(a.lmb_mode == "fg")
        want = [False, False, True] + [True] * 11 + [False, False, True]
        assert held == want, f"LMB held {held} != {want}"
        # fg -> bg transition schedules both fast settle re-presses (+0.15 s, +0.45 s), and switching
        # foreground apps while in bg schedules a +0.15 s re-press so UE5 focus-loss flush never drops LMB.
        t_bg = 2.50
        a._update_combat("bg", 0, 0, 0, t_bg, fg_hwnd=101)
        assert a.lmb_mode == "bg" and len(a._repress_times) == 2, f"fg -> bg settle timers missing: {a._repress_times}"
        a._note_hud(fight, t_bg + 0.16)
        a._update_combat("bg", 0, 0, 0, t_bg + 0.16, fg_hwnd=101)
        assert a._repress_count == 1, f"first bg settle repress did not fire ({a._repress_count})"
        a._note_hud(fight, t_bg + 0.46)
        a._update_combat("bg", 0, 0, 0, t_bg + 0.46, fg_hwnd=101)
        assert a._repress_count == 2, f"second bg settle repress did not fire ({a._repress_count})"
        a._note_hud(fight, t_bg + 0.60)
        a._update_combat("bg", 0, 0, 0, t_bg + 0.60, fg_hwnd=202)
        assert len(a._repress_times) == 1, "bg foreground-window change should schedule repress"
        a._note_hud(fight, t_bg + 0.76)
        a._update_combat("bg", 0, 0, 0, t_bg + 0.76, fg_hwnd=202)
        assert a._repress_count == 3, f"bg focus-change repress did not fire ({a._repress_count})"
        # Return while Windows still reports LMB down. Simulate UE forgetting the first down.
        from unittest.mock import patch
        with (patch.object(inputs, "mouse_down") as down,
              patch.object(inputs, "mouse_up") as up, patch.object(window, "is_foreground", return_value=True) as fg,
              patch.object(user32, "GetAsyncKeyState", return_value=0x8000),
              patch.dict(globals(), is_cursor_visible=lambda: False), patch.object(time, "sleep"),
              patch.object(a, "dry_run", False)):
            for t in (3.3, 3.46, 3.76):
                a._note_hud(.795, t)
                a._update_combat("fg", 42, 0, 0, t)
            assert down.call_count == 3 and up.call_count == 2 and a.lmb_mode == "fg"
            fg.return_value = False
            a._repress_lmb("fg", 42, 0, 0)
            assert down.call_count == 3 and a.lmb_mode is None
        a._pause("menu / cursor visible")
        assert not a._repress_times
        for t, score in ((98, .79), (98.2, .795), (101, .38), (103, .72), (103.2, .72)):
            a._note_hud(score, t)
            a._update_combat("bg" if t < 100 else "fg", 42, 0, 0, t)
            if t == 101:
                assert a.lmb_mode is None and not a._repress_times
        assert a.lmb_mode == "fg"
        a.set_enabled(False, "test")
        assert a.lmb_mode is None and not a.in_combat and not a._repress_times, "OFF releases LMB and clears timers"
    print("PASS: LMB held only while the combat HUD is up (2 hits in, 1.75 s out), Alt-Tab out and back restores LMB, OFF releases it")

    # A prompt counts only with the combat HUD seen in the last 1.75 s (live 2026-12-22: a railing scored 0.77 as RMB
    # at hud 0.49 and LMB was held for 12 s), and it does not keep LMB held once the HUD is gone.
    roi = np.zeros((64, 64, 3), np.uint8)
    with tempfile.TemporaryDirectory() as td:
        a = CombatAssist(dry_run=True, no_game=True, start_enabled=True, live_dir=Path(td), assets_dir=assets_dir)

        def prompt(t: float) -> None:
            a._trigger_defense("parry", roi, {"parry_score": 0.77}, "fg", 0, 0, 0, t)

        a._note_hud(calm, 100.0)
        prompt(100.1)
        assert a.parries == 0 and not a.in_combat and a.lmb_mode is None, "a prompt without the combat HUD does nothing"
        a._note_hud(fight, 101.0)
        prompt(101.1)
        assert a.parries == 1 and a.in_combat and a.lmb_mode == "fg", "one HUD sighting + a prompt starts the fight"
        a._update_combat("fg", 0, 0, 0, 101.7)  # the press due 0.55 s after the prompt
        n = a._repress_count
        a._note_hud(fight, 101.75)  # HUD hidden 0.75 s, then back
        a._update_combat("fg", 0, 0, 0, 101.75)
        a._note_hud(fight, 101.9)  # no gap
        a._update_combat("fg", 0, 0, 0, 101.9)
        assert a._repress_count == n + 1 and a.lmb_mode == "fg", "LMB pressed afresh once when the HUD comes back"
        a._note_hud(calm, 102.0)
        a._update_combat("fg", 0, 0, 0, 103.6)
        assert a.in_combat, "HUD gone 1.7 s: still fighting"
        a._update_combat("fg", 0, 0, 0, 103.7)
        assert a.lmb_mode is None and not a.in_combat, "HUD gone 1.8 s: LMB released despite the recent prompt"
    print("PASS: Parry/Dodge ignored without the combat HUD, LMB pressed afresh after a HUD blink, released 1.75 s after the HUD goes")


def _self_test_cursor(assets_dir: Path) -> None:
    """Exercise the real loop with simulated focus, captures, time and input sinks."""
    from unittest.mock import Mock, patch

    frame = np.zeros((64, 64, 3), np.uint8)

    def replay(states, *, always_hold=False, pad_at=()):
        with tempfile.TemporaryDirectory() as td:
            stop = Mock()
            a = CombatAssist(start_enabled=True, auto_lock=False, always_hold=always_hold,
                             live_dir=Path(td), assets_dir=assets_dir, stop_file=stop)
            a._hud_hits = HUD_HITS - 1  # first frame starts the fight
            a.keys = Mock()
            a.keys.poll.return_value = set()
            a._gamepad.active = lambda t: t in pad_at
            a._win_cap = Mock()
            a._win_cap.capture_roi_bgr.return_value = frame
            a._hud_cap = Mock()
            a._hud_cap.capture_roi_bgr.return_value = frame
            a._save_snap = Mock()
            win, os_api, screen, sink = Mock(), Mock(), Mock(), Mock()
            win.find_game_window.return_value = 7
            win.is_minimized.return_value = False
            win.client_rect.return_value = (0, 0, 1920, 1080)
            win.is_valid.return_value = True
            if a.hud:
                a.hud.score = Mock(side_effect=lambda *_: score)
            history = []
            now = 100.0
            visible = False

            def advance():
                nonlocal now, visible, score
                if os_api.GetForegroundWindow.called:
                    status = json.loads(a.status_file.read_text())
                    history.append((status, sink.method_calls.copy(), screen.capture_screen_bgr.call_count,
                                    a._win_cap.capture_roi_bgr.call_count, a._repress_times.copy()))
                    sink.reset_mock()
                    screen.reset_mock()
                    a._win_cap.reset_mock()
                if len(history) == len(states):
                    return True
                now, fg, visible, alt, score, action = states[len(history)]
                win.is_foreground.return_value = fg
                os_api.GetForegroundWindow.return_value = 7 if fg else 8
                os_api.GetAsyncKeyState.side_effect = lambda vk: (
                    0x8000 if vk == VK_LBUTTON or (vk == VK_MENU and alt) else 0
                )
                screen.capture_screen_bgr.return_value = frame if score is not None else None
                a.detector.detect = Mock(return_value=(action, {}))
                return False

            score = HUD_SCORE
            stop.exists.side_effect = advance
            with (patch.dict(globals(), inputs=sink, window=win, user32=os_api, capture=screen,
                             is_cursor_visible=lambda: visible),
                  patch.object(time, "monotonic", side_effect=lambda: now), patch.object(time, "sleep")):
                assert a.run() == "stop-file"
            assert history[0][0]["lmbHeld"]
            return history

    active = (100., True, False, False, .9, None)
    away = (100.02, False, False, False, .9, None)
    back = (100.04, True, True, False, HUD_SCORE, None)
    for action, method, args in (("parry", "post_mouse_tap", (7, "right", 960, 540)),
                                 ("dodge", "post_key_tap", (7, "lshift"))):
        history = replay([active, away, (*back[:-1], action)])
        status, calls, captures, prints, _ = history[-1]
        assert history[1][0]["mode"] == "bg" and history[1][3] == 1
        assert status["state"] == "fighting_bg" and status["lmbHeld"] and not status["pauseReason"]
        assert captures == 2 and prints == 0 and status["hudScore"] == HUD_SCORE
        assert all(c[0].startswith("post_") for c in calls)
        assert any(c[0] == method and c.args == args for c in calls)
        assert calls[-1][0] == "post_mouse_down" and calls[-1].args == (7, "left", 960, 540)
    print("PASS: Alt-Tab return uses screen capture and posted LMB, parry and dodge")

    def paused(last, reason):
        status, calls, _, _, timers = last
        assert status["state"] == "paused" and status["pauseReason"] == reason
        assert not status["lmbHeld"] and not timers
        assert [c[0] for c in calls] in (["mouse_up"], ["post_mouse_up"]), calls

    for score, always in ((.59, False), (None, False), (.9, True)):
        paused(replay([active, (100.02, True, True, False, score, "parry")],
                      always_hold=always)[-1], "menu / cursor visible")
    history = replay([active, back, (100.08, True, True, False, .9, None),
                      (100.20, True, True, False, .1, "dodge")])
    assert history[2][2] == 1  # prompt only between HUD polls
    paused(history[-1], "menu / cursor visible")
    print("PASS: menu, failed capture or absent detector releases immediately without attacks or defenses")

    history = replay([active, back, (100.06, True, True, True, .9, "parry"),
                      (100.08, True, True, False, .9, None)])
    paused(history[2], "Alt held / cursor visible")
    assert history[2][2] == 0 and history[3][2] == 2 and history[3][0]["lmbHeld"]
    print("PASS: held Alt releases LMB before capture and Alt release rechecks HUD")

    status, calls, _, _, timers = replay([active, back, (100.06, True, False, False, .9, None)])[-1]
    assert status["state"] == "fighting" and status["lmbHeld"] and status["mode"] == "fg"
    assert [c[0] for c in calls] == ["post_mouse_up", "mouse_down"]
    assert timers == [100.06 + delay for delay in FOCUS_SETTLE_S]
    print("PASS: hidden cursor restores SendInput LMB and focus settle timers")

    # Windows can still report VK_LBUTTON down after the game forgets it.
    # A brief gamepad press gets one refresh, sustained movement is rate-limited.
    ticks = [(100. + i / 4, *active[1:]) for i in range(11)]
    assert not any(row[1] for row in replay(ticks)[1:]), "idle controller disturbed KB/M"
    history = replay(ticks, pad_at=(100.5,))
    assert [i for i, row in enumerate(history) if row[1]] == [0, 5]
    assert [c[0] for c in history[5][1]] == ["mouse_up", "mouse_down"]
    history = replay(ticks, pad_at=tuple(row[0] for row in ticks))
    assert [i for i, row in enumerate(history) if row[1]] == [0, 5, 10]
    for alt, score in ((True, .9), (False, .2)):
        assert not replay(ticks[:5] + [(101.25, True, False, alt, score, None)], pad_at=(101.25,))[-1][1]
    for fg in (True, False):
        history = replay([(t, fg, fg, False, .9, None) for t, *_ in ticks[:9]])
        calls = [c[0] for c in history[-2][1]]
        assert calls == (["post_mouse_up", "post_activate", "post_mouse_down"] if fg else [])
        assert not history[-1][1]
    assert not _XInputState(lx=4000, ry=-3000, rt=30).active()
    assert all(s.active() for s in (_XInputState(buttons=1), _XInputState(lt=31), _XInputState(ry=-9000)))
    print("PASS: active controller and visible foreground cursor refresh a stale hold, idle KB/M and background unchanged")


def _self_test_toggle(assets_dir: Path) -> None:
    """F9 flips ON/OFF without exiting, Esc changes nothing, desired.txt switches it too."""
    with tempfile.TemporaryDirectory() as td:
        live = Path(td)
        a = CombatAssist(
            dry_run=True, no_game=True, start_enabled=True, max_steps=7, live_dir=live, assets_dir=assets_dir
        )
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
    ap.add_argument("--live-dir", type=Path, default=LIVE_DIR, help="Status and snapshot directory")
    ap.add_argument("--log-file", type=Path, default=LIVE_DIR / "combat.log")
    ap.add_argument("--always-hold", action="store_true", help="Hold LMB whenever ON (skip the combat HUD check)")
    ap.add_argument("--desired-file", type=Path, default=None, help="on/off control file (default <log dir>/desired.txt)")
    ap.add_argument("--self-test", action="store_true", help="Run synthetic prompt + real-frame HUD + ON/OFF tests")
    ap.add_argument("--build-hud-template", type=Path, metavar="FRAME", help="Write the HUD template from a combat frame")
    ap.add_argument("--assets-dir", type=Path, default=ASSETS_DIR, help="Template PNGs (rmb, shift, xbox_*, ps_*, hud_casual)")
    ap.add_argument("--work-dir", type=Path, default=FRAMES, help="--self-test: folder with the real frames")
    args = ap.parse_args()

    if args.self_test:
        run_self_test(args.assets_dir, args.work_dir)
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
        assets_dir=args.assets_dir,
    )
    assist.run()


if __name__ == "__main__":
    main()
