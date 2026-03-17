# app.py ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Main application logic: launcher window, drawing mode, and queue pump.
# Coordinates input_hook (bounds, events) with draw_area (canvas) and cursor state.
# All tkinter calls happen here or in draw_area; hook thread only pushes to queue.

from __future__ import annotations

import json
import os
import sys
import tkinter as tk
from tkinter import messagebox
from typing import Optional, Tuple, List

from config import DRAW_AREA_WIDTH, DRAW_AREA_HEIGHT, MOVE_STEP_PX, HID_Y_FLIP
from draw_area import DrawArea

# Windows: Raw HID (WM_INPUT) when it arrives; else mouse hook (for AbsoluteTouchEx launcher).
try:
    from raw_touchpad import (
        start_raw_touchpad,
        stop_raw_touchpad,
        get_draw_command_nonblocking,
        clear_draw_queue,
    )
except Exception:
    start_raw_touchpad = lambda: False
    stop_raw_touchpad = lambda: None
    get_draw_command_nonblocking = lambda: None
    clear_draw_queue = lambda: None

from input_hook import (
    start_hook,
    set_draw_bounds,
    clear_draw_bounds,
    clip_cursor,
    unclip_cursor,
    show_cursor,
    set_cursor_pos,
    get_cursor_pos,
    canvas_to_screen,
    screen_to_canvas,
    get_event_nonblocking,
    clear_event_queue,
    get_last_position,
    set_block_mouse_input,
)


# -----------------------------------------------------------------------------
# Calibration: map HID (nx, ny) 0..1 to canvas. Persisted to JSON.
# -----------------------------------------------------------------------------
def _get_calibration_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
        if os.path.basename(base) == "TrackDraw":
            base = os.path.dirname(base)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "trackdraw_calibration.json")


def _load_calibration() -> Optional[Tuple[float, float, float, float]]:
    """Return (nx1, ny1, nx2, ny2) for top-left and bottom-right, or None."""
    path = _get_calibration_path()
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return (float(d["nx1"]), float(d["ny1"]), float(d["nx2"]), float(d["ny2"]))
    except Exception:
        return None


def _save_calibration(nx1: float, ny1: float, nx2: float, ny2: float) -> None:
    path = _get_calibration_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"nx1": nx1, "ny1": ny1, "nx2": nx2, "ny2": ny2}, f, indent=2)


def _hid_to_canvas(
    nx: float,
    ny: float,
    w: int,
    h: int,
    calibration: Optional[Tuple[float, float, float, float]],
    y_flip: bool,
) -> Tuple[int, int]:
    """Map HID normalized (nx, ny) to canvas (cx, cy)."""
    if calibration is not None:
        nx1, ny1, nx2, ny2 = calibration
        dx = nx2 - nx1
        dy = ny2 - ny1
        if abs(dx) < 1e-6:
            nx_norm = 0.5
        else:
            nx_norm = (nx - nx1) / dx
        if abs(dy) < 1e-6:
            ny_norm = 0.5
        else:
            ny_norm = (ny - ny1) / dy
        nx_norm = max(0.0, min(1.0, nx_norm))
        ny_norm = max(0.0, min(1.0, ny_norm))
        cx = int(nx_norm * w)
        cy = int(ny_norm * h)  # calibrated: top-left pad -> top canvas
    else:
        cx = int(nx * w)
        cy = int((1.0 - ny) * h) if y_flip else int(ny * h)
    cx = max(0, min(w, cx))
    cy = max(0, min(h, cy))
    return (cx, cy)


# -----------------------------------------------------------------------------
# Launcher window: small popup with "Start Drawing" button.
# -----------------------------------------------------------------------------


