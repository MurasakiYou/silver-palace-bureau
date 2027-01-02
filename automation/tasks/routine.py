"""Screen-only routines. All positions are in the OCR reader's 1600 by 900 space."""
import argparse
import json
import os
from pathlib import Path
import re
import threading
import time

import cv2
import numpy as np

from automation.core import inputs, window
from automation.core.capture import capture_screen_bgr, WindowRoiCapture
from automation.core.runner import HOTKEY_VK, user32
from automation.gambit.screen import Box, Reader, W, H
from automation.tasks import rewards
from automation.tasks.combat import CombatHud
from automation.tasks.gambit import game_window, Stop

OFFERS = json.loads((Path(__file__).resolve().parents[2] / "app/src/main/curio.json").read_text("utf8"))
MODES = ("training", "craft", "curio", "rewards", "property")
BATTLE_NOTICE = "Leave the current battle first"


def battle_paused(boxes):
    labels = {rewards.norm(b.text) for b in boxes if 0 <= b.x <= 400 and 700 <= b.y <= H}
    return {"continue", "exitbattle"} <= labels


def curio_price_boxes(boxes, amount):
    # Prices end near x=1168. The coin moves left with each extra digit, so
    # cropping it out of a two-digit price would truncate a four-digit one.
    if len(boxes) == 2:
        coin, price = sorted(boxes, key=lambda b: b.x)
        # Native OCR pads the boxes enough for their edges to overlap.
        if (coin.text.strip().lower() in ("0", "o") and coin.score < .8
                and coin.x1-coin.x0 <= 22 and abs(coin.y-price.y) <= 5
                and -3 <= price.x0-coin.x <= 16 and coin.x1 < price.x
                and price.score >= .9 and price.text.strip() in (str(amount), f"{amount:,}")):
            return [price]
    return boxes


def control(mode, boxes, target, quantity):
    """Return a unique authorized button, or nothing when the panel is ambiguous."""
    def one(text, left, top, right, bottom):
        hits = [b for b in boxes if left < b.x < right and top < b.y < bottom
                and b.text.strip().casefold() == text.casefold()]
        if len(hits) == 1 and hits[0].score >= .88:
            return hits[0]

    if mode == "training":
        for b in boxes:
            wording = re.sub(r"\bcharge\s+(efficiency|attack|level|stage|range|speed)\b|\bultimate\s+charge\b",
                             "", b.text, flags=re.I)
            if re.search(r"\bcharge\b", wording, re.I):
                return
    if any(re.search(r"replenish|top.up|insufficient|purchase|not enough|shortfall|premium|[$€£¥]\s*\d", b.text, re.I)
           for b in boxes):
        return
    if mode == "curio":
        if target not in OFFERS:
            return
        price = OFFERS[target] * quantity
        prices = [b for b in boxes if 1119 < b.x < 1190 and 470 < b.y < 515]
        verified = curio_price_boxes(prices, price)
        if len(verified) != 1:
            return
        boxes = [b for b in boxes if b not in prices or b in verified]
        # A second price, amount or item title can indicate a panel in transition.
        for left, top, right, bottom in ((1119, 470, 1190, 515), (680, 470, 1040, 515),
                                         (480, 250, 1130, 325), (680, 560, 920, 600)):
            if sum(left < b.x < right and top < b.y < bottom for b in boxes) != 1:
                return
        if (one(target, 480, 250, 1130, 325) and one("Materials", 1050, 250, 1250, 330)
                and one(f"Exchange amount: {quantity}", 680, 470, 1040, 515)
                and verified[0].text.strip() in (str(price), f"{price:,}") and verified[0].score >= .9
                and one("Cancel", 490, 595, 795, 675)
                and any(b.score >= .9 and 680 < b.x < 920 and 560 < b.y < 600 and
                        re.fullmatch(r"Limited:\s*\d+\s*/\s*\d+", b.text) and
                        int(re.search(r"\d+", b.text)[0]) >= quantity for b in boxes)):
            return one("Confirm", 810, 595, 1110, 675)
        return
    if any(rewards.norm(b.text) in ("confirm", "cancel") for b in boxes):
        return
    if mode == "craft":
        if sum(770 < b.x < 1230 and 105 < b.y < 170 for b in boxes) != 1:
            return
        if (one("Craft Materials", 0, 0, 400, 100) and one(target, 770, 105, 1230, 170)
                and one(f"Crafting Quantity: {quantity}", 800, 680, 1190, 735)):
            return one("Craft", 840, 780, 1165, 870)
    elif mode == "training":
        if (one("Character Methods", 0, 0, 380, 90) and one(target, 1150, 90, 1500, 150)
                and one("Material Cost", 1100, 580, 1510, 680)):
            badge = sorted((b for b in boxes if 1450 < b.x < 1580 and 90 < b.y < 153 and b.score >= .85),
                           key=lambda b: (b.y, b.x))
            status = "".join(rewards.norm(b.text) for b in badge)
            if "mastered" in status and status != "notmastered":
                return
            return one("Level Up", 1120, 785, 1585, 865)
        if (one("Character Identity", 0, 0, 380, 90) and re.fullmatch(r"\d+>\d+", target)
                and one(target, 1100, 90, 1400, 155) and one("Clear All", 1150, 590, 1550, 670)):
            return one("Level Up", 1120, 785, 1585, 865)
        if (one("Amplify Motive", 0, 0, 380, 90) and re.fullmatch(r"\d+>\d+", target)
                and one(target, 1100, 90, 1400, 155) and one("Clear All", 1150, 590, 1550, 670)):
            return one("Amplify", 1120, 785, 1585, 865)
        cap = re.fullmatch(r"(\d+)/(\d+)", target)
        if (cap and int(cap[2]) > int(cap[1]) and one("Character Identity", 0, 0, 380, 90)
                and one(f"{cap[1]}/{cap[1]}", 1100, 150, 1280, 225)
                and one(target, 1450, 150, 1590, 225)):
            return one("Potential Break", 1120, 785, 1585, 865)


