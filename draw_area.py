# draw_area.py ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Fullscreen overlay: one canvas. Box and strokes drawn on it (no moving widgets).
# Trackpad-sized box top-left, low opacity. Drawing tablet: movement = draw.

from __future__ import annotations

from tkinter import Toplevel, Canvas
from typing import List, Optional, Tuple

from config import (
    DRAW_AREA_WIDTH,
    DRAW_AREA_HEIGHT,
    DRAW_AREA_OFFSET_X,
    DRAW_AREA_OFFSET_Y,
    DRAW_AREA_BORDER_COLOR,
    DRAW_AREA_BORDER_WIDTH,
    DRAW_AREA_BG_COLOR,
    OVERLAY_ALPHA,
    STROKE_COLOR,
    STROKE_WIDTH,
)


def _box_xy(move_dx: int, move_dy: int) -> Tuple[int, int]:
    """Top-left of the box (border included) on the overlay, in overlay coords."""
    return (DRAW_AREA_OFFSET_X + move_dx, DRAW_AREA_OFFSET_Y + move_dy)


def _inner_xy(move_dx: int, move_dy: int) -> Tuple[int, int]:
    """Top-left of the inner drawing area (inside border) on the overlay."""
    bx, by = _box_xy(move_dx, move_dy)
    return (bx + DRAW_AREA_BORDER_WIDTH, by + DRAW_AREA_BORDER_WIDTH)


