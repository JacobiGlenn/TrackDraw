# input_hook.py ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Windows: cursor clipping, bounds, screen_to_canvas/canvas_to_screen, set_cursor_pos.
# Drawing uses Raw HID (WM_INPUT) only in raw_touchpad — do NOT use WH_MOUSE_LL
# or cursor position for stroke logic. The hook/pen events here are unused by TrackDraw.

from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import threading
from typing import Any, List, Optional

# -----------------------------------------------------------------------------
# Win32 constants and types
# -----------------------------------------------------------------------------
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WH_MOUSE_LL = 14
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202

# POINT for MSLLHOOKSTRUCT.pt
class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


# RECT for ClipCursor
class RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


# -----------------------------------------------------------------------------
# Shared state: draw area bounds in screen coords. Main thread writes,
# hook thread reads. [left, top, right, bottom] or None if not in draw mode.
# -----------------------------------------------------------------------------
_bounds: List[Optional[List[int]]] = [None]


def set_draw_bounds(left: int, top: int, right: int, bottom: int) -> None:
    """Called by main thread when entering draw mode or moving the draw area."""
    _bounds[0] = [left, top, right, bottom]


def clear_draw_bounds() -> None:
    """Called by main thread when exiting draw mode."""
    _bounds[0] = None


def get_draw_bounds() -> Optional[List[int]]:
    """Read by hook thread. Returns [left, top, right, bottom] or None."""
    return _bounds[0]


# -----------------------------------------------------------------------------
# Event queue: (event_type, *args). Main thread consumes via pump().
# event_type: "pen_down" (cx, cy), "pen_move" (cx, cy), "pen_up" ().
# -----------------------------------------------------------------------------
_event_queue: queue.Queue = queue.Queue()


def put_event(event_type: str, *args: Any) -> None:
    """Thread-safe. Called from hook callback."""
    _event_queue.put((event_type, args))


def get_event_blocking(timeout: float = 0.01) -> Optional[tuple]:
    """Main thread: get one event or None if empty. Timeout in seconds."""
    try:
        return _event_queue.get(block=True, timeout=timeout)
    except queue.Empty:
        return None


def get_event_nonblocking() -> Optional[tuple]:
    """Main thread: get one event or None if empty."""
    try:
        return _event_queue.get_nowait()
    except queue.Empty:
        return None


def clear_event_queue() -> None:
    """Main thread: discard any pending events (e.g. when exiting draw mode)."""
    try:
        while True:
            _event_queue.get_nowait()
    except queue.Empty:
        pass


# -----------------------------------------------------------------------------
# Drawing tablet mapping: the draw-area bounds ARE the "tablet surface".
# Map screen position 1:1 to canvas. Middle of box = middle of canvas.
# When bounds are set we always return a canvas point (clamped); no gating.
# -----------------------------------------------------------------------------
def screen_to_canvas(screen_x: int, screen_y: int) -> Optional[tuple]:
    bounds = get_draw_bounds()
    if not bounds:
        return None
    left, top, right, bottom = bounds
    w = right - left
    h = bottom - top
    if w <= 0 or h <= 0:
        return None
    cx = screen_x - left
    cy = screen_y - top
    cx = max(0, min(w, cx))
    cy = max(0, min(h, cy))
    return (cx, cy)


def canvas_to_screen(canvas_x: float, canvas_y: float) -> Optional[tuple]:
    """Map canvas coords to screen coords (for SetCursorPos)."""
    bounds = get_draw_bounds()
    if not bounds:
        return None
    left, top, right, bottom = bounds
    return (left + int(canvas_x), top + int(canvas_y))


# -----------------------------------------------------------------------------
# Last position (for debug box). Hook thread writes (sx, sy, cx, cy); main reads.
# -----------------------------------------------------------------------------
_last_position: List[Optional[tuple]] = [None]  # (screen_x, screen_y, canvas_x, canvas_y) or None


def get_last_position() -> Optional[tuple]:
    """Main thread: last (screen_x, screen_y, canvas_x, canvas_y) from hook, or None."""
    return _last_position[0]