def offer_tile(boxes, target):
    """Select only one visible card with its own matching unit price."""
    if target not in OFFERS or any(rewards.norm(b.text) in ("confirm", "cancel", "purchase") for b in boxes):
        return
    if not all(any(b.text == name and b.x < 350 and b.y < 155 and b.score >= .88 for b in boxes)
               for name in ("Argent Port", "Curio Exchange", "Materials")):
        return
    cards = [b for b in boxes if b.text == target and b.score >= .88 and 165 < b.y < 850]
    if len(cards) == 1:
        card = cards[0]
        if any(b.text == str(OFFERS[target]) and b.score >= .9 and abs(b.x-card.x) < 45
               and 35 < card.y-b.y < 90 for b in boxes):
            return card


def next_button(mode, frame, boxes, target, quantity, current):
    button = control(mode, boxes, target, current)
    if not button or current == quantity:
        return button
    if mode not in ("craft", "curio") or current > quantity:
        return
    # Both sliders have a white cross on a dark circle. Avoid the nearby Max control.
    x, y = (1256, 740) if mode == "craft" else (1075, 535)
    image = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
    tile = cv2.cvtColor(image[y-11:y+11, x-11:x+11], cv2.COLOR_BGR2GRAY)
    arms = np.r_[tile[10:12, 4:18].ravel(), tile[4:18, 10:12].ravel()]
    corners = tile[np.ix_([4, 5, 16, 17], [4, 5, 16, 17])]
    if arms.mean() > 150 and arms.mean()-corners.mean() > 95:
        return Box("+", 1, x-9, y-9, x+9, y+9)


