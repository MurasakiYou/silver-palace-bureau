"""Collect free rewards from the Esc menu: Property Stocks and Assistance, then Agenda > City Roaming (which has a
"Claim Stocks" task), then both tabs of Truthfinder's Warrant. Coordinates use a 1600x900 client area."""
import os
from pathlib import Path
import re
import time

import cv2
from automation.gambit.screen import W, H
from automation.tasks.combat import HUD_SCORE

UI_LABELS = {"Agenda", "Characters", "Map", "City Property", "City Roaming", "Claim",
             "Collect All", "Records", "Journal", "Items obtained", "Available", "Limit Reached"}


def norm(s):
    return re.sub("[^a-z0-9]", "", s.lower())


def label(text, wanted):
    # OCR includes the interaction key or vertical strokes at the edge of a label.
    # Never trim a Roman numeral from a difficulty or accept "Claimed" for "Claim".
    value = norm(text)
    return value == wanted or bool(re.fullmatch(r"[il]*f?" + wanted + r"[il]*", value))


def click(s, text, *bounds):
    b = s.find(text, *bounds)
    if b:
        return (text, b.x, b.y)


GIFTS = 285, 357, 429, 501, 573  # y of the 100, 80, 60, 40 and 20 step boxes, all at x 273
JOURNAL, RECORDS = (665, 53), (741, 53)
PAGES = "Property", "Agenda", "Warrant"
REPORT_TITLE = 0, 0, 1600, 340
REPORT_BUTTON = 0, 450, 1600, 900


class Screen:
    def __init__(self, frame, boxes, hud):
        self.boxes = boxes
        self.a = cv2.resize(frame, (W, H), interpolation=cv2.INTER_AREA)
        self.refresh()
        self.kind = self.classify(hud)

    def refresh(self):
        self.text = " | ".join(b.text.lower() for b in self.boxes)
        self.words = "|".join(norm(b.text) for b in self.boxes)

    def supplement(self, boxes):
        # A region read may correct an existing box at the exact same position.
        for b in boxes:
            for i, old in enumerate(self.boxes):
                if abs(b.x-old.x) < 60 and abs(b.y-old.y) < 8 and norm(b.text) == norm(old.text):
                    if b.score > old.score:
                        self.boxes[i] = b
                    break
            else:
                self.boxes.append(b)
        self.refresh()
        self.kind = self.classify(False)

    def find(self, s, x=0, y=0, right=W, bottom=H):
        wanted = norm(s)
        return next((b for b in self.boxes if x <= b.x <= right and y <= b.y <= bottom
                     and (label(b.text, wanted) if s in UI_LABELS else wanted == norm(b.text))), None)

    def city_hints(self):
        hints = {m[1] for b in self.boxes if b.x > 1400 and b.y > 630
                 if (m := re.match("(grab|inspect|summon|mount|jump|dash|walk|run|function|wheel)", norm(b.text)))}
        return len(hints) >= 3


    def classify(self, hud):
        t, f = self.words, self.find
        if "journallevelincreased" in t:
            return "wait"
        if f("Items obtained") or (f("Obtained", 500, 0, 1100, 380) and
                any(f(t, 0, 520, W, H) for t in ("View Item Details B Back", "B Back", "Back"))):
            return "obtained"
        if (f("Confirm") or f("Cancel") or f("Purchase") or
                any(re.fullmatch(r"(?:confirm|cancel|purchase|speedup|abandon|price|cost)\d*", word)
                    for word in t.split("|"))):
            return "dialog"
        if f("Assistance Report", *REPORT_TITLE):
            return "report"
        if "pressanywheretoclose" in t:
            return "obtained"
        if f("Assistant Overview", 0, 0, 450, 110):
            return "overview"
        if f("City Property", 0, 0, 300, 90):
            return "Property"
        if f("Agenda", 0, 0, 250, 90):
            return "Agenda"
        if any(re.match("[il]*truthfinders", norm(b.text)) and b.y < 60 and b.x < 300 for b in self.boxes):
            return "Warrant"
        if hud or "casualmode" in t:
            return "fight"
        if f("Agenda", 250, 250) and f("Characters") and f("Map"):
            return "menu"
        return "world" if self.city_hints() else "wait"

    def assistance_ready(self):
        tip = "".join(norm(b.text) for b in self.boxes
                      if 1250 <= b.x <= 1500 and 100 <= b.y <= 190)
        return "assistancecomplete" in tip or "youmayclaimrewards" in tip

    def free_button(self, name, *bounds):
        action = click(self, name, *bounds)
        if action:
            _, x, y = action
            # A price can be a separate OCR box beside the label.
            if not any(abs(b.x-x) < 180 and abs(b.y-y) < 35 and re.search(r"\d|[$€£¥]", b.text)
                       for b in self.boxes):
                return action

    def gift(self):
        # A box that can be claimed is a white disc; a claimed or locked one is dark.
        for y in GIFTS:
            if self.a[y-14:y+15, 259:288].mean() > 150:
                return y


