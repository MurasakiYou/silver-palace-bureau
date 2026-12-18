// Find Silver Palace's UnrealWindow and its client rect in physical pixels (koffi + user32),
// plus read/placement calls on Bureau's OWN overlay window. Read-only toward the game:
// never opens a process handle or sends messages to the game window.
"use strict";
const koffi = require("koffi");

const user32 = koffi.load("user32.dll");
koffi.alias("HWND", "intptr_t");
koffi.alias("BOOL", "int");
koffi.struct("RECT", { left: "long", top: "long", right: "long", bottom: "long" });
koffi.struct("POINT", { x: "long", y: "long" });

const FindWindowExW = user32.func("HWND __stdcall FindWindowExW(HWND parent, HWND after, const char16_t *cls, const char16_t *title)");
const GetWindowTextW = user32.func("int __stdcall GetWindowTextW(HWND hwnd, _Out_ uint16_t *buf, int max)");
const IsWindow = user32.func("BOOL __stdcall IsWindow(HWND hwnd)");
const IsWindowVisible = user32.func("BOOL __stdcall IsWindowVisible(HWND hwnd)");
const IsIconic = user32.func("BOOL __stdcall IsIconic(HWND hwnd)");
const GetClientRect = user32.func("BOOL __stdcall GetClientRect(HWND hwnd, _Out_ RECT *rect)");
const ClientToScreen = user32.func("BOOL __stdcall ClientToScreen(HWND hwnd, _Inout_ POINT *pt)");
const GetWindowRect = user32.func("BOOL __stdcall GetWindowRect(HWND hwnd, _Out_ RECT *rect)");
const SetWindowPos = user32.func("BOOL __stdcall SetWindowPos(HWND hwnd, HWND after, int x, int y, int cx, int cy, uint32_t flags)");
const GetForegroundWindow = user32.func("HWND __stdcall GetForegroundWindow()");
const SetForegroundWindow = user32.func("BOOL __stdcall SetForegroundWindow(HWND hwnd)");
const SetWindowDisplayAffinity = user32.func("BOOL __stdcall SetWindowDisplayAffinity(HWND hwnd, uint32_t affinity)");

const GAME_CLASS = "UnrealWindow";
const TITLE_RE = /silver\s*palace|白银之城/i;
const MIN_SIZE = 320;
const SWP_NOZORDER = 0x0004, SWP_NOACTIVATE = 0x0010, SWP_NOOWNERZORDER = 0x0200;
const WDA_EXCLUDEFROMCAPTURE = 0x00000011;

function title(hwnd) {
  const buf = new Uint16Array(256);
  const n = GetWindowTextW(hwnd, buf, buf.length);
  return String.fromCharCode(...buf.subarray(0, Math.max(0, n)));
}

/** Return { hwnd, title, rect: { x, y, width, height } } in physical screen pixels, or null. */
function locate() {
  let fallback = null;
  for (let hwnd = FindWindowExW(0, 0, GAME_CLASS, null); hwnd; hwnd = FindWindowExW(0, hwnd, GAME_CLASS, null)) {
    if (!IsWindowVisible(hwnd) || IsIconic(hwnd)) continue;
    const t = title(hwnd);
    const r = {};
    const p = { x: 0, y: 0 };
    if (!GetClientRect(hwnd, r) || !ClientToScreen(hwnd, p)) continue;
    const width = r.right - r.left, height = r.bottom - r.top;
    if (width < MIN_SIZE || height < MIN_SIZE) continue;
    if (TITLE_RE.test(t)) return { hwnd, title: t, rect: { x: p.x, y: p.y, width, height } };
    if (!fallback && !/unreal\s*editor/i.test(t) && width >= 800 && height >= 450) {
      fallback = { hwnd, title: t, rect: { x: p.x, y: p.y, width, height } };
    }
  }
  return fallback;
}

/** True when Silver Palace's window is minimized (locate() skips it then). */
function minimized() {
  for (let hwnd = FindWindowExW(0, 0, GAME_CLASS, null); hwnd; hwnd = FindWindowExW(0, hwnd, GAME_CLASS, null)) {
    if (IsIconic(hwnd) && TITLE_RE.test(title(hwnd))) return true;
  }
  return false;
}

function handleOf(buf) {
  return buf.length >= 8 ? Number(buf.readBigInt64LE(0)) : buf.readInt32LE(0);
}

function windowRect(hwnd) {
  const r = {};
  return GetWindowRect(hwnd, r) ? { x: r.left, y: r.top, width: r.right - r.left, height: r.bottom - r.top } : null;
}

function setWindowRect(hwnd, rect) {
  return !!SetWindowPos(hwnd, 0, rect.x, rect.y, rect.width, rect.height, SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER);
}

function excludeFromCapture(hwnd) {
  return !!SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE);
}

function foreground() {
  return GetForegroundWindow();
}

function activate(hwnd) {
  if (!hwnd || !IsWindow(hwnd) || !IsWindowVisible(hwnd) || IsIconic(hwnd)) return false;
  return !!SetForegroundWindow(hwnd);
}

module.exports = { locate, minimized, handleOf, windowRect, setWindowRect, excludeFromCapture, foreground, activate };

if (require.main === module) {
  try { user32.func("intptr_t __stdcall SetThreadDpiAwarenessContext(intptr_t ctx)")(-4); } catch {}
  const g = locate();
  console.log(g ? JSON.stringify(g) : "Silver Palace window not found");
}
