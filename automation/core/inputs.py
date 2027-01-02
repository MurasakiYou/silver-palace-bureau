"""Keyboard and mouse input through Win32 SendInput (hardware scan codes)."""
import ctypes
import random
import threading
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
user32.ClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
user32.ClipCursor.restype = wintypes.BOOL
user32.GetClipCursor.argtypes = [ctypes.POINTER(wintypes.RECT)]
user32.GetClipCursor.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
user32.SetCursorPos.restype = wintypes.BOOL
user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.SetForegroundWindow.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

WM_ACTIVATE, WA_ACTIVE = 0x0006, 1
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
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


class ClickAborted(RuntimeError):
    """The hover failed before mouse-down, so no click was submitted."""


class CursorBlocked(ClickAborted):
    pass


def _mouse_buttons_down():
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))


def wait_mouse_buttons_up(timeout_s=None, keep_going=None):
    """Wait for foreground clicks and drags to finish, without moving the pointer."""
    deadline = None if timeout_s is None else time.monotonic() + timeout_s
    while _mouse_buttons_down():
        if keep_going and not keep_going():
            return False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        time.sleep(0.008)
    return keep_going is None or bool(keep_going())


def _post_msg(hwnd, msg, wparam, lparam):
    try:
        return bool(user32.PostMessageW(hwnd, msg, wparam, lparam))
    except OSError:
        return False


_hover_state = threading.local()


def last_hover_abort():
    """Reason for this thread's last failed hover click, or None on success."""
    return getattr(_hover_state, "reason", None)


def post_hover_click(hwnd, x, y, client_origin=(0, 0), button="left",
                     hover_s=0.035, hold_s=0.020, post_up_s=0.035, wait_buttons_s=0.12,
                     keep_going=None, *, raise_on_uncertain=False):
    """Queue a click and keep the cursor pinned while Slate processes mouse-up."""
    _hover_state.reason = None

    def abort(reason):
        _hover_state.reason = reason
        return False

    def continuing():
        if keep_going is not None and not keep_going():
            return abort("cancelled")
        return True

    if not wait_mouse_buttons_up(wait_buttons_s, continuing):
        return abort(last_hover_abort() or "mouse")
    old, cur = wintypes.POINT(), wintypes.POINT()
    old_clip = wintypes.RECT()
    if not user32.GetCursorPos(ctypes.byref(old)) or not user32.GetClipCursor(ctypes.byref(old_clip)):
        return abort("clip")
    sx, sy = int(client_origin[0]) + int(x), int(client_origin[1]) + int(y)
    vx, vy = user32.GetSystemMetrics(SM_XVIRTUALSCREEN), user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    vw, vh = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN), user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
    full = (old_clip.left, old_clip.top, old_clip.right, old_clip.bottom) == (vx, vy, vx+vw, vy+vh)
    if not (vx <= sx < vx + vw and vy <= sy < vy + vh):
        return abort("clip")
    down, up, mk = _POST_MOUSE[button.lower()]
    lp = _lparam_xy(x, y)
    pinned = False
    pin = wintypes.RECT(sx, sy, sx+1, sy+1)
    keeper = None

    def pin_cursor():
        nonlocal pinned
        if user32.ClipCursor(ctypes.byref(pin)):
            pinned = True
        return bool(user32.SetCursorPos(sx, sy))

    def pin_at():
        return (pin_cursor() and bool(user32.GetCursorPos(ctypes.byref(cur)))
                and abs(cur.x - sx) <= 2 and abs(cur.y - sy) <= 2)

    def pin_before_down(transient_on_fail=False):
        # Another window can replace the clip between setting and reading the cursor.
        for attempt in range(1 if full else 3):
            if attempt and _mouse_buttons_down():
                return abort("mouse")
            if pin_at():
                return True
        return abort("mouse" if transient_on_fail else "clip")

    def post_at_target(msg, flags):
        if _mouse_buttons_down():
            return abort("mouse")
        if not continuing() or not pin_before_down(transient_on_fail=True):
            return False
        return _post_msg(hwnd, msg, flags, lp) or abort("clip")

    def keep_pinned():
        # A foreground game can replace the clip while Slate pumps queued messages.
        while not stop_pin.is_set():
            pin_cursor()
            time.sleep(0)  # Yield without waiting for a timer tick between pins.

    # A drag may have started since the initial wait, while reading the clip.
    if _mouse_buttons_down():
        return abort("mouse")
    prev_fg = user32.GetForegroundWindow()
    try:
        if not pin_before_down():
            return False
        if not full:
            stop_pin = threading.Event()
            keeper = threading.Thread(target=keep_pinned, daemon=True)
            keeper.start()
        if (not _post_msg(hwnd, WM_ACTIVATE, WA_ACTIVE, 0)
                or not _post_msg(hwnd, WM_SETFOCUS, 0, 0)
                or not _post_msg(hwnd, WM_MOUSEMOVE, 0, lp)):
            return abort("clip")
        if hover_s > 0:
            time.sleep(hover_s)
            if not post_at_target(WM_MOUSEMOVE, 0):
                return False
        if not post_at_target(down, mk):
            return False
        try:
            if hold_s > 0:
                time.sleep(hold_s)
        finally:
            try:
                at_target = pin_at()
            finally:
                if not _post_msg(hwnd, up, 0, lp):
                    post_mouse_up(hwnd, button, x, y)
                # Posting returns before Slate checks the hovered widget.
                if post_up_s > 0:
                    time.sleep(post_up_s)
        if not at_target and raise_on_uncertain:
            # Mouse-down is already queued. A retry could submit twice.
            raise OSError("Cursor moved during release. Check the click result")
        # Unlike a pre-down clip failure, this click may already have landed.
        return at_target or abort("release")
    finally:
        if keeper is not None and keeper.ident is not None:
            stop_pin.set()
            keeper.join(timeout=.1)
            if keeper.is_alive():
                keeper.join()  # A delayed Win32 call must finish before restoration.
        if pinned:
            user32.ClipCursor(None if full else ctypes.byref(old_clip))
        user32.SetCursorPos(old.x, old.y)
        # A physical click on an exposed part of the pinned window can activate it.
        if prev_fg and prev_fg != hwnd and user32.GetForegroundWindow() == hwnd:
            user32.SetForegroundWindow(prev_fg)


def post_keys_hold(hwnd, keys, duration, keep_going=None):
    """Hold one or more keys via PostMessageW and always release every pressed key."""
    unique = tuple(dict.fromkeys(k.lower() for k in keys))
    if not unique:
        return
    post_activate(hwnd)
    pressed = []
    try:
        for k in unique:
            post_key_down(hwnd, k)
            pressed.append(k)
        end = time.monotonic() + max(0.0, duration)
        while time.monotonic() < end:
            if keep_going and not keep_going():
                break
            time.sleep(min(0.025, max(0.005, end - time.monotonic())))
    finally:
        for k in reversed(pressed):
            try:
                post_key_up(hwnd, k)
            except OSError:
                pass


def keys_hold(keys, duration, keep_going=None):
    """Hold one or more foreground keys via SendInput and always release every pressed key."""
    unique = tuple(dict.fromkeys(k.lower() for k in keys))
    if not unique:
        return
    pressed = []
    try:
        for k in unique:
            key_down(k)
            pressed.append(k)
        end = time.monotonic() + max(0.0, duration)
        while time.monotonic() < end:
            if keep_going and not keep_going():
                break
            time.sleep(min(0.025, max(0.005, end - time.monotonic())))
    finally:
        for k in reversed(pressed):
            try:
                key_up(k)
            except OSError:
                pass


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