class Rewards:
    fights = False
    runs = claims = spent = 0

    def __init__(self, property_only=False):
        self.todo, self.missed = list(PAGES[:1] if property_only else PAGES), []
        self.done = self.records = False
        self.assistance_checked = self.awaiting_report = False
        self.phase = "Collect rewards"
        self.kind = self.last = None
        self.same = self.idle = self.opened = self.missing = 0
        self.repeated = 0
        self.target = None
        self.at = -99

    @property
    def summary(self):
        return "Rewards collected" + (" except " + ", ".join(self.missed) if self.missed else "")

    def look(self, reader, hud, frame):
        fighting = hud.frame_score(frame) >= HUD_SCORE
        s = Screen(frame, [] if fighting else reader.read(frame), fighting)
        if self.awaiting_report and not fighting and s.kind not in ("dialog", "obtained"):
            if s.kind != "report":
                s.supplement(reader.read(frame, *REPORT_TITLE))
            if s.kind == "report" and not s.find("Quick Assist", *REPORT_BUTTON):
                s.supplement(reader.read(frame, *REPORT_BUTTON))
        if s.kind == "wait" and not fighting:  # the world's key hints get lost in a full page
            s.supplement(reader.read(frame, 1400, 600, 1600, 900))
        if s.kind == "menu":  # so do its small tile names
            s.supplement(reader.read(frame, 320, 330, 1400, 530))
        elif s.kind == "Agenda" and not s.find("Claim", 1200, 240, 1400, 720):
            s.supplement(reader.read(frame, 1200, 240, 1400, 720))
        elif s.kind == "Warrant" and not s.find("Collect All", 1000, 780, 1300, 870):
            s.supplement(reader.read(frame, 1000, 780, 1300, 870))
        elif s.kind == "Property":
            if not s.find("Available", 0, 80, 380, 110):
                s.supplement(reader.read(frame, 50, 75, 385, 115))
            if not self.assistance_checked and not s.assistance_ready():
                s.supplement(reader.read(frame, 1250, 95, 1500, 195))
        return s

    def finish(self):
        if self.awaiting_report:
            self.missed.append("Quick Assist")
            self.awaiting_report = False
        self.todo.pop(0)
        self.opened = self.idle = self.missing = self.repeated = 0
        self.target = None

    def skip(self):
        self.missed.append(self.todo[0])
        self.finish()

    def step(self, s):
        """(action, claims something) for a page that has stood still for two looks."""
        k = s.kind
        page = self.todo[0] if self.todo else None
        # At the café a notification can obscure the bottom-right world hints.
        # Only recognize this as a terminal state, with no further input.
        if (not page and k == "wait" and s.find("Coffeehouse", 840, 430, 1080, 510)
                and s.find("Alt", 1450, 40, 1590, 120) and s.find("Enter", 30, 810, 170, 895)):
            self.done = True
            return None, False
        if k == "obtained":
            if page == "Property":
                return ("esc",), False
            # With a free Warrant this window also offers the paid one: Confirm only closes it.
            return s.free_button("Confirm", 450, 600, 1100, 880) or ("esc",), False
        if k in ("world", "arrival", "start"):
            self.done = not page
            return page and ("esc",), False
        if k == "menu":
            if not page:
                return ("esc",), False
            self.phase = "Collect " + page
            tile = next((b for b in s.boxes if 330 < b.y < 530 and 250 < b.x < 1400 and (
                re.match("[il]*truthfinder", norm(b.text)) if page == "Warrant"
                else label(b.text, page.lower()))), None)
            if not tile:
                self.missing += 1
                if self.missing >= 6:
                    self.skip()
                return None, False
            self.missing = 0
            return (page, tile.x, tile.y), False
        if page == "Property" and (k in ("overview", "report") or (k == "wait" and self.awaiting_report)):
            # The completed icon already claims the batch. A list row is only
            # needed when the overview was open before the claim.
            if k == "overview" and not self.assistance_checked:
                claim = s.free_button("Claim", 0, 110, 1600, 900)
                if claim:
                    self.assistance_checked = self.awaiting_report = True
                    return claim, True
            if k == "report" and self.awaiting_report and "recall" not in s.words:
                repeat = s.free_button("Quick Assist", *REPORT_BUTTON)
                if repeat:
                    self.awaiting_report = False
                    return repeat, False
            self.idle += 1
            if self.idle < 4:
                return None, False
            self.assistance_checked = True
            return ("esc",), False
        if k != page:
            return (None if k in ("wait", "fight") else ("esc",)), False
        if k == "Property":
            if not self.awaiting_report and any(s.find(name, 0, 80, 380, 110) for name in ("Available", "Limit Reached")):
                return ("Stocks", 195, 138), True
            if not self.assistance_checked and s.assistance_ready():
                self.assistance_checked = self.awaiting_report = True
                return ("Assistance", 1530, 140), True
        elif k == "Agenda":
            if not s.find("City Roaming", 0, 0, 300, 100):
                tab = click(s, "City Roaming", 200, 150, 460, 230)
                if not tab:
                    self.missing += 1
                    if self.missing >= 6:
                        self.skip()
                        return ("esc",), False
                return tab, False
            y = s.gift()
            found = click(s, "Claim", 1200, 240, 1400, 720) or (y and ("Gift", 273, y))
            if found:
                return found, True
        else:
            tab = next((n for n in ("Records", "Journal") if s.find(n, 0, 0, 300, 100)), None)
            if not tab:
                return ("esc",), False  # the paid page
            if tab == "Journal" and not self.records:
                return ("Records", *RECORDS), False
            found = click(s, "Collect All", 1000, 780, 1300, 870)
            if found:
                return found, True
        # Nothing to claim. The page may still be filling in, so look again before leaving it.
        self.idle += 1
        if self.idle < 4:
            return None, False
        self.idle = 0
        if k == "Warrant" and tab == "Records":
            self.records = True
            return ("Journal", *JOURNAL), False
        self.finish()
        return ("esc",), False

    def decide(self, s):
        self.same = self.same+1 if s.kind == self.kind else 0
        self.kind = s.kind
        if not self.same:
            self.last = None
            self.idle = 0
            return
        action, claimed = self.step(s)
        now = time.monotonic()
        if not action:
            return
        # Ignore OCR coordinate jitter. Consecutive gifts and task rows are
        # legitimate progress, even when there are more than six in total.
        target = (action[0], round(action[-1]/20) if claimed else None)
        if target == self.last and now-self.at < 3:
            return
        if action[0] in PAGES:
            self.opened += 1
            if self.opened > 6:
                self.skip()
                return
        elif claimed or action[0] in ("City Roaming", "Journal", "Records"):
            self.repeated = self.repeated+1 if self.target == target else 1
            self.target = target
            if self.repeated > 6:
                self.skip()
                return ("esc",)
        self.idle = 0
        self.last, self.at = target, now
        return action


