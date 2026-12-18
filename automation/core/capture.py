"""Screen capture through GDI BitBlt of the desktop (sees elevated and DX windows, not minimized ones)."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import numpy as np

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
BI_RGB = 0
PW_CLIENTONLY = 0x00000001
PW_RENDERFULLCONTENT = 0x00000002


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
user32.PrintWindow.restype = wintypes.BOOL
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.BitBlt.argtypes = [
    wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
    wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
]
gdi32.GetDIBits.argtypes = [
    wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
    ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]


def capture_screen_bgr(x: int, y: int, w: int, h: int) -> np.ndarray | None:
    """Capture desktop rectangle (x, y, w, h) as BGR numpy array.

    Automatically excludes any window marked WDA_EXCLUDEFROMCAPTURE, so our subtitle overlay
    can sit directly on top of the game's original subtitles without capturing itself.
    """
    if w <= 4 or h <= 4:
        return None
    hdc_screen = user32.GetDC(None)
    if not hdc_screen:
        return None
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    old = gdi32.SelectObject(hdc_mem, hbmp)
    try:
        if not gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, x, y, SRCCOPY):
            return None
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = w
        bmi.bmiHeader.biHeight = -h  # top-down DIB
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        buf = np.empty((h, w, 4), dtype=np.uint8)
        rows = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf.ctypes.data, ctypes.byref(bmi), DIB_RGB_COLORS)
        if rows == 0:
            return None
        return buf[:, :, :3].copy()  # BGR
    finally:
        gdi32.SelectObject(hdc_mem, old)
        gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc_mem)
        user32.ReleaseDC(None, hdc_screen)


class WindowRoiCapture:
    """Fast reusable PrintWindow(PW_RENDERFULLCONTENT) ROI capture for background DX12 windows.

    Captures an unfocused/occluded (non-minimized) window via DWM and crops only the requested
    client-relative ROI before GetDIBits so 4K windows transfer <1 MB instead of 33 MB.
    """

    def __init__(self) -> None:
        self._hwnd = 0
        self._size = (0, 0)
        self._roi_size = (0, 0)
        self._hdc_full = None
        self._hbmp_full = None
        self._old_full = None
        self._hdc_roi = None
        self._hbmp_roi = None
        self._old_roi = None

    def close(self) -> None:
        if self._hdc_roi:
            if self._old_roi:
                gdi32.SelectObject(self._hdc_roi, self._old_roi)
            if self._hbmp_roi:
                gdi32.DeleteObject(self._hbmp_roi)
            gdi32.DeleteDC(self._hdc_roi)
        if self._hdc_full:
            if self._old_full:
                gdi32.SelectObject(self._hdc_full, self._old_full)
            if self._hbmp_full:
                gdi32.DeleteObject(self._hbmp_full)
            gdi32.DeleteDC(self._hdc_full)
        self._hwnd = 0
        self._size = (0, 0)
        self._roi_size = (0, 0)
        self._hdc_full = self._hbmp_full = self._old_full = None
        self._hdc_roi = self._hbmp_roi = self._old_roi = None

    def _ensure(self, hwnd: int, w: int, h: int, rw: int, rh: int) -> bool:
        if self._hwnd == hwnd and self._size == (w, h) and self._roi_size == (rw, rh):
            return True
        self.close()
        hdc_w = user32.GetDC(hwnd)
        if not hdc_w:
            return False
        try:
            self._hdc_full = gdi32.CreateCompatibleDC(hdc_w)
            self._hbmp_full = gdi32.CreateCompatibleBitmap(hdc_w, w, h)
            self._old_full = gdi32.SelectObject(self._hdc_full, self._hbmp_full)
            self._hdc_roi = gdi32.CreateCompatibleDC(hdc_w)
            self._hbmp_roi = gdi32.CreateCompatibleBitmap(hdc_w, rw, rh)
            self._old_roi = gdi32.SelectObject(self._hdc_roi, self._hbmp_roi)
            self._hwnd = hwnd
            self._size = (w, h)
            self._roi_size = (rw, rh)
            return True
        finally:
            user32.ReleaseDC(hwnd, hdc_w)

    def capture_roi_bgr(
        self, hwnd: int, client_w: int, client_h: int, rx: int, ry: int, rw: int, rh: int
    ) -> np.ndarray | None:
        if client_w <= 4 or client_h <= 4 or rw <= 4 or rh <= 4:
            return None
        if not self._ensure(hwnd, client_w, client_h, rw, rh):
            return None
        ok = user32.PrintWindow(hwnd, self._hdc_full, PW_CLIENTONLY | PW_RENDERFULLCONTENT)
        if not ok:
            return None
        if not gdi32.BitBlt(self._hdc_roi, 0, 0, rw, rh, self._hdc_full, rx, ry, SRCCOPY):
            return None
        bmi = BITMAPINFO()
        bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.bmiHeader.biWidth = rw
        bmi.bmiHeader.biHeight = -rh
        bmi.bmiHeader.biPlanes = 1
        bmi.bmiHeader.biBitCount = 32
        bmi.bmiHeader.biCompression = BI_RGB
        buf = np.empty((rh, rw, 4), dtype=np.uint8)
        rows = gdi32.GetDIBits(self._hdc_roi, self._hbmp_roi, 0, rh, buf.ctypes.data, ctypes.byref(bmi), DIB_RGB_COLORS)
        if rows == 0:
            return None
        return buf[:, :, :3].copy()
