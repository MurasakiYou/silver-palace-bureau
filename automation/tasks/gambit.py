"""Scarlet Gambit player: reads the table with OCR, thinks with the game's own rules (automation/gambit), plays by mouse.

  python -m automation.tasks.gambit --live-dir DIR   # run elevated, like the game; it acts only while the game is in front
  python -m automation.tasks.gambit --self-test      # needs captures of the screens in SP_FRAMES/gambit/real

Files in the live folder: gambit.log, status.json, journal.json (the run so far, for resuming), snaps/, stop.
"""
import argparse
import difflib
import json
import logging
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import cv2

from automation.core import inputs, window
from automation.core.capture import capture_screen_bgr
from automation.core.runner import HOTKEY_VK, user32
from automation.gambit.engine import DEFAULT_LIVE, HERE, new_state, rules
from automation.gambit.screen import H, W, Reader, num

LIVE = DEFAULT_LIVE  # --live-dir
FRAMES = Path(os.environ.get("SP_FRAMES", "work"))  # real captures for --self-test
log = logging.getLogger("gambit")
EDITIONS = {r"\bfear": 2, r"\bcunning": 3, r"\bdelight": 4, r"\bfervour": 5,
            "恐惧": 2, "狡猾": 3, "愉悦": 4, "狂热": 5}
SLOTS = ((504, 243), (953, 243), (504, 428), (953, 428))  # left top of each shop item's text
PLAY, DISCARD, IDLE = (1022, 577), (577, 577), (800, 470)


def normalized(text):
    return unicodedata.normalize("NFKC", text).strip().lower()


def has_han(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def compact(text):
    return re.sub(r"[\W_]+", "", text)


def matches_title(text, name, name_zh):
    text = normalized(text)
    if name_zh and has_han(text):
        prefix = compact(text)[:len(name_zh)]
        return prefix == name_zh or (len(name_zh) >= 3 and
                                     difflib.SequenceMatcher(None, prefix, name_zh).ratio() >= 0.75)
    return text.startswith(name) or difflib.SequenceMatcher(None, text[:len(name) + 2], name).ratio() > 0.8


def game_window():
    hwnd = window.find_game_window()
    if not hwnd:
        raise Stop("game window not found")
    _, _, w, h = window.client_rect(hwnd)
    if h < 1 or abs(w / h - W / H) > 0.02:
        raise Stop("set the game to a 16:9 window or full screen")
    return hwnd


def write_status(phase, detail="", bot=None):
    i = bot.rules.info if bot and bot._rules is not None and bot.rules.journal else None
    (LIVE / "status.json").write_text(json.dumps({
        "phase": phase, "detail": detail, "level": (bot.level or 0) if bot else 0,
        "wins": bot.wins if bot else 0, "losses": bot.losses if bot else 0,
        "round": i.round if i else 0, "rounds": i.last if i else 0,
        "target": i.target if i else 0, "total": i.total if i else 0, "money": i.money if i else 0}), encoding="utf8")


def joker_spots(n):
    step = min(53, 227 / max(n - 1, 1))  # six and more are squeezed into the same column
    return [(270, round(157 + step * i)) for i in range(n)]


def match_icons(before, after):
    """For each card now, which of the earlier ones it is."""
    left, out = list(range(len(before))), []
    for a in after:
        k = max(left, key=lambda i: cv2.matchTemplate(a, before[i], cv2.TM_CCOEFF_NORMED)[0][0])
        left.remove(k)
        out.append(k)
    return out


def seal_spots(n):
    return [(1340 - 37 * (n - 1) + 74 * i, 225) for i in range(n)]


ROMAN = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]


def difficulty(text):
    label = re.sub(r"^(?:difficulty|难度)", "", normalized(text))
    roman = "".join(label.upper().split()).translate(str.maketrans("L1|", "III"))
    return ROMAN.index(roman) + 1 if roman in ROMAN else None


def status_message(text):
    return text[:1].upper() + text[1:]


class Stop(Exception):
    pass