def self_test(mode):
    def label(text, x, y):
        return Box(text, 1, x-5, y-5, x+5, y+5)

    pause = [label("Continue", 135, 745), label("Exit Battle", 135, 815)]
    assert battle_paused(pause) and not battle_paused(pause[:1])
    if mode in ("rewards", "property"):
        if os.environ.get("SP_REWARDS"):
            rewards.self_test()
        bot = rewards.Rewards(mode == "property")
        assert len(bot.todo) == (1 if mode == "property" else 3)
        frame = np.zeros((900, 1600, 3), np.uint8)
        screen = rewards.Screen(frame, [label("City Property", 100, 45),
                                        label("Assistance complete", 1350, 134)], False)
        assert not bot.decide(screen) and bot.decide(screen)[0] == "Assistance"
        buttons = [label("Assistance Report", 160, 65), label("Quick Assist", 990, 740)]
        assert bot.step(rewards.Screen(frame, buttons + [label("Cost 10", 1000, 742)], False))[0] != ("Quick Assist", 990, 740)
        assert bot.step(rewards.Screen(frame, buttons, False))[0][0] == "Quick Assist"
    else:
        target, rows = {
            "training": ("1>20", [("Character Identity", 163, 57), ("1>20", 1206, 121),
                                  ("Clear All", 1348, 625), ("Level Up", 1348, 826)]),
            "craft": ("Old Chains", [("Craft Materials", 151, 55), ("Old Chains", 999, 148),
                                     ("Crafting Quantity: 1", 999, 712), ("Craft", 1000, 824)]),
            "curio": ("Mass-Produced Chains", [("Mass-Produced Chains", 804, 296), ("Materials", 1146, 300),
                                               ("120", 1142, 493), ("Exchange amount: 1", 790, 494),
                                               ("Limited:15/30", 800, 580), ("Cancel", 658, 637),
                                               ("Confirm", 944, 637)]),
        }[mode]
        boxes = [label(*row) for row in rows]
        assert control(mode, boxes, target, 1)
        assert not control(mode, boxes, "Other", 1)
        assert not control(mode, boxes + [boxes[-1]], target, 1)
        assert not control(mode, boxes + [label("Top up", 400, 400)], target, 1)
        if mode != "training":
            assert not control(mode, boxes, target, 2)
    print("PASS", mode)


def run(args, mode):
    # Remember short F10 presses even during model loading or a long OCR pass.
    stopped = threading.Event()

    def monitor():
        while not stopped.wait(.025):
            if user32.GetAsyncKeyState(HOTKEY_VK["f10"]) & 0x8000:
                stopped.set()

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    try:
        return visit(args, mode, stopped)
    finally:
        stopped.set()
        watcher.join()


def visit(args, mode, stopped):
    cap = WindowRoiCapture()
    try:
        return visit_window(args, mode, stopped, cap)
    finally:
        cap.close()


def background_click(hwnd, x, y, origin, valid):
    if not inputs.post_hover_click(hwnd, x, y, client_origin=origin, keep_going=valid, raise_on_uncertain=True):
        if inputs.last_hover_abort() == "clip":
            raise inputs.CursorBlocked("Cursor locked")
        raise inputs.ClickAborted("Background click interrupted")


