"""Shared task loop: hotkeys (F8 toggle, F9 quit), focus gate, jitter, dry-run."""
import argparse
import ctypes
import logging
import os
import random
import time

from . import inputs, window

user32 = ctypes.WinDLL("user32")
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

HOTKEY_VK = {f"f{i}": 0x6F + i for i in range(1, 13)} | {"pause": 0x13, "scrolllock": 0x91}
log = logging.getLogger("sp")


class Ctx:
    def __init__(self, dry_run):
        self.dry_run = dry_run
        self.hwnd = None
        self.steps = 0

    def rect(self):
        return window.client_rect(self.hwnd) if self.hwnd else (0, 0, 1920, 1080)

    def tap(self, key):
        if self.dry_run:
            log.info("[dry] tap %s", key)
        else:
            inputs.tap(key)

    def click(self, fx, fy, **kw):
        left, top, w, h = self.rect()
        x, y = left + round(fx * (w - 1)), top + round(fy * (h - 1))
        if self.dry_run:
            log.info("[dry] click (%.3f, %.3f) -> screen (%d, %d)", fx, fy, x, y)
        else:
            inputs.click(x, y, **kw)


class _Hotkeys:
    def __init__(self, toggle, quit_key):
        self.vk = {"toggle": HOTKEY_VK[toggle], "quit": HOTKEY_VK[quit_key]}
        self.was_down = {k: False for k in self.vk}

    def poll(self):
        hits = []
        for name, vk in self.vk.items():
            down = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if down and not self.was_down[name]:
                hits.append(name)
            self.was_down[name] = down
        return hits


def add_common_args(p: argparse.ArgumentParser):
    g = p.add_argument_group("runner")
    g.add_argument("--toggle", default="f8", choices=sorted(HOTKEY_VK), help="start/pause hotkey (default f8)")
    g.add_argument("--quit", default="f9", choices=sorted(HOTKEY_VK), help="exit hotkey (default f9)")
    g.add_argument("--dry-run", action="store_true", help="log actions instead of sending input")
    g.add_argument("--no-game", action="store_true", help="test mode: run without the game window (needs --dry-run)")
    g.add_argument("--start-enabled", action="store_true", help="start running instead of paused (tests)")
    g.add_argument("--max-steps", type=int, help="exit after this many steps")
    g.add_argument("--max-minutes", type=float, help="exit after this many minutes")
    g.add_argument("--stop-file", help="exit when this file appears (lets the Bureau stop an elevated task)")
    g.add_argument("-v", "--verbose", action="store_true")
    return p


def run(step, args, interval=0.8, jitter=0.2, *, allow_background=False):
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname).1s %(message)s", datefmt="%H:%M:%S")
    if args.no_game and not args.dry_run:
        raise SystemExit("--no-game is only allowed with --dry-run")
    if not args.dry_run and not ctypes.windll.shell32.IsUserAnAdmin():
        log.warning("Not elevated. If the game runs as admin, Windows will drop input: use an admin terminal.")

    ctx, keys = Ctx(args.dry_run), _Hotkeys(args.toggle, args.quit)
    enabled = args.start_enabled
    deadline = time.monotonic() + args.max_minutes * 60 if args.max_minutes else None
    next_step, last_find = 0.0, 0.0
    previous_focus = True
    paused_minimized = False
    log.info("%s: %s start/pause, %s quit. %s",
             "DRY RUN" if args.dry_run else "LIVE", args.toggle.upper(), args.quit.upper(),
             "Background enabled. Hotkeys only in game." if allow_background else
             "Acts only while the game window is focused.")
    log.info("Paused." if not enabled else "Running.")

    while True:
        hits = keys.poll()
        # Poll even while unfocused so a key held across Alt-Tab isn't a new press.
        if allow_background and hits and not args.no_game:
            if not window.is_valid(ctx.hwnd):
                ctx.hwnd, last_find = window.find_game_window(), time.monotonic()
            # A background step can take long enough to miss the initial key-down.
            if not previous_focus or not window.is_foreground(ctx.hwnd):
                hits = []
        if "quit" in hits:
            log.info("Quit key pressed.")
            return
        if "toggle" in hits:
            enabled = not enabled
            log.info("Running." if enabled else "Paused.")
        if args.stop_file and os.path.exists(args.stop_file):
            log.info("Stop file found.")
            return
        if deadline and time.monotonic() > deadline:
            log.info("--max-minutes reached.")
            return

        now = time.monotonic()
        if not args.no_game and (not window.is_valid(ctx.hwnd) or now - last_find > 5):
            ctx.hwnd, last_find = window.find_game_window(), now
        focused = args.no_game or window.is_foreground(ctx.hwnd)
        previous_focus = focused
        if enabled and (focused or allow_background) and now >= next_step:
            if allow_background and not args.no_game:
                valid = window.is_valid(ctx.hwnd)
                minimized = valid and window.is_minimized(ctx.hwnd)
                if minimized and not paused_minimized:
                    log.info("Paused: game minimized")
                    paused_minimized = True
                if not valid or minimized or min(ctx.rect()[2:]) <= 0:
                    time.sleep(0.02)
                    continue
                if paused_minimized:
                    log.info("resumed")
                    paused_minimized = False
            step(ctx)
            ctx.steps += 1
            if args.max_steps and ctx.steps >= args.max_steps:
                log.info("--max-steps reached.")
                return
            next_step = now + max(0.05, interval + random.uniform(-jitter, jitter))
        time.sleep(0.02)