class Rules:
    """The Lua side, with every call that changes it written to the journal."""

    def __init__(self):
        self.lua = new_state()
        for f in ("policy.lua", "live.lua"):
            self.lua.execute((HERE / f).read_text(encoding="utf8"), name="@" + f)
        self.live = self.lua.globals().Live
        self.journal = []
        data = rules()
        tables, en = data["tables"], data["names"]
        zh = data.get("names_zh", {})
        self.items, self.names, self.names_zh = {}, {}, {}
        for kind, table in ((1, "p_balatrojokerstable"), (2, "p_balatroplanetstable"), (3, "p_balatrotarotstable")):
            for row in tables[table]:
                key, id_ = str(row["CardName"]), row["ID"]
                item = (kind, id_, row["BuyPrice"])
                name = normalized(en[key])
                self.names[kind, id_] = name
                self.items[name] = item
                if zh.get(key):
                    name_zh = normalized(zh[key])
                    self.names_zh[kind, id_] = name_zh
                    self.items[name_zh] = item

    def ask(self, name, *args):
        return self.live[name](*[self.lua.table_from(a, recursive=True) if isinstance(a, (list, tuple)) else a for a in args])

    def do(self, name, *args):
        r = self.ask(name, *args)
        self.journal.append([name, *args])
        (LIVE / "journal.json").write_text(json.dumps(self.journal), encoding="utf8")
        return r

    def replay(self, journal):
        for name, *args in journal:
            self.ask(name, *args)
        self.journal = journal

    def find(self, name):
        """(kind, id, prices) of a shop name, forgiving a misread letter."""
        key = normalized(name)
        exact = self.items.get(key)
        if exact:
            return exact
        if has_han(key):
            key = compact(key)
            exact = self.items.get(key)
            if exact or len(key) < 3:
                return exact
            scores = sorted((difflib.SequenceMatcher(None, key, candidate).ratio(), candidate)
                            for candidate in self.names_zh.values() if len(candidate) >= 3)
            if not scores or scores[-1][0] < 0.75 or (len(scores) > 1 and scores[-1][0] == scores[-2][0]):
                return None
            return self.items[scores[-1][1]]
        hit = difflib.get_close_matches(key, self.names.values(), 1, 0.75)
        return self.items[hit[0]] if hit else None

    @property
    def info(self):
        return self.ask("info")