def visit_window(args, mode, stopped, cap):
    directory = args.live_dir

    def check():
        if stopped.is_set() or (directory / "stop").exists():
            raise Stop("Stopped")
        if not window.is_valid(hwnd):
            raise Stop("Game lost focus")

    if stopped.is_set() or (directory / "stop").exists():
        raise Stop("Stopped")
    hwnd = game_window()
    check()
    reader = Reader(4)
    collecting = mode in ("rewards", "property")
    if collecting:
        bot, hud = rewards.Rewards(mode == "property"), CombatHud()
    previous = None
    current = 1
    misses = 0
    opened = False
    remaining = 180 if collecting else 7 * args.quantity + 6
    interrupted = 0
    fade = None
    while remaining > 0:
        check()
        rect = window.client_rect(hwnd)
        left, top, width, height = rect
        if height < 1 or abs(width / height - W / H) > .01:
            raise Stop("Use a 16:9 game window")
        foreground = window.is_foreground(hwnd)

        def valid():
            return (not stopped.is_set() and not (directory / "stop").exists()
                    and window.is_valid(hwnd) and window.is_foreground(hwnd) == foreground
                    and window.client_rect(hwnd) == rect)

        def capture():
            if foreground:
                return capture_screen_bgr(*rect)
            return cap.capture_roi_bgr(hwnd, width, height, 0, 0, width, height)

        frame = capture()
        if frame is None or frame.max() < 12:
            previous = None
            fade = fade or time.monotonic()
            if time.monotonic() - fade > 15:
                return "Screen not verified"
            time.sleep(.15)
            continue
        fade = None
        remaining -= 1
        if collecting:
            screen = bot.look(reader, hud, frame)
            if battle_paused(screen.boxes):
                return BATTLE_NOTICE
            action = bot.decide(screen)
            if bot.done:
                return "Some pages skipped" if bot.missed else "Visit complete"
        else:
            boxes = reader.read(frame)
            if battle_paused(boxes):
                return BATTLE_NOTICE
            button = next_button(mode, frame, boxes, args.target, args.quantity, current)
            if not button and mode == "curio" and not opened and current == 1:
                button = offer_tile(boxes, args.target)
            misses = 0 if button else misses + 1
            if misses >= 5:
                return "Screen not verified"
            action = None
            if (button and previous and button.text == previous.text and
                    abs(button.x-previous.x) < 6 and abs(button.y-previous.y) < 6):
                action = (button.text, button.x, button.y)
            previous = button
        check()
        if action:
            if window.client_rect(hwnd) != rect:
                raise Stop("Window moved")
            # Recheck the panel after OCR. A shop card only opens a preview.
            card = mode == "curio" and action[0] == args.target
            now = capture()
            changed = (now is None or now.shape != frame.shape or now.max() < 12
                       or (not card and np.mean(cv2.absdiff(now, frame) > 35) > .07))
            try:
                if changed or not valid():
                    raise inputs.ClickAborted("Preview changed")
                if action[0] == "esc":
                    if foreground:
                        inputs.tap("esc")
                    else:
                        inputs.post_key_tap(hwnd, "esc")
                else:
                    _, x, y = action
                    x, y = round(x*width/W), round(y*height/H)
                    if foreground:
                        inputs.click(left+x, top+y, restore_cursor=False)
                    else:
                        background_click(hwnd, x, y, (left, top), valid)
            except inputs.ClickAborted:
                interrupted += 1
                if interrupted >= 5:
                    return "Screen not verified"
                previous = None
                if collecting:
                    bot.last = None
                remaining += 1
                time.sleep(.15)
                continue
            interrupted = 0
            if not collecting:
                if mode == "curio" and action[0] == args.target:
                    opened = True
                elif action[0] == "+":
                    current += 1
                else:
                    return "Action sent"
                previous = None
        time.sleep(.35 if action else .08)
    return "Screen not verified"


def main(mode):
    parser = argparse.ArgumentParser(description=mode)
    parser.add_argument("--live-dir", type=Path)
    parser.add_argument("--target", default="")
    parser.add_argument("--quantity", type=int, default=1)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if mode not in ("craft", "curio"):
        args.quantity = 1
    if args.self_test:
        return self_test(mode)
    if not args.live_dir or not 1 <= args.quantity <= 99 or (mode in MODES[:3] and not args.target.strip()):
        parser.error("Provide a live directory and the selected action details")
    args.live_dir.mkdir(parents=True, exist_ok=True)
    detail = "Stopped"
    try:
        detail = run(args, mode)
    except Stop as error:
        messages = ("Stopped", "Game lost focus", "Window moved", "Use a 16:9 game window", "Screen not verified")
        detail = str(error) if str(error) in messages else "Check the game window"
    except Exception:
        detail = "Routine failed"
        raise
    finally:
        (args.live_dir / "status.json").write_text(json.dumps({"mode": mode, "detail": detail}), encoding="utf8")