def self_test():
    import cv2
    import numpy as np
    from automation.gambit.screen import Box, Reader
    from automation.tasks.combat import CombatHud
    reader, hud, bot = Reader(4), CombatHud(), Rewards()
    folder = Path(os.environ.get("SP_REWARDS", "work/rewards"))

    def show(name, looks=2):
        s = bot.look(reader, hud, cv2.imread(str(folder/(name+".jpg"))))
        acts = [bot.decide(s) for _ in range(looks)]
        return next((a[0] for a in acts if a), None)

    blank = np.zeros((900, 1600, 3), np.uint8)

    def panel(title, *buttons):
        return Screen(blank, [Box(title, 1, 45, 25, 285, 65)] + [
            Box(name, 1, 900, y, 1060, y+30) for name, y in zip(buttons, (740, 620, 510))], False)

    report = panel("Assistance Report", "Quick Assist", "Close")
    overview = panel("Assistant Overview", "Recall", "Assist")
    # The recorded visit with the missing settlement and overview frames supplied by fixtures.
    for name, want in (("world", "esc"), ("menu", "Property"), ("banner", None),
                       ("property", "Stocks"), ("property_done", "Assistance")):
        assert show(name, 9 if name == "banner" else 2) == want, name
    assert not bot.decide(report) and bot.decide(report) == ("Quick Assist", 980, 755)
    assert [bot.decide(overview) for _ in range(5)] == [None]*4 + [("esc",)]
    for name, want, looks in (
            ("property_done", "esc", 6),
            ("menu", "Agenda", 2), ("tasks", "Claim", 2), ("gifts", "Gift", 2), ("obtained", "esc", 2), ("tasks_done", "esc", 6),
            ("menu2", "Warrant", 2), ("journal", "Records", 2), ("records", "Collect All", 2), ("levelup", None, 9),
            ("records", "Collect All", 2), ("journal_ready", "Records", 2)):
        got = show(name, looks)
        assert got == want, (name, got, want)
    bot.records = True
    for name, want, looks in (("journal_ready", "Collect All", 2), ("obtained2", "esc", 2), ("journal_done", "esc", 6), ("menu2", "esc", 2)):
        got = show(name, looks)
        assert got == want, (name, got, want)
    assert not bot.done and show("world2") is None and bot.done and bot.summary == "Rewards collected"
    bot = Rewards()
    assert bot.step(panel("Assistant Overview", "Claim", "Recall")) == (("Claim", 980, 755), True)
    assert show("obtained") == "esc"
    for danger in ("Recall", "Cancel", "Purchase", "Speed Up", "Confirm 100", "Abandon", "Cost 50"):
        assert bot.step(panel("Assistance Report", "Quick Assist", danger))[0] in (None, ("esc",))
    assert bot.step(panel("Items obtained", "Confirm 100")) == (("esc",), False)
    priced = panel("Assistance Report", "Quick Assist")
    priced.boxes.append(Box("100", 1, 1080, 740, 1120, 770))
    assert bot.step(priced)[0] in (None, ("esc",))
    assert bot.step(panel("Assistance Report", "Quick Assist 100"))[0] in (None, ("esc",))
    assert bot.step(report) == (("Quick Assist", 980, 755), False)
    assert bot.step(report)[0] in (None, ("esc",))
    bot = Rewards()
    bot.todo = ["Warrant"]
    priced = panel("Items obtained", "Confirm")
    priced.boxes.append(Box("100", 1, 1080, 740, 1120, 770))
    assert bot.step(priced) == (("esc",), False)
    for shot in (report, overview, panel("Assistant Overview"), panel("City Property"),
                 panel("Assistance Report", "Quick Assist 100"), panel("Assistant Overview", "Claimed")):
        bot = Rewards()
        assert [bot.decide(shot) for _ in range(5)] == [None]*4 + [("esc",)], shot.words
    cafe = Screen(np.zeros((900, 1600, 3), np.uint8), [
        Box("Coffeehouse", 1, 850, 450, 1006, 492), Box("Alt", 1, 1510, 77, 1554, 97),
        Box("Enter", 1, 80, 840, 128, 880)], False)
    bot = Rewards()
    assert cafe.kind == "wait" and bot.step(cafe) == (None, False) and not bot.done
    bot.todo.clear()
    assert bot.step(cafe) == (None, False) and bot.done
    bot = Rewards()  # a tile that never opens is skipped, not clicked forever
    s = bot.look(reader, hud, cv2.imread(str(folder/"menu.jpg")))
    for _ in range(60):
        bot.at = -99
        bot.decide(s)
    assert bot.missed == list(PAGES) and bot.summary.endswith("Property, Agenda, Warrant")
    # No Property label at all. Continue to Agenda, and keep collecting when
    # three task rows and five different milestone gifts are all available.
    bot = Rewards()
    s = Screen(s.a, [b for b in s.boxes if "property" not in norm(b.text)], False)
    for _ in range(7):
        assert not bot.decide(s)
    assert bot.missed == ["Property"] and bot.decide(s)[0] == "Agenda"
    blank = np.zeros_like(s.a)
    header = [Box("Agenda|Il", 1, 60, 30, 160, 55), Box("City Roaming|", 1, 70, 55, 220, 78)]
    for i, y in enumerate((308, 446, 586)):
        shot = Screen(blank, header + [Box("|ClaimIl", 1, 1240, y-10, 1350, y+10)], False)
        if not i:
            assert not bot.decide(shot)
        assert bot.decide(shot)[0] == "Claim"
        shot.boxes[-1].x += 2
        assert not bot.decide(shot)
    for y in GIFTS:
        shot = Screen(blank, header + [Box("Claimed", 1, 1240, 290, 1350, 320)], False)
        shot.a[y-14:y+15, 259:288] = 255
        assert bot.decide(shot) == ("Gift", 273, y)
    assert bot.todo == ["Agenda", "Warrant"]
    dialog = Screen(blank, header + [Box("Confirm", 1, 840, 610, 980, 650)], False)
    assert not bot.decide(dialog) and bot.decide(dialog) == ("esc",)
    print("PASS rewards: 17 captures, Assistance batch and Quick Assist, unsafe controls, full visit, 8 Agenda claims")


def main():
    from automation.tasks.routine import main as run
    run("rewards")


if __name__ == "__main__":
    main()