def create_launcher(root: tk.Tk, on_start: callable, on_calibrate: callable) -> tk.Frame:
    """Build the launcher popup content. root is the main Tk window."""
    from config import LAUNCHER_WIDTH, LAUNCHER_HEIGHT

    root.title("TrackDraw")
    root.geometry(f"{LAUNCHER_WIDTH}x{LAUNCHER_HEIGHT}")
    root.resizable(False, False)
    root.configure(bg="#e0e0e0")

    frame = tk.Frame(root, padx=20, pady=20, bg="#e0e0e0")
    frame.pack(fill=tk.BOTH, expand=True)

    tk.Label(frame, text="TrackDraw", font=("Segoe UI", 14, "bold"), bg="#e0e0e0").pack(pady=(0, 6))
    tk.Label(
        frame,
        text="Use your trackpad as a drawing tablet. Start Drawing to enter the canvas; use Calibrate if the pen doesn't follow your finger.",
        font=("Segoe UI", 9),
        bg="#e0e0e0",
        fg="#333",
        wraplength=360,
        justify=tk.LEFT,
    ).pack(pady=(0, 10), anchor=tk.W)

    is_frozen = getattr(sys, "frozen", False)

    if not is_frozen:
        tk.Label(
            frame,
            text="For 1:1 mode: run \"Run with AbsoluteTouchEx.bat\" or the green button, then Shift+F6 in this window.",
            font=("Segoe UI", 8),
            bg="#e0e0e0",
            fg="#555",
            wraplength=360,
            justify=tk.LEFT,
        ).pack(pady=(0, 6), anchor=tk.W)

    def launch_with_1to1() -> None:
        """Run the AbsoluteTouchEx batch file and close this window."""
        # When running as built exe: dist\TrackDraw.exe (onefile) or dist\TrackDraw\TrackDraw.exe (onedir)
        if getattr(sys, "frozen", False):
            exe_dir = os.path.dirname(sys.executable)
            if os.path.basename(exe_dir) == "dist":
                project_dir = os.path.dirname(exe_dir)
            elif os.path.basename(exe_dir) == "TrackDraw":
                project_dir = os.path.dirname(os.path.dirname(exe_dir))
            else:
                project_dir = exe_dir
        else:
            project_dir = os.path.dirname(os.path.abspath(__file__))
        atloader = os.path.join(project_dir, "AbsoluteTouchEx", "atloader.exe")
        if not os.path.isfile(atloader):
            messagebox.showerror(
                "TrackDraw",
                "AbsoluteTouchEx not found.\nPut atloader.exe and atdll.dll in the AbsoluteTouchEx folder.",
            )
            return
        batch_path = os.path.join(project_dir, "Run with AbsoluteTouchEx.bat")
        if not os.path.isfile(batch_path):
            messagebox.showerror("TrackDraw", "Run with AbsoluteTouchEx.bat not found in the project folder.")
            return
        try:
            os.startfile(batch_path)
            root.quit()
        except Exception as e:
            messagebox.showerror("TrackDraw", f"Could not start:\n{e}")

    if not is_frozen:
        btn_1to1 = tk.Button(
            frame,
            text="Start with 1:1 trackpad",
            command=launch_with_1to1,
            font=("Segoe UI", 9),
            bg="#2d7d4a",
            fg="white",
            activebackground="#246b3d",
            activeforeground="white",
            relief=tk.RAISED,
            bd=2,
            cursor="hand2",
            padx=12,
            pady=6,
        )
        btn_1to1.pack(pady=4)
    else:
        tk.Label(
            frame,
            text="1:1 mode — click Start Drawing, then click here and press Shift+F6 (focus this window first so Cursor doesn't catch the key).",
            font=("Segoe UI", 8),
            bg="#e8f5e9",
            fg="#2e7d32",
            wraplength=360,
            justify=tk.LEFT,
        ).pack(pady=4, anchor=tk.W)

    btn = tk.Button(
        frame,
        text="Start Drawing",
        command=on_start,
        font=("Segoe UI", 10),
        bg="#4a90d9",
        fg="white",
        activebackground="#357abd",
        activeforeground="white",
        relief=tk.RAISED,
        bd=2,
        cursor="hand2",
        padx=16,
        pady=8,
    )
    btn.pack(pady=8)

    tk.Button(
        frame,
        text="Calibrate",
        command=on_calibrate,
        font=("Segoe UI", 9),
        bg="#6a6a6a",
        fg="white",
        activebackground="#555",
        activeforeground="white",
        relief=tk.RAISED,
        bd=2,
        cursor="hand2",
        padx=12,
        pady=6,
    ).pack(pady=4)

    btn.focus_set()
    return frame