class DrawArea:
    """
    One fullscreen canvas. Box and all strokes are drawn on it.
    Move = redraw at new offset (no widget move, no ghost).
    """

    def __init__(self, parent, width: int = DRAW_AREA_WIDTH, height: int = DRAW_AREA_HEIGHT) -> None:
        self.width = width
        self.height = height
        self._current_stroke: List[Tuple[float, float]] = []
        self._strokes: List[List[Tuple[float, float]]] = []
        self._move_dx = 0
        self._move_dy = 0
        self._screen_w = 0
        self._screen_h = 0
        self._debug_pos: Optional[Tuple[int, int, int, int]] = None  # (sx, sy, cx, cy) for top-right debug box

        self.win = Toplevel(parent)
        self.win.title("")
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", OVERLAY_ALPHA)
        # One pixel color made transparent so area outside the box shows desktop
        self._transparent = "#010101"
        self.win.attributes("-transparentcolor", self._transparent)
        self.win.configure(bg=self._transparent)
        self.canvas = Canvas(
            self.win,
            width=0,
            height=0,
            bg=self._transparent,
            highlightthickness=0,
        )
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.win.withdraw()

    def _box_rect(self) -> Tuple[int, int, int, int]:
        """(x1, y1, x2, y2) of box on overlay canvas (border outer)."""
        x, y = _box_xy(self._move_dx, self._move_dy)
        w = self.width + 2 * DRAW_AREA_BORDER_WIDTH
        h = self.height + 2 * DRAW_AREA_BORDER_WIDTH
        return (x, y, x + w, y + h)

    def _redraw(self) -> None:
        """Redraw box and all strokes on the fullscreen canvas."""
        self.canvas.delete("all")
        x1, y1, x2, y2 = self._box_rect()
        self.canvas.create_rectangle(x1, y1, x2, y2, outline=DRAW_AREA_BORDER_COLOR, width=DRAW_AREA_BORDER_WIDTH)
        ix, iy = _inner_xy(self._move_dx, self._move_dy)
        self.canvas.create_rectangle(ix, iy, ix + self.width, iy + self.height, outline="", fill=DRAW_AREA_BG_COLOR)
        for stroke in self._strokes:
            if not stroke:
                continue
            pts = [(ix + px, iy + py) for px, py in stroke]
            for i in range(1, len(pts)):
                self.canvas.create_line(
                    pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1],
                    fill=STROKE_COLOR, width=STROKE_WIDTH, capstyle="round", joinstyle="round",
                )
            if len(stroke) == 1:
                px, py = stroke[0]
                r = max(1, STROKE_WIDTH)
                self.canvas.create_oval(ix + px - r, iy + py - r, ix + px + r, iy + py + r, fill=STROKE_COLOR, outline=STROKE_COLOR)
        self._draw_debug_box()
        self.canvas.update_idletasks()

    def show(self, screen_w: int, screen_h: int) -> None:
        """Show fullscreen overlay and draw the box."""
        self._screen_w = screen_w
        self._screen_h = screen_h
        self.canvas.configure(width=screen_w, height=screen_h)
        self.win.geometry(f"{screen_w}x{screen_h}+0+0")
        self.win.deiconify()
        self.win.lift()
        self.win.focus_force()
        self.canvas.focus_set()
        # Pencil-style cursor so you can see where you're drawing (crosshair if pencil missing)
        try:
            self.canvas.config(cursor="pencil")
        except Exception:
            self.canvas.config(cursor="crosshair")
        self.win.config(cursor="crosshair")
        self._redraw()

    def hide(self) -> None:
        self.win.withdraw()

    def get_screen_bounds(self) -> Tuple[int, int, int, int]:
        """(left, top, right, bottom) of the inner drawing area in screen coords."""
        self.win.update_idletasks()
        rx = self.win.winfo_rootx()
        ry = self.win.winfo_rooty()
        ix, iy = _inner_xy(self._move_dx, self._move_dy)
        return (rx + ix, ry + iy, rx + ix + self.width, ry + iy + self.height)

    def has_active_stroke(self) -> bool:
        return len(self._current_stroke) > 0

    def get_last_stroke_point(self) -> Optional[Tuple[float, float]]:
        """Last point of current stroke, or None."""
        if not self._current_stroke:
            return None
        return self._current_stroke[-1]

    def start_stroke(self, x: float, y: float) -> None:
        self._current_stroke = [(x, y)]
        self._strokes.append(self._current_stroke)

    def add_point(self, x: float, y: float) -> None:
        if not self._current_stroke:
            return
        prev = self._current_stroke[-1]
        self._current_stroke.append((x, y))
        ix, iy = _inner_xy(self._move_dx, self._move_dy)
        self.canvas.create_line(
            ix + prev[0], iy + prev[1], ix + x, iy + y,
            fill=STROKE_COLOR, width=STROKE_WIDTH, capstyle="round", joinstyle="round",
        )

    def end_stroke(self) -> None:
        if len(self._current_stroke) == 1:
            x, y = self._current_stroke[0]
            r = max(1, STROKE_WIDTH)
            ix, iy = _inner_xy(self._move_dx, self._move_dy)
            self.canvas.create_oval(ix + x - r, iy + y - r, ix + x + r, iy + y + r, fill=STROKE_COLOR, outline=STROKE_COLOR)
        self._current_stroke = []

    def _draw_debug_box(self) -> None:
        """Draw or redraw the top-right black box with current position (screen + canvas)."""
        self.canvas.delete("debug")
        if self._screen_w <= 0 or self._screen_h <= 0:
            return
        pad = 8
        line_h = 18
        w = 240
        h = 2 * line_h + 3 * pad
        x1 = self._screen_w - w - pad
        y1 = pad
        x2 = self._screen_w - pad
        y2 = y1 + h
        self.canvas.create_rectangle(x1, y1, x2, y2, fill="#000000", outline="#444", width=1, tags=("debug",))
        if self._debug_pos is not None:
            sx, sy, cx, cy = self._debug_pos
            line1 = f"screen: {sx}, {sy}"
            line2 = f"canvas: {cx}, {cy}"
        else:
            line1 = "screen: —"
            line2 = "canvas: — (move to see)"
        self.canvas.create_text(
            x1 + w // 2, y1 + pad + line_h // 2,
            text=line1,
            fill="#ffffff",
            font=("Consolas", 10),
            tags=("debug",),
        )
        self.canvas.create_text(
            x1 + w // 2, y1 + pad + line_h + pad + line_h // 2,
            text=line2,
            fill="#ffffff",
            font=("Consolas", 10),
            tags=("debug",),
        )

    def update_debug_position(self, sx: int, sy: int, cx: int, cy: int) -> None:
        """Update the top-right position debug box (cursor = trackpad position on Windows)."""
        self._debug_pos = (sx, sy, cx, cy)
        self._draw_debug_box()

    def move_by(self, dx: int, dy: int) -> None:
        self._move_dx += dx
        self._move_dy += dy
        self._redraw()

    def bind_escape(self, callback) -> None:
        self.win.bind("<Escape>", lambda e: callback())
        self.canvas.bind("<Escape>", lambda e: callback())

    def bind_alt_arrows(self, on_move: callable) -> None:
        def make_handler(dx: int, dy: int):
            def handler(e):
                on_move(dx, dy)
                return "break"
            return handler
        for key, (dx, dy) in [
            ("<Alt-Up>", (0, -1)), ("<Alt-Down>", (0, 1)),
            ("<Alt-Left>", (-1, 0)), ("<Alt-Right>", (1, 0)),
            ("<Alt-w>", (0, -1)), ("<Alt-s>", (0, 1)),
            ("<Alt-a>", (-1, 0)), ("<Alt-d>", (1, 0)),
        ]:
            self.win.bind(key, make_handler(dx, dy))
            self.canvas.bind(key, make_handler(dx, dy))