# -----------------------------------------------------------------------------
# Hook callback and message loop. Must run in same thread as SetWindowsHookEx.
# When block_mouse_input is True (drawing from HID), swallow all mouse events so cursor doesn't move.
# -----------------------------------------------------------------------------
_hook_handle = None
_hook_ref = None
_pen_is_down = [False]
_block_mouse_input = [False]


def set_block_mouse_input(block: bool) -> None:
    """Main thread: when True, hook returns 1 (swallow) for all mouse events. Call when drawing from HID."""
    _block_mouse_input[0] = block


def _mouse_hook_proc(nCode: int, wParam: int, lParam: int) -> int:
    """Low-level mouse hook. If blocking, swallow. Else tablet style: bounds = tablet surface; map to canvas."""
    if nCode < 0:
        return user32.CallNextHookEx(_hook_handle, nCode, wParam, lParam)
    if _block_mouse_input[0]:
        return 1

    data = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
    sx, sy = data.pt.x, data.pt.y
    bounds = get_draw_bounds()
    if not bounds:
        return user32.CallNextHookEx(_hook_handle, nCode, wParam, lParam)

    # Map screen position 1:1 to canvas (tablet surface = draw area bounds).
    mapped = screen_to_canvas(sx, sy)
    if mapped is None:
        return user32.CallNextHookEx(_hook_handle, nCode, wParam, lParam)
    cx, cy = mapped
    left, top, right, bottom = bounds
    screen_x = left + int(cx)
    screen_y = top + int(cy)

    if wParam == WM_MOUSEMOVE:
        _last_position[0] = (sx, sy, cx, cy)
        put_event("pen_move", cx, cy)
    elif wParam == WM_LBUTTONDOWN:
        _pen_is_down[0] = True
        user32.SetCursorPos(screen_x, screen_y)
        put_event("pen_down", cx, cy)
    elif wParam == WM_LBUTTONUP:
        _pen_is_down[0] = False
        put_event("pen_up")

    return user32.CallNextHookEx(_hook_handle, nCode, wParam, lParam)


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


def _hook_thread_run() -> None:
    """Run message loop in this thread. Required for hook to receive events."""
    global _hook_handle, _hook_ref
    HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
    _hook_ref = HOOKPROC(_mouse_hook_proc)
    hmod = kernel32.GetModuleHandleW(None)
    _hook_handle = user32.SetWindowsHookExW(WH_MOUSE_LL, _hook_ref, hmod, 0)
    if not _hook_handle:
        return
    msg = MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))


_hook_thread: Optional[threading.Thread] = None


def start_hook() -> bool:
    """Start the low-level mouse hook in a daemon thread. Returns True if installed."""
    global _hook_thread
    if _hook_thread is not None and _hook_thread.is_alive():
        return True
    _hook_thread = threading.Thread(target=_hook_thread_run, daemon=True)
    _hook_thread.start()
    # Give it a moment to install
    import time
    time.sleep(0.2)
    return True


# -----------------------------------------------------------------------------
# Cursor confinement and visibility (called from main thread).
# -----------------------------------------------------------------------------
def clip_cursor(left: int, top: int, right: int, bottom: int) -> None:
    """Confine cursor to the given screen rect."""
    r = RECT(left=left, top=top, right=right, bottom=bottom)
    user32.ClipCursor(ctypes.byref(r))


def unclip_cursor() -> None:
    """Release cursor confinement."""
    user32.ClipCursor(None)


def hide_cursor() -> None:
    """Hide cursor. ShowCursor uses a ref count; call multiple times if needed."""
    while user32.ShowCursor(False) >= 0:
        pass


def show_cursor() -> None:
    """Restore cursor visibility."""
    while user32.ShowCursor(True) < 0:
        pass


def set_cursor_pos(screen_x: int, screen_y: int) -> None:
    """Teleport cursor to screen position."""
    user32.SetCursorPos(screen_x, screen_y)


def get_cursor_pos() -> Optional[tuple]:
    """Current cursor position in screen coords. Main thread only."""
    pt = POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return (pt.x, pt.y)
    return None


VK_LBUTTON = 0x01


def is_left_button_down() -> bool:
    """True if left mouse button is currently held. Main thread only."""
    return (user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000) != 0
