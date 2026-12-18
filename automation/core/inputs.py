"""Keyboard and mouse input through Win32 SendInput (hardware scan codes)."""
import ctypes
import random
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_SCANCODE = 0x1, 0x2, 0x8
MOUSEEVENTF_MOVE, MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x1, 0x2, 0x4
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x8, 0x10
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 0x20, 0x40
MOUSEEVENTF_VIRTUALDESK, MOUSEEVENTF_ABSOLUTE = 0x4000, 0x8000
ULONG_PTR = ctypes.c_size_t

_MOUSE_FLAGS = {
    "left": (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP),
    "right": (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP),
    "middle": (MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP),
}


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
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostMessageW.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]

WM_ACTIVATE, WA_ACTIVE = 0x0006, 1
WM_SETFOCUS = 0x0007
WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON = 0x0201, 0x0202, 0x0001
WM_RBUTTONDOWN, WM_RBUTTONUP, MK_RBUTTON = 0x0204, 0x0205, 0x0002
WM_MBUTTONDOWN, WM_MBUTTONUP, MK_MBUTTON = 0x0207, 0x0208, 0x0010

_POST_MOUSE = {
    "left": (WM_LBUTTONDOWN, WM_LBUTTONUP, MK_LBUTTON),
    "right": (WM_RBUTTONDOWN, WM_RBUTTONUP, MK_RBUTTON),
    "middle": (WM_MBUTTONDOWN, WM_MBUTTONUP, MK_MBUTTON),
}
# Windows WM_KEYDOWN posts VK_SHIFT (0x10) with scan 0x2A; UE5 inspects scan code for LeftShift.
_POST_VK = {
    "esc": 0x1B, "tab": 0x09, "enter": 0x0D, "space": 0x20,
    "lshift": 0x10, "lctrl": 0x11, "lalt": 0x12,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
}
for _c in "abcdefghijklmnopqrstuvwxyz0123456789":
    _POST_VK[_c] = ord(_c.upper())
for _i in range(1, 13):
    _POST_VK[f"f{_i}"] = 0x6F + _i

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


def mouse_down(button="left"):
    """Press and hold a mouse button ('left', 'right', or 'middle') without moving the cursor."""
    down_flag, _ = _MOUSE_FLAGS[button.lower()]
    _send(_button(down_flag))


def mouse_up(button="left"):
    """Release a mouse button ('left', 'right', or 'middle') without moving the cursor."""
    _, up_flag = _MOUSE_FLAGS[button.lower()]
    _send(_button(up_flag))


def mouse_tap(button="right", hold=None):
    """Click a mouse button in place without moving the cursor."""
    mouse_down(button)
    time.sleep(hold if hold is not None else random.uniform(0.045, 0.08))
    mouse_up(button)


def post_activate(hwnd):
    """Notify an unfocused UE5 window that it is active so it processes background PostMessage inputs."""
    user32.PostMessageW(hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
    user32.PostMessageW(hwnd, WM_SETFOCUS, 0, 0)


def _lparam_xy(x, y):
    return ((int(y) & 0xFFFF) << 16) | (int(x) & 0xFFFF)


def post_mouse_down(hwnd, button="left", x=0, y=0):
    down_msg, _, mk = _POST_MOUSE[button.lower()]
    if not user32.PostMessageW(hwnd, down_msg, mk, _lparam_xy(x, y)):
        raise OSError(ctypes.get_last_error(), "PostMessageW mouse down failed")


def post_mouse_up(hwnd, button="left", x=0, y=0):
    _, up_msg, _ = _POST_MOUSE[button.lower()]
    if not user32.PostMessageW(hwnd, up_msg, 0, _lparam_xy(x, y)):
        raise OSError(ctypes.get_last_error(), "PostMessageW mouse up failed")


def post_mouse_tap(hwnd, button="right", x=0, y=0, hold=None):
    post_mouse_down(hwnd, button, x, y)
    time.sleep(hold if hold is not None else random.uniform(0.05, 0.075))
    post_mouse_up(hwnd, button, x, y)


WM_MOUSEMOVE, WM_MOUSEWHEEL = 0x0200, 0x020A


def post_mouse_move(hwnd, x=0, y=0):
    """Hover a client point of a window without touching the real cursor."""
    if not user32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, _lparam_xy(x, y)):
        raise OSError(ctypes.get_last_error(), "PostMessageW mouse move failed")


def post_mouse_wheel(hwnd, notches, screen_x=0, screen_y=0):
    """Wheel notches (> 0 up, < 0 down) posted to a window; WM_MOUSEWHEEL takes screen coordinates."""
    step = (WHEEL_DELTA if notches > 0 else -WHEEL_DELTA) & 0xFFFF
    for _ in range(abs(notches)):
        if not user32.PostMessageW(hwnd, WM_MOUSEWHEEL, step << 16, _lparam_xy(screen_x, screen_y)):
            raise OSError(ctypes.get_last_error(), "PostMessageW mouse wheel failed")
        time.sleep(0.03)


def _key_lparam(name, up=False):
    name = name.lower()
    if name in EXTENDED:
        scan, ext = EXTENDED[name], 1
    elif name in SCAN:
        scan, ext = SCAN[name], 0
    else:
        raise ValueError(f"unknown key {name!r}")
    lp = 1 | (scan << 16) | (ext << 24)
    if up:
        lp |= (1 << 30) | (1 << 31)
    return lp


def post_key_down(hwnd, name):
    vk = _POST_VK[name.lower()]
    if not user32.PostMessageW(hwnd, WM_KEYDOWN, vk, _key_lparam(name, up=False)):
        raise OSError(ctypes.get_last_error(), "PostMessageW key down failed")


def post_key_up(hwnd, name):
    vk = _POST_VK[name.lower()]
    if not user32.PostMessageW(hwnd, WM_KEYUP, vk, _key_lparam(name, up=True)):
        raise OSError(ctypes.get_last_error(), "PostMessageW key up failed")


def post_key_tap(hwnd, name, hold=None):
    post_key_down(hwnd, name)
    time.sleep(hold if hold is not None else random.uniform(0.05, 0.075))
    post_key_up(hwnd, name)


def move_rel(dx, dy):
    """Relative mouse motion: what turns a 3D game camera (the cursor is hidden in the world)."""
    _send(INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(dx, dy, 0, MOUSEEVENTF_MOVE, 0, 0))))


MOUSEEVENTF_WHEEL, WHEEL_DELTA = 0x0800, 120


def wheel(notches):
    """Mouse wheel where the cursor is, one notch at a time: notches > 0 scrolls up, < 0 down."""
    step = (WHEEL_DELTA if notches > 0 else -WHEEL_DELTA) & 0xFFFFFFFF  # mouseData is a DWORD
    for _ in range(abs(notches)):
        _send(INPUT(type=INPUT_MOUSE, u=_INPUTUNION(mi=MOUSEINPUT(0, 0, step, MOUSEEVENTF_WHEEL, 0, 0))))
        time.sleep(0.03)


def scroll(x, y, notches):
    """Mouse wheel over screen point (x, y): glide there first."""
    glide(x, y)
    wheel(notches)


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
