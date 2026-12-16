"""Core primitives shared by every automation task.

Importing this package makes the process per-monitor DPI aware, so every coordinate
(window rects, clicks, screen captures) is in physical pixels, even on a scaled 4K display.
"""
import ctypes

try:
    ctypes.WinDLL("user32").SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2
except (AttributeError, OSError):
    pass
