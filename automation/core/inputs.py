"""Keyboard and mouse input through Win32 SendInput (hardware scan codes)."""
import ctypes
import random
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x1, 0x2, 0x4
MOUSEEVENTF_VIRTUALDESK, MOUSEEVENTF_ABSOLUTE = 0x4000, 0x8000
ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]

SCAN = {"esc": 0x01, "tab": 0x0F, "enter": 0x1C, "space": 0x39, "lshift": 0x2A,
        "lctrl": 0x1D, "lalt": 0x38, "f11": 0x57, "f12": 0x58}
for _row, _start in (("1234567890", 0x02), ("qwertyuiop", 0x10), ("asdfghjkl", 0x1E), ("zxcvbnm", 0x2C)):
    SCAN.update({ch: _start + i for i, ch in enumerate(_row)})
SCAN.update({f"f{i}": 0x3A + i for i in range(1, 11)})
EXTENDED = {"up": 0x48, "down": 0x50, "left": 0x4B, "right": 0x4D}
KEYS = sorted(SCAN.keys() | EXTENDED.keys())


def _send(*inputs):
    arr = (INPUT * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT)) != len(inputs):
        raise OSError(ctypes.get_last_error(), "SendInput was blocked")


def _key(name, up):
    name = name.lower()
    if name in EXTENDED:
        scan, flags = EXTENDED[name], KEYEVENTF_SCANCODE | KEYEVENTF_EXTENDEDKEY
    elif name in SCAN:
        scan, flags = SCAN[name], KEYEVENTF_SCANCODE
    else:
        raise ValueError(f"unknown key {name!r}; known: {', '.join(KEYS)}")
    if up:
        flags |= KEYEVENTF_KEYUP
    return INPUT(type=INPUT_KEYBOARD, u=_INPUTUNION(ki=KEYBDINPUT(0, scan, flags, 0, 0)))


def key_down(name):
    _send(_key(name, up=False))


def key_up(name):
    _send(_key(name, up=True))


def tap(name, hold=None):
    key_down(name)
    time.sleep(hold if hold is not None else random.uniform(0.04, 0.09))
    key_up(name)


def _absolute(x, y):
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    return round((x - vx) * 65535 / (vw - 1)), round((y - vy) * 65535 / (vh - 1))


def _move(x, y):
    ax, ay = _absolute(x, y)
    return INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(
        ax, ay, 0, MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, 0, 0)))


def _button(flag):
    return INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(0, 0, 0, flag, 0, 0)))


def move_rel(dx, dy):
    """Relative mouse motion: what turns a 3D game camera (the cursor is hidden in the world)."""
    _send(INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, MOUSEEVENTF_MOVE, 0, 0))))


def glide_path(x0, y0, x1, y1, steps, bend):
    """Points of an eased quadratic curve from (x0, y0) to (x1, y1); bend bows it sideways (0 = straight)."""
    cx, cy = (x0 + x1) / 2 - (y1 - y0) * bend, (y0 + y1) / 2 + (x1 - x0) * bend
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        t = t * t * (3 - 2 * t)  # ease in and out
        out.append((round((1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1),
                    round((1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1)))
    return out


def glide(x, y, duration=None):
    """Move the cursor to (x, y) the way a hand does: a gentle arc, slow-fast-slow."""
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    duration = random.uniform(0.07, 0.16) if duration is None else duration
    steps = max(6, int(duration / 0.012))
    for px, py in glide_path(p.x, p.y, x, y, steps, random.uniform(-0.15, 0.15)):
        _send(_move(px, py))
        time.sleep(duration / steps)


def click(x, y, restore_cursor=True, glide_to=False):
    old = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(old))
    glide(x, y) if glide_to else _send(_move(x, y))
    time.sleep(random.uniform(0.02, 0.05))
    _send(_button(MOUSEEVENTF_LEFTDOWN))
    time.sleep(random.uniform(0.04, 0.09))
    _send(_button(MOUSEEVENTF_LEFTUP))
    if restore_cursor:
        _send(_move(old.x, old.y))
