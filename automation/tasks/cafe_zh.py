"""UI crops and scores adapted from Gloaming02/silverpalace-auto v1.0.20 (MIT)."""

from pathlib import Path
import sys
import cv2
import numpy as np

# The frozen helper bundles automation/templates at the root of _MEIPASS.
TEMPLATES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "templates"
with np.load(TEMPLATES / "coffee_zh.npz", allow_pickle=False) as data:
    UI = dict(data)
LABELS = dict(
    hdr_beans="beans",
    hdr_base="mix",
    tamp_label="heat",
    adjust_label="mark",
    froth_btn="foam",
    complete="done",
    start="daily",
    start_peak="peakstart",
    claim="claim3",
    exit2="exit",
    try_again="again",
)


def find(f, k, threshold=0.77):
    # Resample just the search region. Map the centre back to 1440p.
    x, y = map(int, UI[k + "xy"])
    t = UI[k]
    h, w = t.shape[:2]
    x0, x1 = x - 18, x + w + 18
    y0, y1 = (255, 810) if k == "mark" else (y - 12, y + h + 12)
    roi = f[round(y0 * 4 / 3) : round(y1 * 4 / 3), round(x0 * 4 / 3) : round(x1 * 4 / 3)]
    roi = cv2.resize(roi, (x1 - x0, y1 - y0), interpolation=cv2.INTER_AREA)
    _, score, _, (i, j) = cv2.minMaxLoc(cv2.matchTemplate(roi, t, cv2.TM_CCOEFF_NORMED))
    if score >= threshold:
        return round((x0 + i + w / 2) * 4 / 3), round((y0 + j + h / 2) * 4 / 3)


def match(f, name):
    if name not in LABELS:
        return
    pos = find(f, LABELS[name], {"froth_btn": 0.73, "adjust_label": 0.64, "start_peak": 0.82}.get(name, 0.77))
    checks = {"start_peak": ["peak", "two"], "complete": ["rating"], "claim": ["skip3"], "exit2": ["again"]}
    if pos and all(find(f, k) for k in checks.get(name, ())):
        return pos


def ingredients(f):
    a = cv2.resize(f, (1920, 1080), interpolation=cv2.INTER_AREA)
    return [int(row.argmax()) for row in scores(a, 1)[1:] if row.max() > 0.71]


def tile(j):
    return 1505 + 145 * (j % 3), 268 + 226 * (j // 3)


def scores(a, step):
    # 订单图标是当前选项的缩小版，按位置逐个对比，防止把相似颜色当成同一种材料。
    result = []
    for j in range(6 + step):
        x, y = tile(j)
        t = cv2.resize(a[y - 53 : y + 53, x - 51 : x + 51], (77, 80), interpolation=cv2.INTER_AREA)[5:-5, 5:-5]
        r = cv2.matchTemplate(a[210:330, 146:567], t, 5)
        result.append([round(float(r[:, max(0, i * 101 + 2) : i * 101 + 40].max()), 3) for i in range(4)])
    return np.array(result).T