class Bot:
    def __init__(self, args):
        self.args = args
        self._rules, self.reader = None, Reader()
        self.phase = None       # "round" once this round's first hand was read
        self.skip_seals = False
        self.rerolls = 0
        self.expect = None      # (score total before the play, expected points)
        self.odd = 0            # unknown screens in a row
        self.actions = 0
        self.hwnd = None
        self.travelled = False  # only a start outside the game table may travel
        self.boxes = []
        self.seen = None
        self.unread = self.menu_retries = 0
        self.last_deck = None
        self.level = self.deck = None
        self.decks, self.wins, self.losses = {}, 0, 0

    @property
    def rules(self):
        if self._rules is None:
            self._rules = Rules()
        return self._rules

    # ---- hands and eyes ----
    def stopped(self):
        if (LIVE / "stop").exists() or user32.GetAsyncKeyState(HOTKEY_VK["f10"]) & 0x8000:
            raise Stop("stopped by you")

    def check(self):
        self.stopped()
        if not window.is_valid(self.hwnd):
            self.hwnd = game_window()
        waited = False
        while not window.is_foreground(self.hwnd):
            if not waited:
                log.info("paused: the game is not in front")
                self.status("paused", "Bring Silver Palace to the front to go on")
            waited = True
            time.sleep(0.2)
            self.stopped()
            if not window.is_valid(self.hwnd):
                raise Stop("game closed")

    def grab(self):
        self.check()
        self.frame = capture_screen_bgr(*window.client_rect(self.hwnd))
        return self.frame

    def snap(self, name):
        (LIVE / "snaps").mkdir(exist_ok=True)
        cv2.imwrite(str(LIVE / "snaps" / f"{time.strftime('%H%M%S')}_{name}.png"), self.frame)

    def point(self, x, y):
        left, top, w, h = window.client_rect(self.hwnd)
        return round(left + x * w / W), round(top + y * h / H)

    def click(self, x, y, wait=0.25):
        self.check()
        inputs.click(*self.point(x, y), restore_cursor=False)
        time.sleep(wait)

    def rest(self):
        """Keep the pointer off the cards: hovering lifts them."""
        inputs.glide(*self.point(*IDLE))

    def status(self, phase, detail=""):
        write_status(phase, detail, self)

    # ---- reading ----
    def look(self):
        """(screen name, text boxes)"""
        boxes = self.reader.read(self.grab())
        text = normalized(" | ".join(b.text for b in boxes))
        self.text, self.boxes = text, boxes

        def has(*words):
            return any(w in text for w in words)
        if has("击败所有敌人", "defeat all enemies") and has("闪避", "锁定", "dodge", "lock on"):
            return "combat"
        if (has("table service") and has("next round")) or (has("桌边服务") and has("下一回合")):
            return "shop"
        if has("replenish", "itinerary", "exchanges:", "vitality", "行程补充", "精力补充", "补充方式",
               "行程计划表", "兑换次数:", "精力已满", "今日还可补充", "补充次数已达上限"):
            return "topup"
        if has("漂移", "drift") and has("圈数", "lap") and has("m/s", "最佳成绩", "best time"):
            return "race"
        if has("level selection", "关卡选择"):
            return "levels"
        if has("红藤秘弈", "scarlet gambit") and self.box(
                r"知名度.*级.*通关|(?:renown|reputation).*clear", 1100, 730, W, 855)[0]:
            return "locked"
        if (has("cleared:") and has("challenge")) or (has("已通关") and has("挑战")):
            return "decks"
        if (has("try again") and has("exit", "leave")) or (has("重新挑战", "再次挑战") and has("退出", "离开")):
            return "finished"
        if has("claim rewards", "expend free time", "领取奖励", "耗费空闲行程"):
            return "claim"
        if has("highest chip value", "最高传闻价值"):
            return "result"
        if (has("tally") and has("scarlet finale")) or (has("结算") and has("红藤尽头")):
            return "gateway"
        if has("press anywhere", "click anywhere", "obtained insider info", "victory rewards", "点击空白处",
               "点击任意位置", "空白区域关闭", "秘密线索]获得", "获得秘密线索", "胜利奖励"):
            return "press"
        play_btn = has("play (", "play(", "出牌(", "出牌 (")
        disc_btn = has("discard (", "discard(", "弃牌(", "弃牌 (")
        # The dim Play label often disappears from full-frame OCR with no cards raised.
        if not play_btn and has("火漆印章", "wax seal") and has("回合", "round") and has("重置", "reset"):
            if has("cancel", "取消"):
                return "seal"
            label = normalized(self.reader.line(self.frame, 960, 564, 1084, 590)[0])
            play_btn = bool(re.search(r"(?:出牌|play)\s*\(\d+", label))
            if not play_btn:
                return "busy"
        if has("opponent", "对方:", "对手得分") or play_btn or disc_btn:
            return "seal" if has("cancel", "取消") else "table" if play_btn else "busy"
        # Beside a Cancel, Confirm may spend something.
        if has("confirm", "确认", "确定") and not has("cancel", "取消") and len(boxes) < 12:
            return "confirm"
        return "unknown"

    def box(self, pattern, x0=0, y0=0, x1=W, y1=H):
        for b in self.boxes:
            m = re.search(pattern, normalized(b.text), re.I)
            if m and x0 <= b.x <= x1 and y0 <= b.y <= y1:
                return b, m
        return None, None

    def counter(self, which):
        x = 960 if which == "play" else 515
        m = re.search(r"\((\d+)", normalized(self.reader.line(self.frame, x, 564, x + 124, 590)[0]))
        return int(m[1]) if m else None

    def table(self):
        """Hand, money and counters once two looks in a row agree, or None."""
        prev = None
        for _ in range(12):
            if self.look() != "table":
                return None
            # A scratch on a Bellow card can look like a letter, but not at the height of a lying or a raised card's.
            hand = [c for c in self.reader.hand(self.frame) if min(abs(c[3] - 740), abs(c[3] - 689)) < 6]
            f = self.frame
            plays = self.counter("play")
            disc = self.counter("discard")
            count = re.match(r"(\d+)\D(\d+)$", self.reader.line(f, 770, 828, 830, 848)[0])
            rnd = re.search(r"(\d+)\s*/\s*\d+", self.reader.line(f, 1360, 62, 1450, 84)[0])
            money = num(self.reader.line(f, 318, 36, 420, 60)[0])
            total = num(self.reader.line(f, 1258, 122, 1362, 142)[0])
            goal = num(self.reader.line(f, 1445, 122, 1560, 142)[0])
            state = (tuple((r, s) for r, s, *_ in hand), money, total, goal, plays, disc,
                     rnd and int(rnd[1]))
            good = count and len(hand) == int(count[1]) and None not in state
            if good and state == prev:
                self.unread, self.hand = 0, hand
                return dict(zip(("cards", "money", "total", "goal", "plays", "discards", "round"), state), hand=hand)
            prev = state if good else None
            if not good:
                log.debug("table not clear: %s count=%s", state, count and count[0])
            time.sleep(0.2)
        log.info("table not readable: %s count=%s", state, count and count[0])
        self.snap("unread")
        self.unread += 1
        if self.unread > 5:
            raise Stop("the table stays unreadable")
        return None

    # ---- the round ----
    def raised(self, seal=False):
        """For each card of the hand last read: is it raised? None for one not seen in this look."""
        now = self.reader.hand(self.grab())
        near = [min(now, key=lambda c: abs(c[2] - x), default=None) for _, _, x, *_ in self.hand]
        return [c[3] < (675 if seal else 715)
                if c and abs(c[2] - h[2]) < 20 and (not h[0] or c[:2] == h[:2]) else None
                for c, h in zip(near, self.hand)]

    def select(self, wanted, seal=False):
        """Raise exactly these hand positions (1-based); True when the screen shows it."""
        for attempt in range(9):
            self.rest()
            time.sleep(0.25)
            up = self.raised(seal)
            todo = [i for i, u in enumerate(up, 1) if u is not None and u != (i in wanted)]
            if not todo and None not in up:
                return True
            if attempt == 8:
                break  # observe the last click before reporting failure
            if None in up:
                continue  # hand moving or replaced, don't toggle stale positions
            for i in todo:
                self.click(self.hand[i - 1][2], (700 if seal else 740) + 16 * (attempt % 2), 0.18)
        self.snap("select")
        return False

    def play_round(self):
        t = self.table()
        if not t:
            return
        r = self.rules
        if self.phase == "round" and t["round"] == r.info.round + 1:
            r.do("endRound", t["money"])
            self.phase = None
        if t["round"] != r.info.round:
            raise Stop(f"the table shows round {t['round']}, my notes say {r.info.round}")
        if self.phase != "round":
            r.do("startRound")
            self.phase, self.rerolls, self.skip_seals = "round", 0, False
            log.info("== round %d/%d, goal %d, money %d", t["round"], r.info.last, t["goal"], t["money"])
        if self.expect:
            before, want = self.expect
            got = t["total"] - before
            (log.info if got == want else log.warning)("   scored %d (expected %d)", got, want)
            self.expect = None
        if t["goal"] != r.info.target:
            log.warning("goal reads %d, the tables say %d", t["goal"], r.info.target)
        odd = r.do("sync", [list(c) for c in t["cards"]], t["money"], t["total"], t["plays"], t["discards"])
        if odd:
            log.warning("cards that do not fit my notes: %s", odd)
            self.snap("odd_cards")
        self.status("playing", f"Round {t['round']}/{r.info.last}: {t['total']}/{t['goal']}")
        if len(r.info.tarots) and not self.skip_seals:
            seal = r.ask("tarot")
            if seal:
                return self.use_seal(seal.index, list(seal.cards.values()))
        a = r.ask("act")
        cards = list(a.cards.values())
        names = " ".join("%d/%d" % t["cards"][i - 1] for i in cards)
        log.info("   %s %s (%s %d), %d/%d", a.kind, names, "expect", a.score, t["total"], t["goal"])
        if not self.select(cards):
            log.warning("could not select the cards")
            return
        self.click(*(PLAY if a.kind == "play" else DISCARD))
        self.rest()
        if a.kind == "play":
            self.expect = (t["total"], r.do("play", cards))
        else:
            r.do("discard", cards)
        self.actions += 1
        # The counter drops when the server has accepted it.
        key, old = ("plays", "play") if a.kind == "play" else ("discards", "discard")
        for _ in range(60):
            time.sleep(0.25)
            s = self.look()
            n = self.counter(old) if s in ("table", "busy") else None
            if s in ("press", "shop", "confirm") or (n is not None and n < t[key]):
                return
        log.warning("the %s counter did not move", old)
        self.snap("stuck")

    # ---- Informants and Wax Seals in their slots ----
    def open_card(self, kind, index):
        """Click a slot card until its bubble shows the name we expect."""
        i = self.rules.info
        ids = list((i.jokers if kind == 1 else i.tarots).values())
        name, down = self.rules.names[kind, ids[index - 1]], 75 if self.look() == "shop" else 0
        name_zh = self.rules.names_zh.get((kind, ids[index - 1]))
        if kind == 3:
            count = self.count("wax seals")
            if count is not None and count != len(ids):
                log.info("seal count changed: screen %d, notes %d", count, len(ids))
                if count < len(ids) and len(set(ids)) == 1:
                    ids = ids[:count]
                    self.rules.do("setInventory", None, ids)
                else:
                    return None
            if not ids:
                return None
            index = min(index, len(ids))
        spots = joker_spots(len(ids)) if kind == 1 else seal_spots(len(ids))
        for x, y in ([spots[index - 1]] + [s for s in spots if s != spots[index - 1]]) * 2:  # a click closes a bubble left open
            self.click(x, y + down, 0.6)
            self.look()
            texts = [b.text for b in self.boxes]
            if kind == 1:  # a shop item's title shines through beside the bubble's: read the bubble alone too
                texts += [b.text for b in self.reader.read(self.frame, 340, y + down + 18, 575, min(y + down + 130, H))]
            else:
                texts += [b.text for b in self.reader.read(self.frame, 1030, y + down - 85, 1540, y + down + 165)]
            if any(matches_title(t, name, name_zh) for t in texts):
                self.at = x, y + down
                return name
            log.info("   no %s at (%d, %d): %s", name, x, y + down, self.text[:150])
            self.click(300, 520, 0.4)
        self.snap("no_card")
        if kind == 3:
            return None
        raise Stop(f"could not open {name}")

    def count(self, what):
        x, y = (218, 109) if what == "informants" else (1290, 278)
        y += 75 if ("table service" in self.text or "桌边服务" in self.text) else 0
        m = re.search(r"(\d+)\s*/\s*\d+", self.reader.line(self.frame, x, y, x + 106, y + 20)[0])
        return int(m[1]) if m else None

    def gone(self, what, before):
        """Wait until one card fewer lies in the slots."""
        for _ in range(24):
            time.sleep(0.25)
            self.look()
            n = self.count(what)
            if n is not None and n < before:
                return True
        self.snap("still_there")
        return False

    def icons(self, spots):
        k = self.grab().shape[1] / W
        return [cv2.resize(self.frame[round((y - 19) * k):round((y + 19) * k), round(248 * k):round(320 * k)], (72, 38),
                           interpolation=cv2.INTER_AREA) for _, y in spots]

    def reorder(self):
        """Drag the Informants into the order that multiplies last, and read back what the game made of it."""
        for _ in range(3):
            ids, same = self.rules.ask("order")
            if same:
                return
            want, now = list(ids.values()), list(self.rules.info.jokers.values())
            down = 75 if self.look() == "shop" else 0
            spots = [(x, y + down) for x, y in joker_spots(len(now))]
            before, was = self.icons(spots), list(now)
            for i, id_ in enumerate(want):
                k = now.index(id_, i)
                if k == i:
                    continue
                self.check()
                inputs.glide(*self.point(*spots[k]))
                inputs.mouse_down()
                time.sleep(0.25)
                inputs.glide(*self.point(spots[i][0], spots[i][1] - 12), 0.5)
                time.sleep(0.25)
                inputs.mouse_up()
                time.sleep(0.6)
                now.insert(i, now.pop(k))
            self.rest()
            time.sleep(0.5)
            got = match_icons(before, self.icons(spots))
            self.rules.do("setOrder", [was[k] for k in got])
            log.info("   order: %s", ", ".join(self.rules.names[1, was[k]] for k in got))
        self.snap("order")
        log.warning("the Informants do not take the order I want")

    def sell_joker(self, index):
        before = len(self.rules.info.jokers)
        name = self.open_card(1, index)
        self.click(430, self.at[1], 0.5)
        if not self.gone("informants", before):
            raise Stop(f"{name} was not sold")
        self.rules.do("sell", index)
        log.info("   sold %s", name)

    def use_seal(self, index, cards):
        name = self.open_card(3, index)
        if not name:
            self.skip_seals = True
            log.info("seal unavailable, continuing without it this round")
            return False
        before = len(self.rules.info.tarots)
        index = min(index, before)
        log.info("   use %s on %s", name, cards)
        self.click(self.at[0], self.at[1] + 111, 0.5)
        if cards:
            time.sleep(0.5)
            if not self.select(cards, seal=True):
                raise Stop("could not select the cards for a seal")
            self.click(1008, 824, 0.5)
        self.rest()
        if not self.gone("wax seals", before):
            raise Stop(f"{name} was not used")
        self.rules.do("useTarot", index, cards)
        time.sleep(1.0)
        return True

    # ---- the shop ----
    def shop_items(self):
        out = []
        for x, y in SLOTS:
            name = self.reader.line(self.frame, x - 4, y + 3, x + 200, y + 28)[0]
            found = self.rules.find(name)
            if not found:  # sold, or a name that does not read
                if len(name) > 3 or (has_han(name) and len(name) >= 2):
                    log.warning("unknown item %r", name)
                out.append(None)
                continue
            kind, id_, prices = found
            boxes = self.reader.read(self.frame, x - 6, y + 28, x + 278, y + 140)
            words = normalized(" ".join(b.text for b in boxes))
            edition = 1
            if kind == 1:
                edition = next((n for w, n in EDITIONS.items() if re.search(rf"{w}\s*:", words)), 1)
            price = num(self.reader.line(self.frame, x + 178, y + 144, x + 208, y + 166)[0])
            if kind == 1 and edition == 1 and prices.count(price) == 1:
                edition = prices.index(price) + 1
            table = prices[edition - 1] if kind == 1 else prices
            if price != table:
                log.warning("%s: price reads %s, the tables say %s", name, price, table)
            out.append({"item": [kind, id_, edition, table], "name": self.rules.names[kind, id_].title(), "fate": bool(re.search(r"\bfate\s*:|宿命\s*:", words)),
                        "at": (x + 230, y + 155)})
        return out

    def money(self):
        return num(self.reader.line(self.frame, 288, 40, 380, 66)[0])

    @staticmethod
    def purchase(before, after, wanted, spent):
        remaining = [item["item"] for item in after if item]
        missing = []
        for item in before:
            if not item:
                continue
            if item["item"] in remaining:
                remaining.remove(item["item"])
            else:
                missing.append(item)
        if not remaining and len(missing) == 1 and missing[0]["item"][3] == spent:
            return missing[0] if missing[0]["item"] != wanted["item"] else wanted
        return None

    def visit_shop(self):
        time.sleep(0.4)
        if self.look() != "shop":
            return
        r, money = self.rules, self.money()
        if money is None:
            return
        if self.phase == "round":
            r.do("endRound", money)
            self.phase, self.expect = None, None
            log.info("== shop before round %d, money %d", r.info.round, money)
        items = self.shop_items()
        shown = [i for i in items if i]
        cost = num(self.reader.line(self.frame, 508, 794, 534, 820)[0])
        log.info("   shop: %s | money %d, reroll %s", ", ".join(f"{i['name']}{i['item'][1:]}" for i in shown), money, cost)
        self.status("shop", f"Before round {r.info.round}/{r.info.last}, {money} Insider Info")
        a = r.ask("shop", [i["item"] for i in shown], money, cost if cost else 99, self.rerolls)
        if a.kind == "leave":
            self.reorder()
            self.click(1003, 807, 1.0)
        elif a.kind == "reroll":
            self.click(620, 807, 1.0)
            r.do("reroll")
            self.rerolls += 1
        elif a.kind == "buy":
            it = shown[a.index - 1]
            if a.sell:
                self.sell_joker(a.sell)
                self.click(300, 520, 0.4)
                self.look()
                money = self.money()
                items = self.shop_items()
                it = next((i for i in items if i and i["item"] == it["item"]), None)
                if not it or money is None:
                    return
            log.info("   buy %s for %d (gain %.2f)", it["name"], it["item"][3], a.gain)
            self.click(*it["at"], 0.3)
            for _ in range(20):
                time.sleep(0.25)
                self.look()
                now = self.money()
                if now is not None and now < money:
                    # A money drop alone does not identify the item. Another slot
                    # can disappear while the intended seal is still for sale.
                    self.rest()
                    for _ in range(3):
                        time.sleep(0.3)
                        if self.look() != "shop":
                            continue
                        balance = self.money()
                        if balance is None:
                            continue
                        bought = self.purchase(items, self.shop_items(), it, money - balance)
                        if bought:
                            if bought is not it:
                                log.info("shop removed %s instead of %s", bought["name"], it["name"])
                            r.do("buy", bought["item"], bought["fate"])
                            return
                    log.warning("purchase could not be verified, leaving inventory unchanged")
                    return
            self.snap("not_bought")
            raise Stop("the purchase did not go through")
        else:
            if not self.use_seal(a.index, []):
                self.click(1003, 807, 1.0)
        self.actions += 1

    # ---- the way here ----
    def click_text(self, pattern, wait, at=None):
        """Click the text, or a fixed place once the text shows that the right menu is open."""
        for _ in range(24):
            if self.look() == "combat":
                self.stop_in_combat()
            b, _ = self.box(pattern)
            if b:
                self.click(*(at or (b.x, b.y)), wait)
                return True
            time.sleep(0.15)
        return False

    def table_prompt(self):
        return self.box(r"^(?:f\s*)?(?:scarlet gambit|红藤秘弈)", 840, 400, 1010, 620)[0]

    def sit_down(self, *, refresh=True):
        """Press F when the table's prompt shows (its floating sign has the same words)."""
        if refresh and self.look() == "combat":
            self.stop_in_combat()
        if not self.table_prompt():
            return False
        self.check()
        inputs.tap("f")
        time.sleep(4)
        return True

    def stop_in_combat(self):
        self.snap("combat")
        raise Stop("Finish combat and return to the open world before starting again")

    def travel(self):
        """From anywhere in the open world to the card table: Esc > City Affairs > Recreational Pursuits > fast travel."""
        self.travelled = True
        log.info("not in Scarlet Gambit: travelling there")
        self.status("starting", "Travelling to Scarlet Gambit")
        city = r"^(?:city affairs|城中动向)"
        if not self.box(city)[0]:
            self.check()
            inputs.tap("esc")
            time.sleep(0.3)
        # "Recreational Pursuits" itself does not read: script lettering runs across it.
        for pattern, wait, at in ((city, 2, None), (r"^(?:curio exchange|内幕交换)", 2, (800, 336)),
                                  (r"^(?:scarlet gambit|红藤秘弈)", 2, None),
                                  (r"fast travel|快速移动", 5, None)):
            if not self.click_text(pattern, wait, at):
                self.snap("travel")
                log.info("travel target missing: %s", pattern)
                raise Stop("Travel unavailable. Open the card table and start again")
        for _ in range(60):  # loading ends when the world's text is back
            time.sleep(1)
            self.look()
            if len(self.boxes) > 4 and "%" not in self.text:
                break
        time.sleep(4)
        for turn in (260, 0, 0, 130, -260):  # the table is to the right of the arrival point
            self.check()
            for _ in range(20):
                inputs.move_rel(turn // 20, 0)
                time.sleep(0.012)
            inputs.tap("w", 0.5)
            time.sleep(1)
            if self.sit_down():
                return
        self.snap("travel")
        raise Stop("travel: arrived, but the Scarlet Gambit prompt did not show")

    # ---- between runs ----
    def new_rules(self, level=None):
        self._rules, self.phase, self.expect, self.level = None, None, None, level

    def menu_retry(self, screen, detail):
        self.menu_retries += 1
        if self.menu_retries == 1:
            log.info("waiting for %s: %s", screen, detail)
        if self.menu_retries >= 10:
            log.warning("%s stalled: %s", screen, detail)
            self.snap(screen)
            raise Stop("Could not read the deck or difficulty. Reopen the card table and start again")

    def pick_deck(self, locked=False):
        """Go right to the first deck with a level left."""
        deck = num(self.reader.line(self.frame, 118, 250, 218, 350)[0])
        cleared = "0/0" if locked else self.reader.line(self.frame, 1350, 814, 1452, 838)[0]
        m = re.search(r"(\d+)\D+(\d+)", cleared)
        if not deck or not 1 <= deck <= 6 or not m:
            self.menu_retry("decks", f"deck={deck} cleared={cleared!r}")
            return time.sleep(0.4)
        if self.last_deck == deck:
            self.menu_retry("decks", f"still on deck {deck}")
        else:
            self.menu_retries = 0
        self.last_deck = deck
        done, all_ = int(m[1]), int(m[2])
        self.decks[deck] = (done, all_)
        self.status("menu", "Choosing a level")
        if done < all_ and (not self.args.decks or deck in self.args.decks):
            log.info("deck %d: %d/%d cleared", deck, done, all_)
            self.deck = deck
            self.click(1420, 792, 2.0)
        elif len(self.decks) == 6:
            if (0, 0) in self.decks.values() and all(a == b for a, b in self.decks.values()):
                raise Stop("Every unlocked level is cleared")
            raise Stop("every level is cleared" if all(a == b for a, b in self.decks.values()) else "the chosen decks are cleared")
        else:
            self.check()
            inputs.tap("e")
            time.sleep(1.5)

    def pick_level(self):
        crop = (1212, 121, 1345, 141)
        text = self.reader.line(self.frame, *crop)[0]
        shown = difficulty(text)
        if shown is None:
            # The line reader can duplicate strokes (难度VⅧI). Detect the
            # tight text box before recognition. Wider crops can lose an I.
            boxes = self.reader.read(self.frame, *crop)
            if len(boxes) == 1:
                shown = difficulty(boxes[0].text)
        if not self.deck:  # started on this screen: the deck is written on the previous one
            self.check()
            inputs.tap("esc")
            return time.sleep(2.0)
        want = self.decks[self.deck][0] + 1
        if shown != want:
            self.menu_retry("levels", f"difficulty={text!r} want={want}")
            self.click(132, 150 + 92 * (want - 1), 1.0)
            return
        level = self.deck * 100 + want
        button = normalized(self.reader.line(self.frame, 1330, 810, 1450, 840)[0])
        if "continue" in button or "继续" in button:
            if self.level != level:
                raise Stop("a run I have no notes for is in progress: finish it, or end it with Tally")
        elif "begin" in button or "开始" in button:
            self.new_rules(level)
            self.rules.do("new", level)
            log.info("==== level %d", level)
        else:
            self.menu_retry("levels", f"button={button!r}")
            return time.sleep(0.4)
        self.menu_retries = 0
        self.click(1388, 825, 3.0)

    def result(self):
        win = "out of plays" not in self.text and "竞秘失败" not in self.text
        if self.rules.journal:
            i = self.rules.info
            log.info("==== level %s %s in round %d/%d", self.level, "CLEARED" if win else "LOST", i.round, i.last)
            self.snap("won" if win else "lost")
            old = LIVE / "journal.json"
            old.replace(LIVE / f"run_{self.level}_{'won' if win else 'lost'}_{time.strftime('%m%d_%H%M%S')}.json")
            self.wins, self.losses = self.wins + win, self.losses + (not win)
            self.new_rules()
            self.decks = {}
        self.click(800, 838, 1.5)

    # ---- everything else ----
    def step(self):
        s = self.look()
        if (s, self.text[:60]) != self.seen:
            log.debug("%s | %s", s, self.text[:200])
            self.seen = (s, self.text[:60])
        if s == "combat":
            self.stop_in_combat()
        if s == "unknown" and self.travelled and self.box(r"^(?:city affairs|城中动向)", 0, 0, 400, 130)[0]:
            raise Stop("Travel unavailable. Open the card table and start again")
        if s == "race":
            raise Stop("Finish the race and return to the open world before starting again")
        if s not in ("decks", "locked"):
            self.last_deck = None
        if s not in ("decks", "locked", "levels"):
            self.menu_retries = 0
        if s not in ("unknown", "busy"):
            self.odd, self.travelled = 0, True
        if s == "table":
            self.play_round()
        elif s == "shop":
            self.visit_shop()
        elif s in ("decks", "locked"):
            self.pick_deck(locked=s == "locked")
        elif s == "levels":
            self.pick_level()
        elif s == "gateway":
            self.click(583, 809, 2.0)
        elif s == "result":
            self.result()
        elif s == "claim":
            self.click(588, 825, 2.5)  # Skip repeat rewards without spending Free Time.
        elif s == "topup":
            log.info("closing a top-up offer: %s", self.text[:120])
            b, _ = self.box("^(?:cancel|取消)$")
            if not b:
                raise Stop("a top-up offer is open and has no Cancel")
            self.click(b.x, b.y, 1.5)
        elif s == "finished":
            log.info("items: %s", self.text[:160])
            self.click(588, 825, 4.0)
        elif s == "press":
            self.click(800, 808, 0.6)
        elif s == "confirm":
            b, _ = self.box("confirm|确认|确定")
            self.click(b.x, b.y, 0.8)
        else:
            self.odd += 1
            if s == "unknown" and not self.travelled:
                if self.table_prompt():
                    self.travelled = self.sit_down(refresh=False)
                    return
                if self.box(r"^(?:scarlet gambit|红藤秘弈)", 0, 0, W, 399)[0] and self.box(r"冲刺|sprint|功能轮盘")[0]:
                    for _ in range(3):
                        self.check()
                        inputs.tap("w", 0.45)
                        if self.sit_down():
                            self.travelled = True
                            return
                return self.travel()
            if self.odd in (20, 60):
                self.snap(s)
            if self.odd > 120:
                raise Stop(f"screen not known: {self.text[:200]}")
            time.sleep(0.4)

    def run(self):
        end = time.time() + self.args.minutes * 60
        while time.time() < end and (not self.args.steps or self.actions < self.args.steps):
            self.step()
        raise Stop("time or step limit")


def self_test():
    """Offline, on the captures in FRAMES. Prints one PASS line."""
    bot, clicks = Bot(argparse.Namespace(decks=None)), []
    bot.click = lambda x, y, wait=0: clicks.append((round(x), round(y)))
    bot.check = bot.stopped = lambda: None
    bot.snap = bot.status = lambda *a: None

    def show(name):
        im = cv2.imread(str(FRAMES / f"gambit/real/{name}.png"))
        assert im is not None, f"capture {name} is missing"

        def grab():
            bot.frame = im
            return im
        bot.grab = grab
        clicks.clear()
    for name, want in {"shop1": "shop", "hand1": "table", "tutorial": "confirm", "round_start": "press", "round_end": "press",
                       "tally": "gateway", "result": "result", "claim": "claim", "claimed": "finished", "decks": "decks",
                       "levels": "levels", "replenish": "topup"}.items():
        show(name)
        got = bot.look()
        assert got == want, f"{name} reads as {got}"
    hands = {"hand1": "1/4 13/1 13/3 10/1 10/3 7/1 6/4 3/1", "edition_card": "13/1 10/4 8/1 7/1 7/4 6/3 4/3 3/2 2/3",
             "bellow_feather": "1/4 13/4 12/2 12/3 11/1 9/3 7/3 6/1 3/3", "seize_cards": "13/1 13/3 12/2 11/1 8/4 7/3 5/4 4/4"}
    for name, want in hands.items():
        show(name)
        got = " ".join("%d/%d" % c for c in bot.table()["cards"])
        assert got == want, f"{name}: {got}"
    # The Ace's scratch reads as a letter of its own here, between the Ace and the Queen.
    show("select_scratch")
    bot.hand = [(0, 0, x) for x in (482, 576, 672, 758, 857, 942, 1036, 1127)]
    assert bot.raised() == [True, False, True, True, True, False, True, False], bot.raised()
    show("shop1")
    bot.look()
    assert [i["item"] for i in bot.shop_items()] == [[2, 6, 1, 3], [1, 64, 2, 5], [2, 8, 1, 3], [3, 7, 1, 2]] and bot.money() == 24
    show("shop_bubble")  # the bubble's title and the shop item behind it read as one box
    bot.rules.names = {(1, 41): "fortune crown"}
    bot.rules.ask = lambda *a: argparse.Namespace(jokers=dict.fromkeys(range(1, 7), 41))
    assert bot.open_card(1, 5) == "fortune crown" and len(clicks) == 1, clicks
    # Skip repeat rewards before and after cancelling an unexpected top-up offer.
    show("claim")
    bot.step()
    assert clicks == [(588, 825)], clicks
    show("replenish")
    bot.step()
    assert clicks == [(658, 637)] or clicks == [(657, 637)], clicks
    show("claim")
    bot.step()
    assert clicks == [(588, 825)], clicks
    print("PASS: 12 screens, 4 hands, shop, reward skips and top-up cancellation")


def main():
    global LIVE
    p = argparse.ArgumentParser()
    p.add_argument("--steps", type=int, default=0, help="stop after this many plays/purchases (tests)")
    p.add_argument("--minutes", type=float, default=600)
    p.add_argument("--decks", type=int, nargs="+", help="only these decks (1-6)")
    p.add_argument("-v", action="store_true")
    p.add_argument("--self-test", action="store_true", help="check the readers on saved captures and exit")
    p.add_argument("--live-dir", type=Path, default=LIVE, help="where the log, status and stop file go")
    args = p.parse_args()
    LIVE = args.live_dir
    if args.self_test:
        return self_test()
    LIVE.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=LIVE / "gambit.log", level=logging.DEBUG if args.v else logging.INFO, encoding="utf8",
                        format="%(asctime)s %(levelname).1s %(message)s", datefmt="%H:%M:%S")
    log.info("---- start %s", " ".join(sys.argv[1:]))
    bot = None
    try:
        hwnd = game_window()
        focused = window.focus(hwnd)
        write_status("starting", "Loading the card reader")
        bot = Bot(args)
        bot.hwnd = hwnd
        if not focused and not window.is_foreground(hwnd) and not window.focus(hwnd):
            log.warning("could not bring the game to the front")
        saved = LIVE / "journal.json"
        if saved.exists():
            j = json.loads(saved.read_text(encoding="utf8"))
            bot.rules.replay(j)
            names = [e[0] for e in j]
            starts, ends = names.count("startRound"), names.count("endRound")
            bot.phase = "round" if starts > ends else None
            bot.level = j[0][1]
        bot.run()
    except Stop as e:
        log.info("exit: %s", e)
        write_status("off", status_message(str(e)), bot)
    except Exception:
        log.exception("exit: error")
        write_status("off", "Stopped by an error, see gambit.log", bot)


if __name__ == "__main__":
    main()
