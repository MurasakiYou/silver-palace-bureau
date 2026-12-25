"""Read Scarlet Gambit's English and Simplified Chinese screens. Coordinates are in a 1600x900 view of the client area."""
import re

import cv2
import numpy as np

W, H = 1600, 900
RANKS = {"A": 1, "J": 11, "Q": 12, "O": 12, "0": 12, "K": 13, "S": 5, "B": 8, "G": 6, "Z": 2, "1O": 10, "IO": 10, "I0": 10, "LO": 10}
RANKS.update({str(n): n for n in range(2, 11)})
MOON, ROSE, STAR, FEATHER = 1, 2, 3, 4


def num(text):
    d = re.sub(r"\D", "", text)
    return int(d) if d else None


class Box:
    def __init__(self, text, score, x0, y0, x1, y1):
        self.text, self.score, self.x0, self.y0, self.x1, self.y1 = text, score, x0, y0, x1, y1
        self.x, self.y = (x0 + x1) / 2, (y0 + y1) / 2

    def __repr__(self):
        return f"{self.text}@{self.x:.0f},{self.y:.0f}"


class Reader:
    def __init__(self, threads=-1):
        import logging
        from rapidocr import RapidOCR
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)
        self.ocr = RapidOCR(params={"Global.use_cls": False, "Det.limit_type": "max", "Global.log_level": "error",
                                    "EngineConfig.onnxruntime.intra_op_num_threads": threads})

    def read(self, frame, x0=0, y0=0, x1=W, y1=H, max_w=1600):
        """Text boxes inside a region, top to bottom."""
        k = frame.shape[1] / W
        crop = frame[round(y0 * k):round(y1 * k), round(x0 * k):round(x1 * k)]
        f = min(1.0, max_w / crop.shape[1])
        if f < 1:
            crop = cv2.resize(crop, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
        res = self.ocr(crop, use_det=True, use_cls=False, use_rec=True)  # the flags stick between calls
        out = []
        for pts, txt, s in zip(res.boxes if res.boxes is not None else [], res.txts or [], res.scores or []):
            xs, ys = [p[0] / f / k + x0 for p in pts], [p[1] / f / k + y0 for p in pts]
            if txt.strip():
                out.append(Box(txt.strip(), float(s), min(xs), min(ys), max(xs), max(ys)))
        return sorted(out, key=lambda b: (b.y, b.x))

    def line(self, frame, x0, y0, x1, y1):
        """One line of text without the detector (single digits and letters get lost in it)."""
        k = frame.shape[1] / W
        crop = frame[round(y0 * k):round(y1 * k), round(x0 * k):round(x1 * k)]
        res = self.ocr(crop, use_det=False, use_cls=False, use_rec=True)
        return (res.txts[0].strip(), float(res.scores[0])) if res.txts else ("", 0.0)

    def hand(self, frame):
        """[(rank, suit, x, y, certainty)] of the cards in hand, left to right. x, y is a safe place to click."""
        a = cv2.resize(frame, (W * 2, H * 2), interpolation=cv2.INTER_AREA)
        out = []
        for x0, y0, x1, y1 in glyphs(a):
            pad = a[max(0, y0 - 8):y1 + 8, max(0, x0 - 10):x1 + 10]
            pad = cv2.copyMakeBorder(cv2.resize(pad, None, fx=1.3, fy=1.3), 8, 8, 14, 14, cv2.BORDER_REPLICATE)
            res = self.ocr(pad, use_det=False, use_cls=False, use_rec=True)
            t, s = (res.txts[0].strip().upper(), float(res.scores[0])) if res.txts else ("", 0.0)
            suit = suit_of(a[y1 + 8:y1 + 32, x0:x0 + 34]) or suit_of(a[y1 + 40:y1 + 180, x0 + 10:x0 + 140], 60)
            # The narrow serif J on an enhanced card can read as "1".
            # A real ten has both digits merged into a much wider glyph.
            if t in ("1", "I", "L") and x1 - x0 <= 14 and suit:
                t = "J"
            out.append((RANKS.get(t, 0), suit, x0 / 2 + 40, y1 / 2 + 40, s))
        return out


def glyphs(a):
    """Rank letters of the hand in a 3200x1800 frame: dark ink at the top left of each white card, raised cards too."""
    top = 580 * 2
    band = a[top:722 * 2, 200 * 2:1420 * 2]
    hsv = cv2.cvtColor(band, cv2.COLOR_BGR2HSV)
    ink = ((hsv[..., 2] < 105) & (hsv[..., 1] < 110)).astype(np.uint8)
    white = ((hsv[..., 2] > 195) & (hsv[..., 1] < 45)).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    parts = []
    for x, y, w, h, area in st[1:n]:
        if not (32 <= h <= 56 and 8 <= w <= 60 and area > 150):
            continue
        ring = white[max(0, y - 10):y + h + 10, max(0, x - 10):x + w + 10]
        if ring.mean() > 0.35:
            parts.append([x + 400, y + top, x + w + 400, y + h + top])
    parts.sort()
    merged = []
    for p in parts:
        m = merged[-1] if merged else None
        if m and p[0] - m[2] < 14 and abs(p[1] - m[1]) < 8:  # "1" + "0"
            m[2], m[1], m[3] = max(m[2], p[2]), min(m[1], p[1]), max(m[3], p[3])
        else:
            merged.append(p)
    return merged


def suit_of(pip, sat=50):
    hsv = cv2.cvtColor(pip, cv2.COLOR_BGR2HSV)
    # Ink of a pip is dark or strong; the pale red scratches of a Bellow card crossing it are neither.
    m = (hsv[..., 1] > 120) | ((hsv[..., 1] > sat) & (hsv[..., 2] > 40) & (hsv[..., 2] < 165))
    hue = hsv[..., 0][m]
    votes = {MOON: (12, 35), FEATHER: (60, 98), STAR: (98, 135), ROSE: (160, 181)}
    votes = {suit: int(((hue >= lo) & (hue < hi)).sum()) for suit, (lo, hi) in votes.items()}
    votes[ROSE] += int((hue < 10).sum())
    best = max(votes, key=votes.get)
    return best if votes[best] >= 20 else 0
