"""Vision & state classifier for Silver Palace's Hilbert's Hotel roguelike (English and Simplified Chinese clients).

Combines:
  1. Optional door marker sprites (assets/hilbert/door_*.png; not shipped: doors are found by their labels).
  2. Glowing hourglass beacon finder for starting combat rooms.
  3. RapidOCR on compact UI regions for English and Simplified Chinese screen and button classification
     (Card picks, Random Events, Supplies Shop, F-prompts, Check-Out settlement, Combat HUD).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import difflib
from pathlib import Path
import re
import sys
import time

import cv2
import numpy as np
from automation.tasks import hilbert_zh as zh

REPO = Path(__file__).resolve().parents[2]
ASSETS_DIR = Path(getattr(sys, "_MEIPASS", REPO)) / "assets/hilbert"
TEMPLATE_DIR = Path(getattr(sys, "_MEIPASS", REPO / "automation")) / "templates" / "hilbert"
NORM_W, NORM_H = 1280, 720

# Door priority (lower index = preferred when multiple doors are visible)
DOOR_PRIORITY_SAFE = ("boss", "battle", "event", "shop", "elite")
DOOR_PRIORITY_ALL = ("boss", "battle", "elite", "event", "shop")

# English strings from c_en.data, matched to the UI scripts that show them (docs/GAME.md, "Hilbert's Hotel screens").
# Shops: "Store" (c_UMG_WP_WantedPosterShop, button "Purchase") and "Catalyst Shop" (c_UMG_WP_WantedPosterGemShop,
# whose buy button reads "Confirm"!). Checked first, so a shop is never taken for a card pick or settlement.
SHOP_TITLES = ("store",)
# Not "Supplies Shop": that is the label floating over a shop room's door in the world (live bug, 16:29). Not
# "Hospitality Voucher" either: a Memento's text names it on the "Mementos Obtained" tip (190244 snapshot).
SHOP_KEYWORDS = (
    "catalyst shop", "privilege card shop", "memento shop", "silvercraft shop", "gift shop",
    "purchase", "sold out", "view path",
)
# Labels floating over each room door, spaces removed because OCR often drops them ("SuppliesShop"): 1910000064..68
# ("Battle", "Elite Battle", "Boss Battle", "Supplies Shop", "Random Event"), the battle variants 1910000057 / 119 and
# 1910000045..47 ("Combat", "Elite Battle", "Boss Battle"; the first room's battle doors read "Combat", 185940 snapshot).
# The shop names (1910000059..61, 98) are the shops' own titles and maybe shop door variants. No "Rest" or "Elite/Boss
# Combat" text exists in the client; "Restore HP" is left out (it is also the clerk's F prompt).
DOOR_LABELS = {
    "bossbattle": "boss", "bosscombat": "boss", "elitebattle": "elite", "elitecombat": "elite",
    "battle": "battle", "combat": "battle", "battle-hard": "battle", "battle-memento": "battle",
    "randomevent": "event", "suppliesshop": "shop", "catalystshop": "shop", "privilegecardshop": "shop",
    "mementoshop": "shop", "silvercraftshop": "shop",
}
# Door-label OCR tiles: two half-width tiles (one wide crop gets shrunk to the detector's 736 px and the small labels
# vanish) from the left edge (a door at x 0.03 has its label there), overlapping by 0.08 so a label one tile cuts is
# read whole by the other. From the top edge: a close door's label sits above y 0.08 just before it scrolls off.
DOOR_TILES, DOOR_Y0, DOOR_Y1 = ((0.0, 0.54), (0.46, 1.0)), 0.0, 0.62
# Objective line under the left HUD (1911000003..18), at about (0.10, 0.285) of the client. Matched with the spaces
# removed and typo tolerant: live OCR read "roomdoor", "roomdoo", "tom door", "rom door to", "room o o" (19:00 run).
DOOR_OBJECTIVE_RE = re.compile(r"r[o0]+md|doorto|selecta?r[o0]+m|nextr[o0]+m")
DOOR_OBJECTIVES = ("room door", "next room")
# Last room (1911000008/09): "Interact to finish this run and tally the results. / (Optional) Use Vitality to receive
# rewards. / (Optional) Select a room door to enter, and take on a bonus challenge." Any of its lines means the Check
# Out NPC (and the Check-In Incentives), never the optional bonus door.
FINISH_CUES = ("interact to finish", "finish this run", "tally the results", "bonus challenge", "use vitality to receive")
TARGET_OBJECTIVES = ("interact with the target", "interact to heal") + FINISH_CUES
INWORLD_OBJECTIVES = DOOR_OBJECTIVES + TARGET_OBJECTIVES + ("defeat", "survive")
# Results screen (c_UMG_BW_WPUI_Settlement): title "Check Out" (cleared) or "Cancel Room" (failed) plus summary rows.
SETTLE_TITLES = ("check out", "cancel room", "challenge failed")
SETTLE_CUES = (
    "points level", "weekly earnings", "membership privileges", "points exchange", "partners",
    "activated echoes", "silvercrafts obtained", "try again",
)
# Lobby panel of an ongoing stay (c_UMG_BW_WPUI_Content): "Finish & Check Out" ENDS the run, so never touch it.
ENTRANCE_KEYWORDS = ("finish & check out", "extend stay", "check-in incentives")
# Esc pause menu ("Leave for Now" / "End and Tally") and its "Stay Summary ... Tally now?" popup: close both with Esc.
PAUSE_KEYWORDS = ("leave for now", "end and tally")
TALLY_KEYWORDS = ("stay summary", "tally now")
# Card picks (SMC_WP_WantedPosterBackground titles + tips); the screen's Confirm button is keyboard F, cards are 1/2/3.
CARD_KEYWORDS = (
    "select privilege cards", "select memento", "select catalysts", "select silvercraft",
    "select 1 privilege card", "select 1 memento", "select 1 catalyst", "select 1 silvercraft",
    "choose reward", "select completion reward", "reshape catalyst", "reform catalysts",
)
# Reward tips after a pick or an event ("Mementos Obtained" + "Click anywhere to close."): the title at the top, the
# hint anywhere. Checked before shops; the results screen also says "Press anywhere to close", so not on it.
DISMISS_KEYWORDS = ("click anywhere to close", "tap anywhere to close", "press anywhere to close")
DISMISS_TITLES = ("mementos obtained", "catalysts obtained", "privilege cards obtained", "silvercrafts obtained",
                  "items obtained")
# Last room's Check-In Incentives popup (c_UMG_BW_WPU_RedeemPopup, 1910000053..55/249/250/259/333): "Give Up",
# "Claim (1×)", "Claim (2×)" left to right. Claim without enough Vitality opens the Vitality top-up
# (c_UMG_StaminaExchangeUI_Redeem_Popup: "Replenish {0}", "Exchanges: N", Confirm / Cancel), which spends items: never
# confirmed, only closed.
STAMINA_KEYWORDS = ("replenish", "restore vitality", "insufficient vitality", "exchange vitality", "top up", "exchanges:")
# The adjacent Vitality cost can be part of the same OCR box.
CLAIM_RE = re.compile(r"claim\s*\(?\s*([12])\s*[x×]?\s*\)?(?:\s*[x×]\s*(?:60|120))?$")
FREE_RE = re.compile(r"weekly free rewards remaining\D{0,3}(\d+)")
EVENT_KEYWORDS = ("event complete", "event ended", "decision", "random event", "the deal", "random rewards")
# Never click these, whatever screen we think we are on.
FORBIDDEN_BUTTONS = (
    "purchase", "try again", "end and tally", "leave for now", "finish & check out", "refresh", "give up", "check in",
)
# Battle cues: the time-limit clock above the arena ("04:43.68"), the objective line ("Defeat ...", "Survive until
# time runs out."), or the Endless Adversaries counters. The exploration HUD's "Progress N/M" is not one.
TIMER_RE = re.compile(r"\b\d{1,2}:[0-5]\d(?:[.:]\d{2})?\b")
OBJECTIVE_RE = re.compile(r"\bdefeat\b|\bsurvive\b")
HORDE_CUES = ("total defeated", "hits taken")
# F-prompt labels (1910000076..82). "Purchase" (shop clerk) only when the runner asks (classify shop_prompt), "Restore HP"
# only in a rest room ("Interact to heal."); "Awaken Impression" is left alone.
PROMPT_LABELS = ("start battle", "start event", "claim rewards", "check out")
REDEEM_PROMPT = "incentives"  # "Check-In Incentives" (1910000112) in the last room; OCR may drop the hyphen
ALL_PROMPTS = PROMPT_LABELS + ("purchase", "restore hp", "awaken impression", REDEEM_PROMPT)
HEAL_OBJECTIVE = "interact to heal"
# Exploration HUD "Progress" with N and /M (lt_CSM_PUI_WP_HilbertHUDInfo): a new N means a new room.
PROGRESS_RE = re.compile(r"progress\D{0,12}?(\d{1,2})\s*/\s*(\d{1,2})")
# Reward cards, measured on real frames (185609/185645/190414 snapshots): centres x 0.26 / 0.50 / 0.74, cards about
# 0.17 wide from y 0.18 to 0.70; the emblem at y ~0.30 is clicked (the text below has glossary links), Confirm sits at
# (0.89, 0.92). The UMG layout's 0.30 / 0.70 did not match the real screen.
CARD_SLOTS_X = (0.26, 0.50, 0.74)
CARD_HALF_W, CARD_Y0, CARD_Y1 = 0.065, 0.22, 0.68
CARD_CLICK_Y, CARD_CONFIRM_XY = 0.30, (0.89, 0.92)
# Confirm pill: lit (mean HSV V 210, real 230957 snapshot) once a card is selected and the 0.5 s Timer_BanConfirm is
# over; dark outline (V 25..49 on 14 other real card frames) before that; hidden while the picked card flies off.
CARD_CONFIRM_BOX, CONFIRM_LIT_V = (0.84, 0.90, 0.94, 0.94), 120
DOUBLED_CHIPS = "doubled chips"  # Memento: +50% Hospitality Vouchers, bought before anything else
# Store grid (real captures work/hilbert/real/store.png 2000x1125 and store_520.jpg 1280x720): each card's price pill sits at
# its bottom, the name just above it, "Lv. N" (catalysts) at the top. The quality glow behind the name has hue 18 (gold),
# 133 (purple) or 109 (blue); catalysts are grey (T_RogueQualityBg_07). Every offset is a fraction of the client height.
PRICE_RE = re.compile(r"\D?(\d{2,5})")  # the voucher glyph in front sometimes reads as a stray character
LEVEL_RE = re.compile(r"lv\.?\s*(\d+)")
TIER_NAMES = {4: "gold", 3: "purple", 2: "blue", 1: "plain"}
CARD_CLICK_DY = 0.04  # name row, above the price pill
EVENT_DIALOGUE_XY = (0.50, 0.87)  # Random Event dialogue box (bottom centre); the whole screen advances it


def _norm(text: str) -> str:
    return zh.canonical(text)


def _door_kind(text: str) -> str | None:
    if zh.has_han(text):
        return zh.door(text)
    key = _norm(text).strip(" .").replace(" ", "")
    matches = difflib.get_close_matches(key, DOOR_LABELS, n=1, cutoff=0.8)
    return DOOR_LABELS[matches[0]] if matches else None


def _hue_tier(hue: float) -> int:
    """OpenCV hue of a quality glow -> tier: gold 18, purple 133, blue 109 (T_RogueQualityBg_03/04/05)."""
    return 4 if 10 <= hue < 35 else 2 if 90 <= hue < 122 else 3 if 122 <= hue < 165 else 1


def is_inworld_hud(boxes: list[OcrBox]) -> bool:
    """The room objective line is on screen under the left HUD, so this is the 3D world, not a fullscreen panel
    (the Random Event panel shows only its own "Progress" copy)."""
    for b in boxes:
        if b.cx < 0.32 and 0.18 <= b.cy <= 0.45:
            text = zh.objective(b.text)
            if any(c in text for c in INWORLD_OBJECTIVES) or DOOR_OBJECTIVE_RE.search(text.replace(" ", "")):
                return True
    return False


@dataclass
class OcrBox:
    text: str
    score: float
    cx: float  # normalized 0..1 of full client width
    cy: float  # normalized 0..1 of full client height
    x0: float
    y0: float
    x1: float
    y1: float


def _redeem_buttons(boxes: list[OcrBox], chinese: bool):
    """Read each multiplier independently, without inferring it from button order."""
    claims: dict[int, list[tuple[float, float]]] = {}
    give_up = []
    for b in boxes:
        if b.cy < .48 or (chinese and b.score < .80):
            continue
        label = _norm(b.text).strip(" .")
        if match := CLAIM_RE.fullmatch(label):
            claims.setdefault(int(match[1]), []).append((b.cx, b.cy))
        elif label.replace(" ", "") == "giveup":
            give_up.append((b.cx, b.cy))
    return ({n: hits[0] for n, hits in claims.items() if len(hits) == 1},
            give_up[0] if len(give_up) == 1 else None)


def is_clerk_label(b: OcrBox) -> bool:
    if b.score < .76 or not 0 <= b.cy < .45 or (b.cx < .24 and .08 <= b.cy < .31):
        return False
    label = zh.canonical(b.text)
    return (label == "supplies shop" or zh.door(b.text) == "shop" or
            difflib.SequenceMatcher(None, zh.compact(label), "suppliesshop").ratio() >= .82)


@dataclass
class DoorTarget:
    kind: str       # 'boss' | 'battle' | 'elite' | 'shop' | 'event'
    nx: float       # normalized x (0..1)
    ny: float       # normalized y (0..1)
    score: float
    size_px: int    # matched icon size in 720p space


@dataclass
class BeaconTarget:
    nx: float
    ny: float
    height_720: int
    kind: str       # hourglass, event, reward or checkout marker


@dataclass
class ShopCard:
    name: str        # OCR name, or "#price@x,y" when none was read
    price: int
    tier: int        # 4 gold, 3 purple, 2 blue, 1 catalyst or unknown glow
    level: int       # catalyst "Lv. N" (the level buying it gives), 0 if none
    sold_out: bool
    nx: float        # click point (name row)
    ny: float

    @property
    def key(self) -> tuple[int, int, int]:
        return (self.tier, self.price, self.level)

    @property
    def rank(self) -> tuple[bool, int, int, int]:
        """Buy order: "Doubled Chips" first (it raises every later balance), then key."""
        return (DOUBLED_CHIPS in _norm(self.name), *self.key)


@dataclass
class ShopScan:
    balance: int | None                    # Hospitality Vouchers, top right
    cards: list[ShopCard]
    selected_price: int | None = None      # right pane's cost pill; None when it reads "Sold Out" or "Not enough ..."
    buy_pos: tuple[float, float] | None = None  # "Purchase" (Store) or "Confirm" (Catalyst Shop)
    buy_enabled: bool = False              # the game greys the button out when it will not sell (bCanBuy)


def pick_card(cards: list[ShopCard], balance: int | None, skip: set[str] | tuple = ()) -> ShopCard | None:
    """Card to buy next: "Doubled Chips", then highest quality, then the dearer one, then the higher catalyst level."""
    if balance is None:
        return None
    return max((c for c in cards if not c.sold_out and c.price <= balance and c.name not in skip),
               key=lambda c: c.rank, default=None)


@dataclass
class RewardCard:
    slot: int        # 1..3, the key that picks it
    tier: int        # TIER_NAMES
    level: int       # catalyst "Lv. N", 0 if none


def best_reward(cards: list[RewardCard]) -> RewardCard | None:
    """Best quality, then the higher level; a tie keeps the leftmost (key 1)."""
    return max(cards, key=lambda c: (c.tier, c.level, -c.slot), default=None)


@dataclass
class HilbertObservation:
    state: str
    # States:
    #   menus: 'shop' | 'settlement' | 'entrance' | 'tally_confirm' | 'pause_menu' | 'card_select' |
    #          'dismiss' | 'event' | 'unknown'
    #   world: 'battle' | 'start_prompt' | 'select_door' | 'approach_hourglass' | 'find_target' | 'unknown'
    detail: str = ""
    confirm_pos: tuple[float, float] | None = None
    click_pos: tuple[float, float] | None = None
    door: DoorTarget | None = None
    beacon: BeaconTarget | None = None
    interact_label: str = ""
    menu: bool = False      # classified from a cursor-visible (menu) frame
    ocr: str = ""           # compact OCR text, for logs
    boxes: list[OcrBox] = field(default_factory=list)
    shop: ShopScan | None = None
    progress: str = ""      # exploration HUD "N/M"
    prompt_index: int = 0   # row of interact_label in the F-prompt stack (0 = top, selected when the stack opens)
    prompt_count: int = 0
    cards: list[RewardCard] = field(default_factory=list)
    objective: str = ""     # room objective read: 'door' (room done, pick a door), 'target' (interact first), ''
    reward_ready: bool = False  # the close hint is visible after the reward animation
    wait_for_read: bool = False  # do not dismiss an ambiguous choice or reward menu
    final_room: bool = False      # the last room's objective (Check Out, Check-In Incentives)
    confirm_enabled: bool = False  # card pick: Confirm lit (a card is selected)
    confirm_visible: bool = False  # card pick: Confirm on screen (read or lit); hidden while the screen closes
    give_up_pos: tuple[float, float] | None = None   # Check-In Incentives popup buttons
    claim_1x_pos: tuple[float, float] | None = None
    claim_2x_pos: tuple[float, float] | None = None

    @property
    def has_redeem_controls(self) -> bool:
        return bool(self.give_up_pos or self.claim_1x_pos or self.claim_2x_pos)


def _crop_icon(rgba: np.ndarray, alpha_thresh: int = 100) -> tuple[np.ndarray, np.ndarray]:
    alpha = rgba[:, :, 3]
    ys, xs = np.where(alpha >= alpha_thresh)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    crop = rgba[y0:y1, x0:x1]
    a = crop[:, :, 3:4].astype(np.float32) / 255.0
    bg = np.array([28.0, 26.0, 30.0], dtype=np.float32)
    bgr = (crop[:, :, :3].astype(np.float32) * a + bg * (1.0 - a)).astype(np.uint8)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return gray, bgr


class HilbertVision:
    """Bilingual vision engine for Hilbert's Hotel."""

    def __init__(self, assets_dir: Path = ASSETS_DIR, use_ocr: bool = True) -> None:
        self.assets_dir = Path(assets_dir)
        self._ocr = None
        self._use_ocr = use_ocr
        self._door_bank: list[tuple[str, int, np.ndarray, np.ndarray]] = []
        self._load_doors()
        self._track = None
        self._tracked_progress = ""
        self._sweep = 0
        self._seen_chinese = False
        self._route = None
        self._grid_cache = None

    @staticmethod
    def _part(frame, region):
        h, w = frame.shape[:2]
        x0, y0, x1, y1 = region
        return frame[round(y0 * h):round(y1 * h), round(x0 * w):round(x1 * w)]

    def _lines(self, frame, regions):
        """Read known single-line fields as one batch, without running the text detector."""
        engine = self._get_ocr()
        if engine is None:
            return []
        images = [np.ascontiguousarray(self._part(frame, region)) for region in regions]
        try:
            result = engine.recognize_txt(images)
        except Exception:
            # Empty animated fields and older versions both fall back to the regular reader.
            return []
        if result is None or not result.txts or len(result.txts) != len(regions):
            return []
        return [OcrBox(text.strip(), float(score), (x0 + x1) / 2, (y0 + y1) / 2, x0, y0, x1, y1)
                for text, score, (x0, y0, x1, y1) in zip(result.txts, result.scores, regions)
                if text and score >= .70]

    def battle_count(self, frame):
        """Read the small objective field independently of the exploration progress."""
        for b in self._lines(frame, [(.039, .233, .156, .271)]):
            m = re.fullmatch(r"击败所有敌人[:：]?(\d{1,3})/(\d{1,3})", zh.compact(b.text))
            if m and b.score >= .93:
                done, total = map(int, m.groups())
                if 0 <= done <= total and total > 0:
                    return done, total
        return None

    def boss_health(self, frame):
        """Estimate the filled portion of the white bar, excluding the gold stagger gauge."""
        h, w = frame.shape[:2]
        if abs(w / h - 16 / 9) > .02:
            return None
        labels = self._lines(frame, [(.038, .235, .124, .268), (.038, .233, .156, .271)])
        titles = {"击败雷可司督察", "击败经理&总监"}
        if not any(b.score >= .90 and re.sub('[“”"·]', '', zh.compact(b.text)) in titles
                   for b in labels):
            return None
        strip = self._part(frame, (.3492, .0694, .6508, .0771))
        white = np.median(strip, axis=(0, 2)) > 170
        edge = int(white.sum())
        # Reject an obscured or broken bar, including isolated damage flashes.
        if edge == 0 or np.count_nonzero(~white[:edge]) > len(white) * .025:
            return None
        return max(1, round(100 * edge / len(white)))

    def highlighted_purchase(self, frame):
        """Verify the current interaction row, not the floating shop label or table."""
        if frame is None:
            return False
        for b in self.ocr_region(frame, .532, .404, .732, .650, max_w=490):
            if b.score < .85 or _norm(b.text) != "purchase" or not (.54 < b.cx < .685):
                continue
            # The selected row has two long gold rules. A dim unselected
            # row and a floating label have neither. Test both at native scale.
            band = self._part(frame, (.519, b.cy - .038, .622, b.cy + .038))
            if band.size == 0:
                continue
            blue, green, red = cv2.split(band.astype(np.int16))
            gold = (red > 120) & (green > 100) & (red - blue > 26) & (green - blue > 14) & (red - green < 61)
            rim = max(1, round(.21 * len(gold)))
            if min(gold[:rim].mean(axis=1).max(), gold[-rim:].mean(axis=1).max()) > .43:
                return True
        return False

    def _quick_panel(self, frame):
        # Chinese header starts just after the icon. The next control may be well to its right.
        header = self.ocr_region(frame, .043, .027, .29, .094, max_w=408)
        title = next((_norm(b.text) for b in header if b.score >= .82 and b.cx < .21
                      and _norm(b.text) in CARD_KEYWORDS + SHOP_TITLES), None)
        if title in SHOP_TITLES:
            # Make sure a modal hasn't covered the store before taking the fast path.
            button = self.ocr_region(frame, .775, .874, .959, .961, max_w=320)
            if not any(_norm(b.text) == "purchase" and b.score >= .82 for b in button):
                return None
            scan = self.shop_scan(frame, button=button)
            return HilbertObservation("shop", f"Shop ({len(scan.cards)} cards, vouchers {scan.balance})",
                                      menu=True, ocr=title, boxes=header + button, shop=scan)
        if title not in CARD_KEYWORDS:
            # Only dismiss a reward after BOTH its heading and the finished-animation
            # prompt are readable. Never infer that a blank overlay is clickable.
            if getattr(self, "expect_tip", False):
                fields = self._lines(frame, [(.433, .036, .563, .082), (.445, .803, .56, .848)])
                if (len(fields) == 2 and min(b.score for b in fields) >= .9
                        and _norm(fields[0].text) in DISMISS_TITLES
                        and zh.compact(fields[1].text) in ("点击空白处关闭", "点击任意位置关闭")):
                    return HilbertObservation("dismiss", "Reward tip", menu=True, reward_ready=True,
                                              boxes=fields, click_pos=(.50, .86))
            return None
        fields = [(cx - .045, .373, cx + .045, .409) for cx in CARD_SLOTS_X]
        fields.append((.853, .893, .932, .941))
        values = self._lines(frame, fields)
        confirm = self._find_button(values, ("confirm",), .86)
        if not confirm:
            button = self.ocr_region(frame, .79, .855, .985, .975, max_w=340)
            confirm = self._find_button(button, ("confirm",), .86)
            values += button
        # Missing confirm can mean a popup. Let regular classification check it.
        if not confirm:
            return None
        if "catalyst" in title and sum(bool(LEVEL_RE.search(_norm(b.text))) for b in values) < 3:
            # Some card layouts print Lv. above the emblem instead of beneath it.
            values += self.ocr_region(frame, .178, .228, .822, .431, max_w=1030)
        cards = self.card_scan(frame, values, compact=True)
        return HilbertObservation("card_select", title, menu=True, ocr=title, boxes=header + values,
                                  cards=cards, confirm_pos=confirm, confirm_visible=True,
                                  confirm_enabled=self.confirm_lit(frame))

    @staticmethod
    def _door_img(frame):
        small = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

    def _remember_door(self, frame, hit, boxes):
        label = next((b for b in boxes if b.cx == hit.nx and b.cy == hit.ny), None)
        if label is None:
            return
        img = self._door_img(frame)
        x0, x1 = max(0, round(label.x0 * 1280)), min(1280, round(label.x1 * 1280))
        y0, y1 = max(0, round(label.y0 * 720)), min(720, round(label.y1 * 720))
        word = img[y0:y1, x0:x1]
        if 18 <= x1 - x0 <= 225 and 9 <= y1 - y0 <= 55 and word.std() > 22:
            self._track = (hit.kind, word.copy(), self._door_hud(img), time.monotonic(), hit.nx, hit.ny)

    @staticmethod
    def _door_hud(img):
        # Keep the bright strokes of the room number and objective, ignoring the wall
        # behind the translucent HUD. Require both anchors before reusing a label.
        def strokes(crop):
            return cv2.subtract(crop, cv2.GaussianBlur(crop, (9, 9), 2.1))
        return strokes(img[99:124, 29:87]), strokes(img[193:220, 48:211])

    def _cache_route(self, frame, progress, final):
        self._route = (self._door_hud(self._door_img(frame)), progress, final, time.monotonic(), 0)

    def _route_from_hud(self, frame, redeem):
        """Find a distant goal directly from two high-confidence HUD lines.
        When anything is ambiguous defer to normal OCR and prompt detection.
        """
        if frame.shape[1] < 1600 or abs(frame.shape[1] / frame.shape[0] - 16 / 9) > .02:
            return None
        lines = self._lines(frame, [(.022, .135, .068, .177), (.035, .262, .173, .299)])
        if len(lines) != 2 or lines[0].score < .90 or lines[1].score < .92:
            return None
        progress = zh.compact(lines[0].text)
        text = zh.compact(lines[1].text).lstrip(")")
        if text == "选择一扇门进入下一房间" and re.fullmatch(r"(?:[1-9]|10|11)/12", progress):
            signs = self._distant_doors(frame)
            if signs and getattr(self, "leaving_shop", "") != progress:
                self._cache_route(frame, progress, False)
                return HilbertObservation("select_door", "Distant door", door=signs[0],
                                          progress=progress, objective="door", boxes=lines)
        elif progress == "12/12" and text == "交互后结算本局":
            beacon = self.final_beacon(frame, redeem, fast=True)
            if beacon and beacon.kind == "lobby":
                self._cache_route(frame, progress, True)
                return HilbertObservation("find_target", "Approaching checkout", progress=progress,
                                          objective="target", final_room=True, beacon=beacon, boxes=lines)
        return None

    def _quick_route(self, frame, door_search, redeem):
        """Only navigate on a recently confirmed, still-visible Chinese objective.
        Interaction, spending and entering combat always go through fresh classification.
        """
        if not self._route or getattr(self, "search_shop", False) or getattr(self, "leaving_shop", ""):
            return None
        anchors, progress, final, stamp, steps = self._route
        self._route = None
        if final == door_search or time.monotonic() - stamp > 3.0 or steps >= 4:
            return None
        for old, cur in zip(anchors, self._door_hud(self._door_img(frame))):
            if old.std() < 8 or cv2.matchTemplate(old, cur[5:-5, 5:-5], cv2.TM_CCOEFF_NORMED).max() < .70:
                return None
        if final:
            if getattr(self, "near_checkout", False):
                return None
            marker = self.final_beacon(frame, redeem, fast=True)
            if marker is None and steps >= 2:
                return None
            if marker and marker.kind != "lobby":
                return None
            obs = HilbertObservation("find_target", "Scanning for checkout", progress=progress,
                                     objective="target", final_room=True, beacon=marker)
        else:
            hits = self._distant_doors(frame)
            if not hits and (steps >= 2 or getattr(self, "approaching_door", False)):
                return None
            obs = HilbertObservation("select_door", "Approaching sign" if hits else "Scanning for sign",
                                     objective="door", progress=progress, door=hits[0] if hits else None)
        self._route = (anchors, progress, final, stamp, steps + 1)
        return obs

    def _follow_door(self, frame):
        if self._track is None:
            return None
        kind, word, anchors, start, prior, prev_y = self._track
        self._track = None
        if time.monotonic() - start > 3.0 or getattr(self, "search_shop", False):
            return None
        img = self._door_img(frame)
        for sample, old in zip(self._door_hud(img), anchors):
            # The overlay itself drifts by a couple of pixels during movement.
            if old.std() < 8 or cv2.matchTemplate(old, sample[5:-5, 5:-5], cv2.TM_CCOEFF_NORMED).max() < .72:
                return None
        left = max(0, round(1280 * min(prior, .42)) - 148)
        right = min(1280, round(1280 * max(prior, .5)) + 148)
        top = max(0, round(prev_y * 720) - 142)
        area = img[top:min(720, round(prev_y * 720) + 82), left:right]
        peaks = []
        for scale in (1., 1.10, .93, 1.22, 1.37):
            patch = cv2.resize(word, None, fx=scale, fy=scale)
            h, w = patch.shape
            if h > area.shape[0] or w > area.shape[1]:
                continue
            scores = cv2.matchTemplate(area, patch, cv2.TM_CCOEFF_NORMED)
            _, score, _, (x, y) = cv2.minMaxLoc(scores)
            if score < .81:
                continue
            scores[max(0, y - 10):y + 11, max(0, x - 15):x + 16] = 0
            nx, ny = (left + x + w / 2) / 1280, (top + y + h / 2) / 720
            peaks.append((score, nx, ny, float(scores.max())))
        if not peaks:
            return None
        corr, nx, ny, alternate = max(peaks)
        if alternate > corr - .052 or any(
                score > corr - .052 and (abs(nx - x) > .025 or abs(ny - y) > .035)
                for score, x, y, _ in peaks):
            return None
        self._track = (kind, word, anchors, start, nx, ny)
        return HilbertObservation("select_door", "Tracking door", door=DoorTarget(kind, nx, ny, corr, 0),
                                  objective="door", progress=self._tracked_progress)

    def _get_ocr(self):
        if not self._use_ocr:
            return None
        if self._ocr is None:
            from rapidocr import RapidOCR
            self._ocr = RapidOCR(params={
                "Global.use_cls": False, "Det.limit_type": "max", "Det.limit_side_len": 1280,
                "EngineConfig.onnxruntime.intra_op_num_threads": 3,
                "EngineConfig.onnxruntime.inter_op_num_threads": 1,
            })
        return self._ocr

    def _load_doors(self) -> None:
        mapping = (
            ("battle", "door_battle.png"),
            ("battle", "door_battle2.png"),
            ("elite", "door_elite.png"),
            ("boss", "door_boss.png"),
            ("shop", "door_shop.png"),
            ("event", "door_event.png"),
        )
        sizes_720 = (20, 24, 28, 34, 42)
        for kind, fname in mapping:
            p = self.assets_dir / fname
            if not p.is_file():
                continue
            rgba = cv2.imread(str(p), cv2.IMREAD_UNCHANGED)
            if rgba is None or rgba.ndim != 3 or rgba.shape[2] != 4:
                continue
            gray, bgr = _crop_icon(rgba)
            for sz in sizes_720:
                tg = cv2.resize(gray, (sz, sz), interpolation=cv2.INTER_AREA)
                tb = cv2.resize(bgr, (sz, sz), interpolation=cv2.INTER_AREA)
                self._door_bank.append((kind, sz, tg, tb))

    def ocr_region(
        self, frame_bgr: np.ndarray, rx0: float, ry0: float, rx1: float, ry1: float, max_w: int = 960,
        *, invert: bool = False,
    ) -> list[OcrBox]:
        ocr = self._get_ocr()
        if ocr is None:
            return []
        h, w = frame_bgr.shape[:2]
        px0, py0 = max(0, int(w * rx0)), max(0, int(h * ry0))
        px1, py1 = min(w, int(w * rx1)), min(h, int(h * ry1))
        if px1 - px0 < 16 or py1 - py0 < 12:
            return []
        crop = frame_bgr[py0:py1, px0:px1]
        scale = 1.0
        if crop.shape[1] > max_w:
            scale = max_w / float(crop.shape[1])
            crop = cv2.resize(
                crop, (max_w, max(12, int(round(crop.shape[0] * scale)))), interpolation=cv2.INTER_AREA
            )
        if invert:
            gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
            crop = cv2.cvtColor(cv2.bitwise_not(gray), cv2.COLOR_GRAY2BGR)
        res = ocr(crop)
        if not res or not getattr(res, "txts", None):
            return []
        out: list[OcrBox] = []
        # Use the exact per-axis resize factors, including rounding of small crops.
        inv_x = (px1 - px0) / crop.shape[1]
        inv_y = (py1 - py0) / crop.shape[0]
        boxes_arr = res.boxes if res.boxes is not None else []
        txts = res.txts or []
        scores = res.scores if res.scores is not None else [1.0] * len(txts)
        for pts, txt, conf in zip(boxes_arr, txts, scores):
            if not txt or float(conf) < 0.55:
                continue
            xs = [float(p[0]) * inv_x + px0 for p in pts]
            ys = [float(p[1]) * inv_y + py0 for p in pts]
            x0, x1 = min(xs) / w, max(xs) / w
            y0, y1 = min(ys) / h, max(ys) / h
            out.append(OcrBox(str(txt).strip(), float(conf), (x0 + x1) * 0.5, (y0 + y1) * 0.5, x0, y0, x1, y1))
        if not self._seen_chinese and any(zh.is_hotel_label(b.text) for b in out):
            self._seen_chinese = True
        return out

    def find_doors(
        self, frame_720: np.ndarray, prefer_safe: bool = True
    ) -> list[DoorTarget]:
        """Locate floating doorway room icons in the upper/mid viewport of a 1280x720 frame."""
        if not self._door_bank:
            return []
        # Door icons float in the upper half of the 3D scene; exclude top bar & bottom HUD.
        y0, y1 = int(NORM_H * 0.08), int(NORM_H * 0.56)
        x0, x1 = int(NORM_W * 0.03), int(NORM_W * 0.97)
        roi_bgr = frame_720[y0:y1, x0:x1]
        roi_gray = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2GRAY)

        raw_hits: list[DoorTarget] = []
        for kind, sz, tg, tb in self._door_bank:
            if sz >= roi_gray.shape[0] or sz >= roi_gray.shape[1]:
                continue
            res = cv2.matchTemplate(roi_gray, tg, cv2.TM_CCOEFF_NORMED)
            _, gmax, _, (u, v) = cv2.minMaxLoc(res)
            if gmax < 0.66:
                continue
            patch = roi_bgr[v : v + sz, u : u + sz]
            if patch.shape != tb.shape or patch.std() < 18.0:
                continue
            cscore = float(cv2.matchTemplate(patch, tb, cv2.TM_CCOEFF_NORMED)[0, 0])
            if cscore < 0.66:
                continue
            # Color-verify red (battle/boss) vs blue (shop/event) to reject warm wall lamps
            mean_b, _, mean_r = patch.mean(axis=(0, 1))
            if kind in ("battle", "boss") and mean_r - mean_b < 8.0:
                continue
            if kind in ("shop", "event") and mean_b - mean_r < 6.0:
                continue
            cx = (x0 + u + sz * 0.5) / NORM_W
            cy = (y0 + v + sz * 0.5) / NORM_H
            raw_hits.append(DoorTarget(kind, cx, cy, cscore, sz))

        # Deduplicate overlapping detections (keep highest score within 4% screen width)
        raw_hits.sort(key=lambda d: d.score, reverse=True)
        dedup: list[DoorTarget] = []
        for h in raw_hits:
            if any(abs(h.nx - e.nx) < 0.04 and abs(h.ny - e.ny) < 0.06 for e in dedup):
                continue
            dedup.append(h)

        prio = DOOR_PRIORITY_SAFE if prefer_safe else DOOR_PRIORITY_ALL
        dedup.sort(key=lambda d: (prio.index(d.kind) if d.kind in prio else 9, -d.score))
        return dedup

    def _continuity(self, doors):
        # The moving camera recentres the selected marker. A similar marker at the
        # other end of the wall must not win on a tiny OCR score difference.
        preferred = getattr(self, "preferred_sign", None)
        if not preferred or not doors or doors[0].kind == "boss":
            return doors
        stable = [d for d in doors if d.kind == preferred and abs(d.nx - .43) < .16]
        if stable:
            target = min(stable, key=lambda d: abs(d.nx - .43) - .11 * d.score)
            return [target] + [d for d in doors if d is not target]
        # A fresh full read is better than committing to a different, distant sign.
        return [] if abs(doors[0].nx - .43) > .235 else doors

    def _distant_doors(self, frame, *, shop_only=False):
        """Collect small shop and battle signs that disappear in a panoramic text pass."""
        if not hasattr(self, "_small_signs"):
            self._small_signs = []
            for name in ("h-hard", "h-fight", "h-shop", "h-boss"):
                path = TEMPLATE_DIR / (name + ".png")
                if path.is_file():
                    patch = cv2.imread(str(path))
                    if patch is not None:
                        for size in (.76, .88, 1., 1.15, 1.32, 1.55, 1.85):
                            kernel = cv2.resize(patch, None, fx=size * .5, fy=size * .5, interpolation=cv2.INTER_AREA)
                            kind = {"h-shop": "shop", "h-boss": "boss"}.get(name, "battle")
                            self._small_signs.append((kind, kernel, cv2.cvtColor(kernel, cv2.COLOR_BGR2GRAY)))
        if not self._small_signs:
            return []
        img = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
        area = img[105:350, :]
        candidates = []
        gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY)
        for kind, kernel, mono in self._small_signs:
            if shop_only and kind != "shop":
                continue
            _, rough, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, mono, cv2.TM_CCOEFF_NORMED))
            if rough < .72:
                continue
            tile = area[y:y + mono.shape[0], x:x + mono.shape[1]]
            confidence = float(cv2.matchTemplate(tile, kernel, cv2.TM_CCOEFF_NORMED)[0, 0])
            if confidence > .80:
                nx, ny = (x + kernel.shape[1] * .5) / 1280, (105 + y + kernel.shape[0] * .5) / 720
                cx, base = round(nx * 1280), 105 + y + kernel.shape[0]
                caption = img[base:base + 2 * kernel.shape[0], max(0, cx - 21):cx + 22]
                if not (nx < .088 and ny < .317) and (caption.min(axis=2) > 130).sum() >= 6:
                    candidates.append(DoorTarget(kind, nx, ny + kernel.shape[0] * 1.05 / 720, confidence, kernel.shape[0]))
        if shop_only:
            return sorted(candidates, key=lambda t: -t.score)
        return self._continuity(sorted(candidates, key=lambda t: (DOOR_PRIORITY_SAFE.index(t.kind), -t.score)))

    def _top_clerk(self, frame):
        # Extend clipped letters above the viewport for OCR, then undo the padding.
        strip = cv2.resize(frame[:round(frame.shape[0] * .12)], (NORM_W, 86), interpolation=cv2.INTER_AREA)
        padded = cv2.copyMakeBorder(strip, 16, 0, 0, 0, cv2.BORDER_REPLICATE)
        for left, right in ((0., .6), (.4, 1.)):
            for b in self.ocr_region(padded, left, 0, right, 1):
                y0 = max(0., b.y0 * len(padded) - 16) / NORM_H
                y1 = (b.y1 * len(padded) - 16) / NORM_H
                hit = OcrBox(b.text, b.score, b.cx, (y0 + y1) / 2, b.x0, y0, b.x1, y1)
                if y1 > 0 and hit.cy < .08 and is_clerk_label(hit):
                    return hit
        return None

    def find_door_labels(self, frame_bgr: np.ndarray, prefer_safe: bool = True) -> tuple[list[DoorTarget], list[OcrBox]]:
        """Room doors by their floating room label ("Combat", "Supplies Shop"...), best first, plus the OCR boxes
        (each text once; the left tile also reads the left HUD, so a cleared room needs no other OCR).

        A box cut by a tile's inner edge is dropped, the other tile has it whole: the hourglass's "Start Battle" read
        as "t Battle" was taken for a battle door (18:56)."""
        boxes: list[OcrBox] = []
        # Keep the original English tiles until Chinese text has been observed.
        self._sweep += 1
        detail = not self._seen_chinese or self._sweep % 3 == 0
        width = (850 if detail else 1200) if self._seen_chinese else 736
        for tx0, tx1 in (DOOR_TILES if detail else ((0., 1.),)):
            for b in self.ocr_region(frame_bgr, tx0, DOOR_Y0, tx1, DOOR_Y1, max_w=width):
                cut = (tx0 > 0 and b.x0 < tx0 + 0.005) or (tx1 < 1 and b.x1 > tx1 - 0.005)
                if not cut and not any(abs(b.cx - k.cx) < 0.03 and abs(b.cy - k.cy) < 0.015 for k in boxes):
                    boxes.append(b)
        hits: list[DoorTarget] = []
        for b in boxes:
            if b.cx < 0.24 and b.cy < 0.31 and not (b.cx > .12 and zh.door(b.text) and b.score >= .9):  # left HUD; a door label below it (x 0.05, y 0.33) counts
                continue
            kind = _door_kind(b.text)
            if kind and (b.score >= .68 or not zh.has_han(b.text)):
                hits.append(DoorTarget(kind, b.cx, b.cy, b.score, 0))
        prio = DOOR_PRIORITY_SAFE if prefer_safe else DOOR_PRIORITY_ALL
        # Among equally reliable readings prefer the door on our walking line.
        hits.sort(key=lambda d: (prio.index(d.kind), -int(d.score * 10), abs(d.nx - .44), -d.score))
        return self._continuity(hits), boxes

    def _final_sign(self, small, redeem):
        """Match exit and gift pictograms with a luminous caption. Blue walls alone
        cannot be navigation targets. A fresh F row is still required for any action."""
        if not hasattr(self, "_final_templates"):
            self._final_templates = {}
            for kind in ("gift", "exit"):
                path = TEMPLATE_DIR / ("h-" + kind + ".png")
                if not path.is_file():
                    continue
                ref = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if ref is not None:
                    self._final_templates[kind] = [
                        cv2.resize(ref, (round(ref.shape[1] * h / ref.shape[0]), h), interpolation=cv2.INTER_AREA)
                        for h in (8, 9, 10, 12, 14, 16, 18, 20, 22, 24, 27, 30, 34, 38, 44, 50, 56)]
        gray = cv2.cvtColor(small[:468], cv2.COLOR_BGR2GRAY)
        for kind in (("gift", "exit") if redeem else ("exit",)):
            best = None
            for t in self._final_templates.get(kind, ()):
                _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray[:375], t, cv2.TM_CCOEFF_NORMED))
                h, w = t.shape
                if score < (.82 if h < 10 else .803) or (best and score <= best[0]):
                    continue
                cx = x + w // 2
                caption = gray[y + h:y + 2 * h + 4, max(0, cx - 2 * h):cx + 2 * h]
                if y < 6 or (caption > 152).sum() < max(10, h * h * .09):
                    continue
                best = score, cx, y, h
            if best:
                _, cx, y, h = best
                if kind == "gift":
                    if h < 24:
                        return BeaconTarget(cx / 1280, y / 720, round(3.65 * h), "lobby")
                    return BeaconTarget(cx / 1280, y / 720, round(1.38 * h), "reward")
                if redeem and h >= 33:
                    continue
                if h < 28 or redeem:
                    return BeaconTarget(min(.965, (cx + (5.15 * h if redeem else 0)) / 1280),
                                        y / 720, round(3.65 * h), "lobby")
                return BeaconTarget(cx / 1280, y / 720, round(3.8 * h), "exit")
        return None

    def final_beacon(self, frame, redeem, fast=False):
        """In the last room a low blue chest and a tall blue exit have separate nameplates.
        Use the floating labels ONLY for steering. Interaction still needs a fresh F row.
        """
        small = cv2.resize(frame, (1280, 720), interpolation=cv2.INTER_AREA)
        sign = self._final_sign(small, redeem)
        if sign or fast:
            return sign
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (102, 30, 94), (132, 210, 255))
        mask[:65] = 0
        mask[555:] = 0
        mask[:, :65] = 0
        mask[:, 1215:] = 0
        merged = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        _, _, stats, _ = cv2.connectedComponentsWithStats(merged, connectivity=8)
        candidates = []
        for x, y, width, height, area in stats[1:]:
            if area < 160 or width < 18 or height < 10 or width > 295 or height > 450:
                continue
            nx = (x + width * .5) / 1280
            ratio = width / height
            if not (.09 < nx < .94) or not ((1.15 < ratio < 4.8) if redeem else (.26 < ratio < .93)):
                continue
            if area < .32 * width * height:
                continue
            candidates.append((int(area), nx, y / 720, height))
        for area, nx, ny, height in sorted(candidates, reverse=True)[:3]:
            # Nameplate immediately above the hologram. The left HUD also mentions rewards.
            boxes = self.ocr_region(frame, max(0, nx - .107), max(0, ny - min(.35, .14 + height / 720 * .90)), min(1, nx + .107), min(.79, ny + .045), max_w=540)
            for b in boxes:
                if abs(b.cx - nx) > .054 or b.cy > ny + .02:
                    continue
                key = zh.compact(b.text)
                if redeem and ("住宿" in key or "incentives" in _norm(b.text)):
                    return BeaconTarget(nx, ny, height, "reward")
                if not redeem and ("退房" in key or "check out" in _norm(b.text)):
                    return BeaconTarget(nx, ny, height, "exit")
        # Distant holograms can be washed out or outranked by blue scenery.
        for x0, x1 in ((.02, .54), (.46, .98)):
            for b in self.ocr_region(frame, x0, 0., x1, .54, max_w=900):
                if b.score < .72 or (b.cx < .28 and b.cy < .36):
                    continue
                height = b.y1 - b.y0
                if redeem:
                    if "incentives" in _norm(b.text) or "住宿激励" in zh.compact(b.text):
                        return BeaconTarget(b.cx, b.cy, round(height * 1800), "reward")
                elif "check out" in _norm(b.text) or "退房" in zh.compact(b.text):
                    return BeaconTarget(b.cx, b.cy, round(height * 2600), "lobby" if height < .032 else "exit")
        return None

    def _crimson_glass(self, frame):
        """A large red hourglass can extend past the top of the screen's label area."""
        if not hasattr(self, "_glass_bank"):
            self._glass_bank = []
            path = TEMPLATE_DIR / "h-glass.png"
            if path.is_file():
                sample = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
                if sample is not None:
                    for h in (80, 90, 100, 112, 126, 140, 152, 168, 188, 210, 235):
                        self._glass_bank.append(cv2.resize(sample, (round(h * .585), h), interpolation=cv2.INTER_AREA))
        small = cv2.resize(frame, (640, 360), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        best = None
        for needle in self._glass_bank:
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(gray, needle, cv2.TM_CCOEFF_NORMED))
            if score < .61 or (best and score <= best[0]):
                continue
            h, w = needle.shape
            b, g, r = cv2.split(small[y:y + h, x:x + w].astype(np.int16))
            pink = ((r >= 165) & (r - b > 32) & (b > 85) & (b >= g - 4) & (r - g >= 45))
            if min(pink[:h // 2].mean(), pink[h // 2:].mean()) > .12:
                best = score, BeaconTarget((x + w / 2) / 640, (y + h / 2) / 360, h * 2, "crimson")
        return best[1] if best else None

    def find_hourglass_beacon(self, frame_720: np.ndarray) -> BeaconTarget | None:
        """Locate the glowing blue or crimson combat-start hourglass in the center 3D room."""
        y0, y1 = int(NORM_H * 0.14), int(NORM_H * 0.78)
        x0, x1 = int(NORM_W * 0.08), int(NORM_W * 0.92)
        roi = frame_720[y0:y1, x0:x1]
        b = roi[:, :, 0].astype(np.int16)
        g = roi[:, :, 1].astype(np.int16)
        r = roi[:, :, 2].astype(np.int16)

        blue_glow = ((b >= 175) & (g >= 125) & (b - r >= 22)).astype(np.uint8) * 255
        red_glow = ((r >= 185) & (g <= 145) & (r - b >= 45)).astype(np.uint8) * 255

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
        best: tuple[float, BeaconTarget] | None = None

        for kind, mask in (("blue", blue_glow), ("red", red_glow)):
            closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
            n_labels, _, stats, centroids = cv2.connectedComponentsWithStats(closed, connectivity=8)
            for i in range(1, n_labels):
                bw = int(stats[i, cv2.CC_STAT_WIDTH])
                bh = int(stats[i, cv2.CC_STAT_HEIGHT])
                area = int(stats[i, cv2.CC_STAT_AREA])
                # Hourglass is taller than wide (or compact luminous pillar), not a flat floor strip
                if bh < 22 or bh > 260 or bw < 10 or bw > 140 or area < 160:
                    continue
                aspect = bh / max(1.0, float(bw))
                if aspect < 0.9 or aspect > 6.5:
                    continue
                cx = (x0 + float(centroids[i][0])) / NORM_W
                cy = (y0 + float(centroids[i][1])) / NORM_H
                if cx < .22 and cy > .58:  # party portraits
                    continue
                # Prefer beacons nearer horizontal center and larger vertical prominence
                rank = area * (1.2 - abs(cx - 0.5))
                if best is None or rank > best[0]:
                    best = (rank, BeaconTarget(cx, cy, bh, kind))
        return best[1] if best else None

    def shop_scan(self, frame_bgr: np.ndarray, button=None) -> ShopScan:
        """Voucher balance, the visible item cards (price, quality, Sold Out), and the buy button's state."""
        h, w = frame_bgr.shape[:2]
        # Cache only a visually unchanged list. Balance, current price and button stay live.
        grid_img = self._part(frame_bgr, (.01, .10, .68, .956))
        thumb = cv2.resize(cv2.cvtColor(grid_img, cv2.COLOR_BGR2GRAY), (388, 260), interpolation=cv2.INTER_AREA)
        cached = self._grid_cache
        raw = None
        if cached and time.monotonic() - cached[0] < 4.0:
            delta = cv2.absdiff(thumb, cached[1])
            if delta.mean() < 1.3 and np.count_nonzero(delta > 38) < 145:
                raw = cached[2]
        if raw is None:
            raw = self.ocr_region(frame_bgr, .005, .083, .695, .975, max_w=931) if self._seen_chinese else []
            # Keep small or unusual price labels readable if the single pass missed them.
            if not any(PRICE_RE.fullmatch(b.text.strip()) for b in raw):
                width = 880 if self._seen_chinese else 736
                raw = (self.ocr_region(frame_bgr, 0, .08, .37, .98, max_w=width)
                       + self.ocr_region(frame_bgr, .33, .08, .72, .98, max_w=width))
            self._grid_cache = time.monotonic(), thumb, raw
        grid: list[OcrBox] = []
        for b in sorted(raw, key=lambda b: -len(b.text)):
            if not any(abs(b.cx - k.cx) < 0.02 and abs(b.cy - k.cy) < 0.012 for k in grid):
                grid.append(b)
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        cards: list[ShopCard] = []
        for p in sorted(grid, key=lambda b: (round(b.cy, 2), b.cx)):
            m = PRICE_RE.fullmatch(p.text.strip())
            if not m or p.cx > 0.70:
                continue
            col = sorted((b for b in grid if b is not p and abs(b.cx - p.cx) < 0.03), key=lambda b: b.cy)
            name = " ".join(b.text for b in col if p.cy - 0.07 < b.cy < p.cy - 0.015)
            sold = any("sold" in _norm(b.text) for b in col if p.cy - 0.16 < b.cy < p.cy - 0.05)
            lv = next((int(x.group(1)) for b in col if p.cy - 0.21 < b.cy < p.cy - 0.14
                       and (x := LEVEL_RE.search(_norm(b.text)))), 0)
            band = hsv[int((p.cy - 0.075) * h):int((p.cy - 0.035) * h),
                       max(0, int((p.cx - 0.03) * w)):int((p.cx + 0.03) * w)].reshape(-1, 3)
            lit = band[(band[:, 1] > 60) & (band[:, 2] > 60)]
            hue = float(np.median(lit[:, 0])) if len(lit) > 0.3 * max(1, len(band)) else -1.0
            tier = _hue_tier(hue)
            price = int(m.group(1))
            ny = p.cy - CARD_CLICK_DY
            cards.append(ShopCard(name or f"#{price}@{p.cx:.2f},{ny:.2f}", price, tier, lv, sold, p.cx, ny))
        top = self.ocr_region(frame_bgr, .843, .019, .927, .094, max_w=216)
        balance = next((int(x.group(1)) for b in top if 0.84 < b.cx < 0.92
                        and (x := re.fullmatch(r"(\d{1,6})\D{0,2}", b.text.strip()))), None)
        right = (self.ocr_region(frame_bgr, .76, .79, .966, .879, max_w=320) + button
                 if button else self.ocr_region(frame_bgr, .70, .74, 1., .98, max_w=484))
        sel = next((int(x.group(1)) for b in right if b.cy < 0.885 and (x := PRICE_RE.fullmatch(b.text.strip()))), None)
        buy = next(((b.cx, b.cy) for b in right if b.cy >= 0.86 and _norm(b.text).strip(" .") in ("purchase", "confirm")),
                   None)
        enabled = False
        if buy:  # enabled: light gold (V ~226); disabled: dark outline (V ~39)
            patch = hsv[int((buy[1] - 0.02) * h):int((buy[1] + 0.02) * h), int((buy[0] - 0.05) * w):int((buy[0] + 0.05) * w), 2]
            enabled = patch.size > 0 and float(patch.mean()) > 120
        return ShopScan(balance, cards, sel, buy, enabled)

    def card_scan(self, frame_bgr: np.ndarray, seen: list[OcrBox] = (), compact=False) -> list[RewardCard]:
        """Quality and catalyst level of the three reward cards (keys 1/2/3, left to right).

        Quality: the most common quality hue among bright, saturated pixels of the card (same glow hues as the Store).
        shortcut: assumes three cards; two would be centred at x 0.40 / 0.60 (the box re-centres), and the runner
        falls back to key 1 when a pick does not take. Upgrade once a real 2-card frame is captured."""
        h, w = frame_bgr.shape[:2]
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        boxes = list(seen)
        if not compact and sum(bool(LEVEL_RE.search(_norm(b.text))) for b in boxes) < 3:
            boxes += self.ocr_region(frame_bgr, .15, .276, .85, .448, max_w=1152)
        out: list[RewardCard] = []
        for slot, cx in enumerate(CARD_SLOTS_X, 1):
            px = hsv[int(CARD_Y0 * h):int(CARD_Y1 * h), int((cx - CARD_HALF_W) * w):int((cx + CARD_HALF_W) * w)].reshape(-1, 3)
            lit = px[(px[:, 1] > 90) & (px[:, 2] > 110)]
            hue = lit[:, 0]
            counts = {tier: int(np.count_nonzero((hue >= lo) & (hue < hi)))
                      for tier, lo, hi in ((4, 10, 35), (3, 122, 165), (2, 90, 122))}
            tier = max(counts, key=counts.get)
            tier = tier if counts[tier] >= 0.015 * max(1, len(px)) else 1
            # "Lv. 1 > Lv. 2" (an upgrade): the level after the pick, the larger one.
            level = max((int(n) for b in boxes if abs(b.cx - cx) < CARD_HALF_W + 0.02
                         for n in LEVEL_RE.findall(_norm(b.text))), default=0)
            out.append(RewardCard(slot, tier, level))
        return out

    @staticmethod
    def _find_button(boxes: list[OcrBox], words: tuple[str, ...], min_y: float = 0.45) -> tuple[float, float] | None:
        """Exact button label in the lower part of the screen; never a forbidden button (Purchase, Try Again...).
        A key hint in front counts ("FConfirm", live 230957 snapshot)."""
        cands = [b for b in boxes if b.cy >= min_y and not any(f in _norm(b.text) for f in FORBIDDEN_BUTTONS)]
        for w in words:
            for b in cands:
                t = _norm(b.text).strip(" .")
                if t == w or (t[:1] == "f" and t[1:].strip() == w):
                    return (b.cx, b.cy)
        return None

    @staticmethod
    def confirm_lit(frame_bgr: np.ndarray) -> bool:
        """The card pick's Confirm pill is lit (enabled), from its brightness."""
        h, w = frame_bgr.shape[:2]
        x0, y0, x1, y1 = CARD_CONFIRM_BOX
        patch = frame_bgr[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        return patch.size > 0 and float(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)[:, :, 2].mean()) > CONFIRM_LIT_V

    def classify(
        self, frame_bgr: np.ndarray, *, cursor_visible: bool = False, prefer_safe_doors: bool = True,
        shop_prompt: bool = False, door_search: bool = False, redeem: bool = False,
    ) -> HilbertObservation:
        """Classify a full Silver Palace client frame into the active Hilbert's Hotel state.

        cursor_visible: try the menus first (also the unfocused game, whose frame alone has to tell menus from the
        world: GetCursorInfo then describes the user's other app).
        shop_prompt: the shop clerk's F prompt "Purchase" counts as a start prompt (the runner turns it off once the
        room's shop is done).
        door_search: the room is cleared (the runner saw "Select a room door to enter."): read only the door tiles
        (they cover the left HUD too) and the F prompts, and never run the hourglass finder.
        redeem: the runner wants the last room's Check-In Incentives: its F prompt comes first and "Check Out" is not
        taken meanwhile. Off: the Check-In Incentives prompt is never taken."""
        if door_search and not cursor_visible:
            tracked = self._follow_door(frame_bgr)
            if tracked:
                return tracked
        else:
            self._track = None
        if cursor_visible or getattr(self, "fighting", False):
            self._route = None
        elif self._route:
            quick = self._quick_route(frame_bgr, door_search, redeem)
            if quick:
                return quick
        if (not cursor_visible and not getattr(self, "fighting", False)
                and not getattr(self, "search_shop", False) and not getattr(self, "near_checkout", False)
                and not door_search):
            early = self._route_from_hud(frame_bgr, redeem)
            if early:
                return early
        if cursor_visible or (not door_search and not getattr(self, "fighting", False)):
            panel = self._quick_panel(frame_bgr)
            if panel:
                return panel
        if cursor_visible:
            obs = self._classify_menu(frame_bgr)
            # The cursor also shows in the world after focus comes back to the game: the room objective decides.
            # Its own crop, as the whole frame gets too small for that line (real close-up frame). "shop" too: the
            # clerk's "Purchase" prompt is a shop keyword.
            may_be_world = obs.state in ("unknown", "event", "shop", "entrance") or (
                obs.state == "redeem_popup" and not obs.has_redeem_controls)
            if obs.wait_for_read or not may_be_world:
                return obs
            if not is_inworld_hud(self.ocr_region(frame_bgr, 0.0, 0.10, 0.32, 0.40)):
                return obs
            world = self._classify_world(frame_bgr, prefer_safe_doors, shop_prompt, door_search, redeem)
            world.detail += " [cursor shown in world]"
            return world
        return self._classify_world(frame_bgr, prefer_safe_doors, shop_prompt, door_search, redeem)

    def _classify_menu(self, frame_bgr: np.ndarray) -> HilbertObservation:
        # Whole frame: the screen titles sit in the top-left corner ("Store", "Catalyst Shop", "Select Catalysts").
        boxes = self.ocr_region(frame_bgr, 0.0, 0.0, 1.0, 1.0, max_w=1280)
        # A 1440p frame downsampled as one image can lose the short title.
        # Read only the header at native scale when the overview did not recognize it.
        if frame_bgr.shape[1] >= 1920 and not any(
                b.cy < .17 and (_norm(b.text) in CARD_KEYWORDS + SHOP_TITLES + DISMISS_TITLES)
                for b in boxes):
            for extra in self.ocr_region(frame_bgr, 0, 0, .44, .155, max_w=1200):
                if zh.has_han(extra.text) and _norm(extra.text) in CARD_KEYWORDS + SHOP_TITLES + DISMISS_TITLES + SETTLE_TITLES + SHOP_KEYWORDS:
                    boxes.append(extra)
        texts = [_norm(b.text).strip(" .") for b in boxes]
        joined = " | ".join(texts)

        def has(words: tuple[str, ...]) -> bool:
            return any(w in joined for w in words)

        def obs(state: str, detail: str, **kw) -> HilbertObservation:
            return HilbertObservation(state, detail, menu=True, ocr=joined[:160], boxes=boxes, **kw)

        # The translucent in-room pause overlay also shows Progress and floating chest/shop labels.
        save = "save progress" in texts
        exit_or_unstuck = "exit battle" in texts or "unstuck" in texts
        if ((save and exit_or_unstuck)
                or ("paused" in texts and "continue" in texts and (save or exit_or_unstuck))):
            return obs("pause_menu", "Pause menu (closing)")

        chinese = any(zh.has_han(b.text) for b in boxes)
        cn_text = " ".join(zh.compact(b.text) for b in boxes)
        if chinese and re.search(r"精力补充|补充精力|精力不足|兑换次数|兑换精力|恢复精力", cn_text.replace(" ", "")):
            return obs("stamina_topup", "Closing the Vitality top-up")
        if (chinese and "已获得" in cn_text and "点击空白区域关闭" in cn_text
                and not any(t in SETTLE_TITLES for t in texts)):
            return obs("dismiss", "Reward tip", reward_ready=True, click_pos=(.50, .918))
        if chinese and ("extend stay" in texts or "check in" in texts or
                        ("希尔伯特旅馆" in cn_text and "规则说明" in cn_text and not has(CARD_KEYWORDS))):
            return obs("entrance", "Check in or extend your stay manually", wait_for_read=True)
        if chinese and "是否结算" in cn_text:
            return obs("tally_confirm", "Cancelling early check-out")
        if chinese and ("leave for now" in texts or "end and tally" in texts):
            return obs("pause_menu", "Closing the pause menu")
        # The Vitality top-up spends items: recognised first, so it is only ever closed.
        if any(k in joined for k in STAMINA_KEYWORDS) and not has(EVENT_KEYWORDS) and not any(t in SHOP_TITLES for t in texts):
            return obs("stamina_topup", "Vitality top-up (closing, never confirmed)")
        # The chest nameplate, "Use Vitality" objective and "Claim Rewards" F prompt can all be visible in 3D.
        cn_reward = "住宿激励" in cn_text
        if ((cn_reward or "incentives" in joined) and not has(("finish & check out", "extend stay"))
                and not is_inworld_hud(boxes)):
            claims, give_up = _redeem_buttons(boxes, cn_reward)
            if claims or give_up or has(("weekly free rewards", "use vitality to obtain check-in incentives")):
                if len(claims) < 2:
                    # The overview can lose the dark serif text on the light gold buttons.
                    y0, y1 = (give_up[1] - .08, give_up[1] + .08) if give_up else (.60, .82)
                    for invert in (False, True):
                        row = self.ocr_region(frame_bgr, .18, y0, .86, y1, max_w=1600, invert=invert)
                        extra, cancel = _redeem_buttons(row, cn_reward)
                        boxes.extend(row)
                        give_up = give_up or cancel
                        claims = extra | claims
                        if claims:
                            break
                if cn_reward and not (claims or give_up):
                    return obs("unknown", "Reading reward options", wait_for_read=True)
                free = FREE_RE.search(joined)
                return obs("redeem_popup", f"Check-In Incentives (claims {sorted(claims)}, free {free.group(1) if free else '?'})",
                           give_up_pos=give_up, claim_1x_pos=claims.get(1), claim_2x_pos=claims.get(2))
        if chinese and ("单倍领取" in cn_text or "双倍领取" in cn_text or "消耗精力获得住宿激励" in cn_text):
            return obs("unknown", "Reading Check-In Incentives", wait_for_read=True)
        cues = sum(c in joined for c in SETTLE_CUES)
        settle = (any(t in SETTLE_TITLES for t in texts) and cues >= 1) or cues >= 3
        tip_title = any(t in DISMISS_TITLES for b, t in zip(boxes, texts) if b.cy < 0.15)
        if (has(DISMISS_KEYWORDS) or tip_title) and not settle:
            return obs("dismiss", "Reward tip", click_pos=(0.50, 0.86))
        if (any(t in SHOP_TITLES for t in texts) or has(SHOP_KEYWORDS)) and not (
                chinese and (settle or has(CARD_KEYWORDS))):
            scan = self.shop_scan(frame_bgr)
            return obs("shop", f"Shop ({len(scan.cards)} cards, vouchers {scan.balance})", shop=scan)
        if settle:
            return obs("settlement", "Results screen", confirm_pos=self._find_button(boxes, ("exit",)))
        if has(ENTRANCE_KEYWORDS) and not (chinese and (has(CARD_KEYWORDS) or has(EVENT_KEYWORDS))):
            return obs("entrance", "Hotel lobby panel: Check In / Extend Stay yourself")
        if has(TALLY_KEYWORDS) and not (chinese and has(CARD_KEYWORDS)):
            return obs("tally_confirm", "Tally popup (cancelling)")
        if has(PAUSE_KEYWORDS):
            return obs("pause_menu", "Pause menu (closing)")
        if has(CARD_KEYWORDS):
            cards = self.card_scan(frame_bgr, boxes)
            confirm = self._find_button(boxes, ("confirm",), min_y=0.6)
            lit = self.confirm_lit(frame_bgr)
            return obs("card_select", "Card selection: " + " ".join(
                f"{c.slot}={TIER_NAMES[c.tier]}{f'/Lv{c.level}' if c.level else ''}" for c in cards)
                + (" [Confirm lit]" if lit else " [Confirm off]" if confirm else " [Confirm hidden]"),
                confirm_pos=confirm, cards=cards, confirm_enabled=lit, confirm_visible=lit or confirm is not None)
        if chinese and any(t in cn_text for t in ("催化剂选择", "纪念品选择", "礼宾卡选择", "仿生品选择")):
            return obs("unknown", "Reading card choices", wait_for_read=True)
        if has(EVENT_KEYWORDS) or "progress" in texts:
            # Random Event panel (UMG_WP_AdventurePanel_V2): options in List_Select, a column centred at about
            # (0.78, 0.52); the dialogue (SizeBox 308 px) at the bottom centre, y 0.79..0.94; Btn_Click covers the whole
            # screen and advances the dialogue. Pick the topmost option, else click the dialogue box.
            opts = sorted(
                (b for b, t in zip(boxes, texts)
                 if 0.60 <= b.cx <= 0.97 and 0.22 <= b.cy <= 0.80 and len(t) >= (2 if zh.has_han(b.text) else 4) and any(c.isalpha() for c in t)
                 and t not in ("progress", "continue", "confirm", "cancel", "exit") and not any(f in t for f in FORBIDDEN_BUTTONS)
                 and not re.search(r"精力补充|消耗精力|退房|结算|购买|刷新|兑换|放弃|领取|充值|登记入住", b.text)),
                key=lambda b: b.cy,
            )
            pick = (opts[0].cx, opts[0].cy) if opts else EVENT_DIALOGUE_XY
            return obs("event", f"Random Event ({'option ' + opts[0].text[:30] if opts else 'dialogue'})",
                       click_pos=pick, confirm_pos=self._find_button(boxes, ("continue",)))
        return obs("unknown", f"menu ({joined[:60]})")

    def _classify_world(self, frame_bgr: np.ndarray, prefer_safe_doors: bool, shop_prompt: bool = False,
                        door_search: bool = False, redeem: bool = False) -> HilbertObservation:
        doors: list[DoorTarget] | None = None
        label_boxes: list[OcrBox] = []
        if door_search:
            # Cleared room: battle timers do not start here, and the door tiles read the left HUD as well (5 OCR
            # calls per look-around step made the 19:00 run's search slow).
            doors, label_boxes = self.find_door_labels(frame_bgr, prefer_safe=prefer_safe_doors)
            top_boxes, top_txt = [], ""
            obj_boxes = [b for b in label_boxes if b.cx < 0.32 and 0.10 <= b.cy <= 0.40]
        else:
            top_boxes = self.ocr_region(frame_bgr, .30, 0, .70, .26, max_w=628)
            top_txt = zh.objective(" ".join(b.text for b in top_boxes))
            timer = TIMER_RE.search(top_txt)
            if timer or any(c in top_txt for c in HORDE_CUES):
                return HilbertObservation("battle", f"Timed battle ({timer.group(0) if timer else 'horde'})",
                                          ocr=top_txt[:80], boxes=top_boxes)
            obj_boxes = self.ocr_region(frame_bgr, 0., .10, .32, .40, max_w=580)
        obj_txt = zh.objective(" ".join(b.text for b in obj_boxes))
        obj_txt = re.sub(r"\binteroct\b", "interact", obj_txt)
        obj_txt = re.sub(r"\bbonus challeng\b", "bonus challenge", obj_txt)
        if OBJECTIVE_RE.search(obj_txt):
            return HilbertObservation("battle", f"Combat ({obj_txt[:40]})", ocr=obj_txt[:80], boxes=obj_boxes)

        # Door tiles already include the middle of the screen. Only rescan the interaction
        # panel when the objective changes or we are close to a shop / last-room NPC.
        pm = PROGRESS_RE.search(obj_txt)
        progress = f"{pm.group(1)}/{pm.group(2)}" if pm else ""
        has_door_obj = bool(DOOR_OBJECTIVE_RE.search(obj_txt.replace(" ", "")))
        strict_final = any(c in obj_txt for c in FINISH_CUES if c != "use vitality to receive")
        final = strict_final or ("use vitality to receive" in obj_txt and not has_door_obj)
        # Intermediate elite rooms can also offer a Vitality chest. Only use the setting
        # at the actual end of the stay, never at an optional mid-route chest.
        if pm and int(pm[1]) < int(pm[2]) and not any(t in obj_txt for t in ("结算本局", "额外挑战", "tally the results")):
            final = False
        non_final_target = (any(c in obj_txt for c in ("interact with the target", "interact to heal"))
                            or bool(re.search(r"interact with the", obj_txt)))
        simple_door = door_search and has_door_obj and not final and not non_final_target
        if self._seen_chinese and simple_door and self._sweep % 3 and not getattr(self, "search_shop", False):
            inter_boxes = [b for b in label_boxes if .45 <= b.cx <= .80 and .40 <= b.cy <= .62]
        else:
            inter_boxes = self.ocr_region(frame_bgr, .45, .40, .80, .68, max_w=622)

        # Only merge neighbouring fragments of the same recognized action, never two rows.
        inter_boxes = zh.merge_rows(inter_boxes)
        inter_txt = " ".join(_norm(b.text) for b in inter_boxes)
        boxes = top_boxes + obj_boxes + inter_boxes
        ocr = f"top[{top_txt[:40]}] left[{obj_txt[:90]}] mid[{inter_txt[:40]}]"
        # The F prompts are one vertical list (UMG_BigWorld_InteractingObject_MultiList): rows sorted by action id,
        # the top row is selected whenever the list opens, F runs the selected row, each wheel notch moves one row.
        rows = sorted((b for b in inter_boxes if any(p in _norm(b.text) for p in ALL_PROMPTS)), key=lambda b: b.cy)
        if not final:
            redeem = False
        labels = (REDEEM_PROMPT,) + tuple(p for p in PROMPT_LABELS if p != "check out") if redeem else PROMPT_LABELS
        wanted = labels + (("purchase",) if shop_prompt else ()) + (("restore hp",) if HEAL_OBJECTIVE in obj_txt else ())
        for kw in wanted:
            if kw == "claim rewards" and not redeem and ("消耗精力" in obj_txt or "use vitality" in obj_txt or final):
                continue
            if kw == "purchase":
                hit = next((b for b in rows if .51 < b.cx < .755 and .418 < b.cy < .653
                            and b.score >= .77 and _norm(b.text) == kw), None)
            elif final and kw in ("claim rewards", "incentives", "check out"):
                hit = next((b for b in rows if .515 < b.cx < .746
                            and .437 < b.cy < (.634 if zh.has_han(b.text) else .67)
                            and kw in _norm(b.text)), None)
            else:
                hit = next((b for b in rows if kw in _norm(b.text)), None)
                if hit is None and kw in inter_txt:  # Split OCR label, no reliable stack position.
                    return HilbertObservation("start_prompt", f"Interact: {kw} (row 1/1)", interact_label=kw,
                                              ocr=ocr, boxes=boxes, progress=progress, prompt_count=1, final_room=final)
            if hit is None:
                continue
            # Floating table labels can share the crop. Count only the contiguous list around the hit.
            column = [b for b in rows if .50 < b.cx < .76 and abs(b.cx - hit.cx) < .075]
            if hit not in column:
                column = [hit]
            lo = hi = column.index(hit)
            while lo and column[lo].cy - column[lo - 1].cy <= .14:
                lo -= 1
            while hi + 1 < len(column) and column[hi + 1].cy - column[hi].cy <= .14:
                hi += 1
            stack_rows = column[lo:hi + 1]
            i = stack_rows.index(hit)
            return HilbertObservation("start_prompt", f"Interact: {kw} (row {i + 1}/{len(stack_rows)})", interact_label=kw,
                                      ocr=ocr, boxes=boxes, progress=progress, prompt_index=i, prompt_count=len(stack_rows),
                                      final_room=final)

        # "Interact with the target..." wants the hourglass (the doors stay locked until then); "Select a room door
        # to enter." wants a door and never the hourglass finder, which lights up on the glowing floor and thresholds.
        # A rest room ("Interact to heal.") or the last room ("Interact to finish this run ...") wants its NPC.
        target_mode = final or non_final_target
        npc = HEAL_OBJECTIVE if HEAL_OBJECTIVE in obj_txt else "finish" if final else ""
        door_mode = not target_mode and has_door_obj
        objective = "target" if target_mode else "door" if door_mode else ""
        if not target_mode:
            if doors is None:
                doors, label_boxes = self.find_door_labels(frame_bgr, prefer_safe=prefer_safe_doors)
                doors = doors or self.find_doors(cv2.resize(frame_bgr, (NORM_W, NORM_H), interpolation=cv2.INTER_AREA),
                                                 prefer_safe=prefer_safe_doors)
            if getattr(self, "search_shop", False) and not any(map(is_clerk_label, label_boxes)):
                if clerk := self._top_clerk(frame_bgr):
                    label_boxes.append(clerk)
                elif scales := self._distant_doors(frame_bgr, shop_only=True):
                    doors = [scales[0], *(doors or [])]
            boxes += [b for b in label_boxes if b not in obj_boxes]
            ocr += f" doors[{' | '.join(b.text for b in label_boxes if b not in obj_boxes)[:60]}]"
        # The door tiles run in a door search whatever the objective: the last room's optional bonus door is no next door.
        if door_mode and not doors:
            doors = self._distant_doors(frame_bgr)
        if getattr(self, "leaving_shop", "") and (not progress or self.leaving_shop == progress):
            doors = [d for d in (doors or []) if d.kind != "shop"]
        if not target_mode and (doors or door_mode or door_search):
            if not door_mode and not door_search and not progress and doors and "首领战斗" in top_txt:
                return HilbertObservation("unknown", "Waiting for the battle intro", boxes=boxes)
            if door_mode and progress and "选择" in obj_txt and not getattr(self, "search_shop", False):
                self._cache_route(frame_bgr, progress, False)
            if doors and door_mode:
                self._tracked_progress = progress
                self._remember_door(frame_bgr, doors[0], label_boxes)
            return HilbertObservation("select_door", f"Next door ({doors[0].kind if doors else 'searching'})",
                                      door=doors[0] if doors else None, ocr=ocr, boxes=boxes, progress=progress,
                                      objective=objective)
        if npc:
            if final and progress == "12/12" and "结算" in obj_txt:
                self._cache_route(frame_bgr, progress, True)
            destination = self.final_beacon(frame_bgr, redeem) if final else None
            return HilbertObservation("find_target", "Rest room: find the healer" if npc == HEAL_OBJECTIVE
                                      else "Last room: find the Check-In Incentives" if redeem
                                      else "Last room: find the Check Out NPC", ocr=ocr, boxes=boxes, progress=progress,
                                      objective=objective, final_room=final, beacon=destination)

        # Raw glow also catches party portraits and the player's hair. OCR can clip "battling".
        if target_mode and ("开启战斗" in zh.compact(obj_txt) or re.search(r"start\s+battl", obj_txt)):
            names = ("boss",) if pm and pm[1] == pm[2] else ("elite", "battle", "boss")
            def combat_sign(pool):
                for b in pool:
                    if b.score < .72 or not .018 < b.cy < .50 or (b.cx < .24 and b.cy < .31):
                        continue
                    kind = _door_kind(b.text)
                    if kind in names:
                        return BeaconTarget(b.cx, b.cy, round((b.y1 - b.y0) * 2150), kind)
                return None
            sign = combat_sign(boxes + label_boxes)
            if not sign:
                prop = self._crimson_glass(frame_bgr)
                if prop:
                    return HilbertObservation("approach_hourglass", "Approaching crimson hourglass", beacon=prop,
                                              objective=objective, progress=progress, boxes=boxes, ocr=ocr)
                sign = combat_sign(self.ocr_region(frame_bgr, .012, .012, .988, .49, max_w=1232))
            if sign:
                return HilbertObservation("approach_hourglass", "Approaching combat sign", beacon=sign,
                                          objective=objective, progress=progress, boxes=boxes, ocr=ocr)
            return HilbertObservation("find_target", "Looking for the combat sign", objective=objective,
                                      progress=progress, boxes=boxes, ocr=ocr)
        # The event table is not an hourglass. Match its floating name before looking for glows.
        if target_mode and ("随机事件" in obj_txt or "random event" in obj_txt or "start a rand" in obj_txt):
            labels = self.ocr_region(frame_bgr, .02, 0., .98, .54, max_w=1248)
            marker = next((b for b in labels if b.score >= .68 and not (b.cx < .24 and .18 < b.cy < .34)
                           and difflib.SequenceMatcher(None, _norm(b.text).replace(" ", ""), "randomevent").ratio() >= .80),
                          None)
            if marker:
                event = BeaconTarget(marker.cx, marker.cy, round((marker.y1 - marker.y0) * 3700), "event")
                return HilbertObservation("approach_hourglass", "Approaching event table", beacon=event,
                                          objective=objective, progress=progress, boxes=boxes, ocr=ocr)
            return HilbertObservation("find_target", "Scanning for event table", objective=objective,
                                      progress=progress, boxes=boxes, ocr=ocr)
        beacon = self.find_hourglass_beacon(cv2.resize(frame_bgr, (NORM_W, NORM_H), interpolation=cv2.INTER_AREA))
        if beacon:
            return HilbertObservation("approach_hourglass", "Hourglass beacon visible", beacon=beacon, ocr=ocr, boxes=boxes,
                                      progress=progress, objective=objective)
        return HilbertObservation("unknown", f"idle ({obj_txt[:40]})", ocr=ocr, boxes=boxes, progress=progress,
                                  objective=objective)