# -----------------------------------------------------------------------------
# Application state and queue pump.
# -----------------------------------------------------------------------------


class TrackDrawApp:
    """
    Holds the root window, launcher, draw area, and pumps the hook event queue.
    Entering draw mode: show draw area, set bounds, clip cursor, hide cursor, start hook.
    Exiting: unclip, show cursor, clear bounds, hide draw area, show launcher.
    """

    def __init__(self) -> None:
        self.root = tk.Tk()
        self.launcher_frame: Optional[tk.Frame] = None
        self.draw_area: Optional[DrawArea] = None
        self._in_draw_mode = False
        self._pump_after_id: Optional[str] = None
        self._hid_ever_received = False
        self._calibration: Optional[Tuple[float, float, float, float]] = _load_calibration()
        self._calibration_mode = False
        self._last_hid_nx: Optional[float] = None
        self._last_hid_ny: Optional[float] = None

    def run(self) -> None:
        """Create launcher and run mainloop."""
        self.launcher_frame = create_launcher(self.root, self._on_start_drawing, self._on_calibrate)
        self.root.mainloop()

    def _on_start_drawing(self) -> None:
        """User clicked Start Drawing: enter drawing mode."""
        if self._in_draw_mode:
            return
        self._in_draw_mode = True
        if self.draw_area is None:
            self.draw_area = DrawArea(self.root, width=DRAW_AREA_WIDTH, height=DRAW_AREA_HEIGHT)
            self.draw_area.bind_escape(self._on_escape)
            self.draw_area.bind_alt_arrows(self._on_move_draw_area)
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.draw_area.show(sw, sh)
        self.root.withdraw()
        # Force the draw window to be visible and get its screen bounds
        self.draw_area.win.update_idletasks()
        self.draw_area.win.update()
        left, top, right, bottom = self.draw_area.get_screen_bounds()
        set_draw_bounds(left, top, right, bottom)
        clip_cursor(left, top, right, bottom)
        # Cursor stays visible so you can see where you're drawing (pencil/crosshair set on overlay)
        # Put cursor in center of box (Wacom-style: tablet surface = draw area, absolute position)
        center_sx = (left + right) // 2
        center_sy = (top + bottom) // 2
        center_cx = (right - left) // 2
        center_cy = (bottom - top) // 2
        set_cursor_pos(center_sx, center_sy)
        self.draw_area.update_debug_position(center_sx, center_sy, center_cx, center_cy)
        self._hid_ever_received = False
        start_raw_touchpad()
        start_hook()
        self._pump_queue()

    def _on_escape(self) -> None:
        """Exit drawing mode: restore cursor, show launcher."""
        if not self._in_draw_mode:
            return
        self._in_draw_mode = False
        set_block_mouse_input(False)
        clear_draw_bounds()
        clear_event_queue()
        stop_raw_touchpad()
        unclip_cursor()
        show_cursor()  # in case we hide cursor in future
        if self.draw_area:
            self.draw_area.hide()
        self.root.deiconify()
        self.root.lift()
        if self._pump_after_id and self.draw_area:
            try:
                self.draw_area.win.after_cancel(self._pump_after_id)
            except Exception:
                pass
            self._pump_after_id = None

    def _on_move_draw_area(self, dx: int, dy: int) -> None:
        """Move draw area by (dx, dy) in step units. Update ClipCursor."""
        if not self.draw_area or not self._in_draw_mode:
            return
        self.draw_area.move_by(dx * MOVE_STEP_PX, dy * MOVE_STEP_PX)
        self.draw_area.win.update_idletasks()
        left, top, right, bottom = self.draw_area.get_screen_bounds()
        set_draw_bounds(left, top, right, bottom)
        clip_cursor(left, top, right, bottom)

    def _pump_queue(self) -> None:
        """Prefer Raw HID when it sends data; else use mouse hook (works with AbsoluteTouchEx)."""
        if not self._in_draw_mode or not self.draw_area:
            return
        left, top, right, bottom = self.draw_area.get_screen_bounds()
        w = right - left
        h = bottom - top
        # Keep bounds in sync so screen_to_canvas and clipping use current window position
        if w > 0 and h > 0:
            set_draw_bounds(left, top, right, bottom)
        used_hid_this_cycle = False

        # 1) Drain HID draw queue (when WM_INPUT arrives)
        while True:
            cmd = get_draw_command_nonblocking()
            if cmd is None:
                break
            self._hid_ever_received = True
            set_block_mouse_input(True)
            used_hid_this_cycle = True
            kind, nx, ny = cmd
            if nx is not None and ny is not None:
                self._last_hid_nx, self._last_hid_ny = nx, ny
            if kind == "end":
                if not self._calibration_mode:
                    self.draw_area.end_stroke()
                continue
            if w <= 0 or h <= 0 or nx is None or ny is None:
                continue
            cx, cy = _hid_to_canvas(nx, ny, w, h, self._calibration, HID_Y_FLIP)
            sx, sy = left + cx, top + cy
            screen_pt = canvas_to_screen(cx, cy)
            if screen_pt:
                sx, sy = screen_pt
            set_cursor_pos(sx, sy)
            self.draw_area.update_debug_position(sx, sy, cx, cy)
            if self._calibration_mode:
                continue
            if kind == "start":
                self.draw_area.start_stroke(cx, cy)
            else:
                if not self.draw_area.has_active_stroke():
                    self.draw_area.start_stroke(cx, cy)
                else:
                    last = self.draw_area.get_last_stroke_point()
                    if last is None or last[0] != cx or last[1] != cy:
                        self.draw_area.add_point(cx, cy)

        # 2) When WM_INPUT never arrives, use hook events + cursor/button polling (hook may not fire under AbsoluteTouchEx)
        if not self._hid_ever_received:
            while True:
                ev = get_event_nonblocking()
                if ev is None:
                    break
                kind, args = ev
                if kind == "pen_move":
                    cx, cy = args[0], args[1]
                    if not self.draw_area.has_active_stroke():
                        self.draw_area.start_stroke(cx, cy)
                    else:
                        self.draw_area.add_point(cx, cy)
                elif kind == "pen_down":
                    cx, cy = args[0], args[1]
                    if not self.draw_area.has_active_stroke():
                        self.draw_area.start_stroke(cx, cy)
                elif kind == "pen_up":
                    self.draw_area.end_stroke()
            pos = get_last_position()
            if pos is not None:
                sx, sy, cx, cy = pos
                set_cursor_pos(sx, sy)
                self.draw_area.update_debug_position(sx, sy, cx, cy)
            # Poll cursor: draw wherever the finger is when in bounds (trackpad doesn't set left button on touch-drag)
            pt = get_cursor_pos()
            if pt is not None:
                mapped = screen_to_canvas(pt[0], pt[1]) if w > 0 and h > 0 else None
                if mapped is not None:
                    cx, cy = mapped
                    self.draw_area.update_debug_position(pt[0], pt[1], cx, cy)
                    # Cursor in draw area: follow finger (start or extend stroke)
                    if not self.draw_area.has_active_stroke():
                        self.draw_area.start_stroke(cx, cy)
                    else:
                        last = self.draw_area.get_last_stroke_point()
                        if last is None or last[0] != cx or last[1] != cy:
                            self.draw_area.add_point(cx, cy)
                else:
                    # Cursor left draw area: end current stroke
                    if self.draw_area.has_active_stroke():
                        self.draw_area.end_stroke()
                    self.draw_area.update_debug_position(pt[0], pt[1], 0, 0)

        self._pump_after_id = self.draw_area.win.after(10, self._pump_queue)

    def _get_calibration_point_from_cursor(self) -> Optional[Tuple[float, float]]:
        """If no HID, use cursor position in draw area as normalized (nx, ny) 0..1. Used for calibration fallback."""
        if not self.draw_area:
            return None
        left, top, right, bottom = self.draw_area.get_screen_bounds()
        w, h = right - left, bottom - top
        if w <= 0 or h <= 0:
            return None
        pt = get_cursor_pos()
        if pt is None:
            return None
        mapped = screen_to_canvas(pt[0], pt[1])
        if mapped is None:
            return None
        cx, cy = mapped
        return (cx / w, cy / h)

    def _show_calibration_dialog(self) -> None:
        """Show two-step calibration (top-left, bottom-right). Uses HID if available, else cursor position."""
        parent = self.draw_area.win if self.draw_area else self.root
        dlg = tk.Toplevel(parent)
        dlg.title("Calibrate")
        dlg.resizable(False, False)
        dlg.configure(bg="#e8e8e8")
        dlg.attributes("-topmost", True)
        frame = tk.Frame(dlg, padx=24, pady=20, bg="#e8e8e8")
        frame.pack()
        label = tk.Label(
            frame,
            text="Step 1 of 2: Move the cursor to the TOP-LEFT corner of the gray box (touch that spot), then click Next.",
            font=("Segoe UI", 10),
            bg="#e8e8e8",
            fg="#222",
            wraplength=320,
            justify=tk.LEFT,
        )
        label.pack(pady=(0, 16))
        step = [1]
        pt1: List[Optional[float]] = [None, None]

        def get_point() -> Optional[Tuple[float, float]]:
            if self._last_hid_nx is not None and self._last_hid_ny is not None:
                return (self._last_hid_nx, self._last_hid_ny)
            return self._get_calibration_point_from_cursor()

        def next_step_with_pt1() -> None:
            if step[0] == 1:
                p = get_point()
                if p is None:
                    label.config(
                        text="No position detected. Move the cursor into the gray box (touch the top-left area), then click Next."
                    )
                    return
                pt1[0], pt1[1] = p[0], p[1]
                step[0] = 2
                label.config(
                    text="Step 2 of 2: Move the cursor to the BOTTOM-RIGHT corner of the gray box, then click Next."
                )
                return
            p = get_point()
            if p is None:
                label.config(
                    text="No position detected. Move the cursor into the gray box (touch the bottom-right area), then click Next."
                )
                return
            _save_calibration(pt1[0], pt1[1], p[0], p[1])
            self._calibration = (pt1[0], pt1[1], p[0], p[1])
            self._calibration_mode = False
            dlg.destroy()
            messagebox.showinfo("TrackDraw", "Calibration saved. Drawing should now follow your finger.")
            self._on_escape()

        tk.Button(frame, text="Next", command=next_step_with_pt1, font=("Segoe UI", 10), padx=16, pady=6).pack(pady=4)
        tk.Button(frame, text="Cancel", command=lambda: (dlg.destroy(), setattr(self, "_calibration_mode", False), self._on_escape()), font=("Segoe UI", 9)).pack(pady=4)

    def _on_calibrate(self) -> None:
        """Enter draw mode and run two-point calibration."""
        self._calibration_mode = True
        clear_draw_queue()
        self._last_hid_nx = None
        self._last_hid_ny = None
        self._on_start_drawing()
        if self._in_draw_mode and self.draw_area:
            self.root.after(100, self._show_calibration_dialog)
