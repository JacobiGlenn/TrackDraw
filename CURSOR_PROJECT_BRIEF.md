# TrackDraw — Cursor Project Brief

## What This App Does

TrackDraw is a **Python desktop application** that turns a laptop trackpad into a drawing tablet, similar to a Wacom. A rectangular "draw area" is displayed on screen. The trackpad surface maps **1:1** to that draw area — wherever your finger is on the trackpad, that is where the cursor (and therefore the drawn line) appears on screen. Lifting your finger ends the current stroke. Touching a new spot starts a new stroke from that exact spot — **not** from where the last stroke ended.

This is fundamentally different from normal mouse behavior. Normal mouse = relative delta movement. We want **absolute position mapping**: trackpad position → screen position inside the bounds.

---

## ⚠️ The Core Pitfall — Read This First

> **This is the single most common failure mode. Cursor will likely get this wrong by default.**

### The Problem: Delta-based vs. Absolute-based input

A normal mouse moves a cursor **relatively** — if you move the mouse 10px right, the cursor moves 10px right from wherever it currently is. This means:

- User draws stroke 1, lifts finger.
- User moves finger to a new spot on the trackpad.
- **Nothing happens** — the cursor did NOT teleport to the new finger position.
- User puts finger down and draws. The stroke starts from where stroke 1 ended.
- Result: Two strokes that look like one long connected line, or strokes that start from wrong positions.

### The Solution: Absolute Position Mapping

We must calculate the **absolute position of the finger on the trackpad** and map it to an absolute position inside the draw area. This means:

- Trackpad has a known coordinate range (e.g. `[0, 1920]` x-axis, `[0, 1080]` y-axis on Windows via raw input or `win32api`).
- Draw area has known pixel bounds on screen (top-left corner `(bx, by)`, width `bw`, height `bh`).
- Finger at trackpad position `(tx, ty)` → screen draw position:

```
screen_x = bx + (tx / trackpad_max_x) * bw
screen_y = by + (ty / trackpad_max_y) * bh
```

- **On every finger-down event**, teleport (`SetCursorPos`) to the mapped absolute position first, then begin drawing.
- **While dragging**, continuously remap absolute trackpad position → screen position.

### How to Detect Finger Lift vs. Finger Touch

On Windows with a standard trackpad using `ctypes` / `win32api`:
- Use **Raw Input** (`WM_INPUT`) with `HID` device registration to capture trackpad touch contact data directly (most reliable).
- Or use **WM_POINTER** / **WM_TOUCH** messages if the trackpad exposes touch events via the Windows pointer API.
- As a fallback: treat **left mouse button down** (`WM_LBUTTONDOWN`) as pen-down and **left mouse button up** (`WM_LBUTTONUP`) as pen-up. This works because trackpad tap-to-click or press simulates these.

**Do NOT rely solely on mouse move events** to detect pen-up/pen-down. Mouse move fires continuously and doesn't tell you if the finger is lifted.

---

## Platform & Stack

- **Python 3.10+** on **Windows 10/11**
- **UI:** `tkinter` (built-in, no install required) for the launcher popup and canvas
- **Input capture:** `ctypes` + `win32api` / `win32con` (from `pywin32`) for:
  - Getting raw trackpad/cursor position
  - `SetCursorPos` for teleporting cursor to mapped position
  - `ClipCursor` for confining cursor to draw area bounds
  - `ShowCursor(False)` to hide cursor inside draw area
- **Drawing:** `tkinter.Canvas` with line segments drawn between captured points
- **Packaging (later):** `PyInstaller` → single `.exe`

---

## App Flow

### 1. Boot / Launcher

- A small gray `tkinter` popup window appears (not fullscreen).
- Contains: app name, one-line instructions, and a **"Start Drawing"** button.
- No hotkeys, no tray icon required.

### 2. Drawing Mode

User clicks "Start Drawing":

- The launcher hides or stays in corner.
- A **draw area** (gray-bordered rectangle, `tkinter.Canvas`) appears on screen. Fixed size (e.g. 600×400px) centered on screen for the first version.
- Cursor is **confined to draw area** using `win32api.ClipCursor(rect)`.
- Cursor is **hidden** inside draw area using `ctypes.windll.user32.ShowCursor(False)`.
- Trackpad absolute position is polled or captured via hook.
- **Pen down (finger touch / left button down):** teleport cursor to mapped position, begin stroke.
- **Pen drag:** extend stroke continuously by mapping current trackpad position.
- **Pen up (finger lift / left button up):** end stroke. Do NOT connect the next stroke to this one.

### 3. Moving the Draw Area Bounds

The user can **reposition the draw area** on screen while in drawing mode:

- **`Alt + Arrow Keys`** (Up/Down/Left/Right) — move the draw area 10px in that direction.
- **`Alt + W/A/S/D`** — same, as an alternative.
- When moved, `ClipCursor` must be updated to the new bounds immediately.
- The canvas widget moves on screen accordingly (use `canvas.place(x=..., y=...)` or `root.geometry()`).

### 4. Exit Drawing Mode

- Press **`Esc`** → exit drawing mode.
- `ShowCursor(True)` to restore cursor visibility.
- `ClipCursor(None)` (pass `NULL`) to release cursor confinement.
- Launcher reappears (or app closes).

---

## Input Capture Architecture

### Recommended Approach: Low-Level Mouse Hook

Use `SetWindowsHookEx(WH_MOUSE_LL, ...)` via `ctypes` to install a global low-level mouse hook. This gives you:

- `WM_MOUSEMOVE` → current absolute screen coordinates of the cursor/trackpad
- `WM_LBUTTONDOWN` → pen down
- `WM_LBUTTONUP` → pen up

**Inside the hook callback:**

```python
def mouse_hook_proc(nCode, wParam, lParam):
    if nCode >= 0:
        data = ctypes.cast(lParam, POINTER(MSLLHOOKSTRUCT)).contents
        x, y = data.pt.x, data.pt.y  # absolute screen coords

        if wParam == WM_LBUTTONDOWN:
            # Map (x, y) to draw area → teleport cursor → begin stroke
            ...
        elif wParam == WM_MOUSEMOVE and pen_is_down:
            # Map (x, y) to draw area → extend stroke
            ...
        elif wParam == WM_LBUTTONUP:
            # End stroke
            ...
    return CallNextHookEx(...)
```

Run the Windows message loop (`GetMessage` / `PumpMessages`) in a **separate thread** so the tkinter main loop stays responsive.

### Trackpad Absolute Coordinate Range

The low-level mouse hook gives coordinates in **screen pixels** (absolute), not trackpad hardware units. So the mapping is:

- The user's trackpad naturally moves the cursor across the full screen.
- We define "trackpad full range" = full screen resolution (e.g. `0–1920`, `0–1080`).
- We map that full screen range → the draw area bounds.
- This means: finger at screen position `(sx, sy)` maps to draw area canvas position:

```
cx = (sx / screen_width) * canvas_width
cy = (sy / screen_height) * canvas_height
```

This achieves 1:1 tablet-style mapping.

---

## Common Pitfalls & How to Avoid Them

| Pitfall | Why it happens | Fix |
|---|---|---|
| Strokes connect across finger lifts | Delta movement, no reset on pen-down | On `WM_LBUTTONDOWN`, start a **new stroke** — do not connect to previous point |
| Cursor snaps to top-left on finger down | `ClipCursor` or `SetCursorPos` called wrong | Call `SetCursorPos` to mapped position **before** starting stroke |
| Drawing feels laggy | Hook running on main thread, blocking tkinter | Run message loop in a **daemon thread**; use `root.after()` or a `queue` to push draw commands to tkinter |
| Cursor visible while drawing | `ShowCursor` not called or called once | Call `ShowCursor(False)` and ensure it sticks; it uses a counter internally — may need multiple calls |
| Cursor escapes draw area | `ClipCursor` not called or rect is wrong | Call `ClipCursor` with the correct **screen** rect (not canvas-relative coords) |
| Bounds move but cursor still clipped to old rect | `ClipCursor` not updated after move | On every `Alt+Arrow` move, immediately call `ClipCursor` with new rect |
| App freezes | tkinter called from wrong thread | **Never** call tkinter canvas methods from the hook thread — use `queue` + `root.after(10, pump_queue)` |
| Hook not receiving events | Hook installed but message loop not running | Must call `GetMessage`/`PumpMessages` in same thread as `SetWindowsHookEx` |

---

## File Structure

```
trackdraw/
├── main.py           # Entry point — launches tkinter launcher window
├── app.py            # Main app logic, drawing mode, canvas management
├── input_hook.py     # Windows low-level mouse hook, runs in thread
├── draw_area.py      # Draw area widget, canvas, stroke rendering
├── config.py         # Constants: default canvas size, move step size, colors
└── requirements.txt  # pywin32, pyinstaller (for packaging)
```

---

## First Version Scope (MVP)

- [ ] Launcher popup with "Start Drawing" button
- [ ] Fixed-size draw area canvas (e.g. 600×400, centered)
- [ ] Low-level mouse hook in background thread
- [ ] Absolute position mapping: screen coords → canvas coords
- [ ] Pen down = new stroke begins at mapped position
- [ ] Pen drag = stroke extends
- [ ] Pen up = stroke ends
- [ ] Cursor hidden and clipped to canvas while in drawing mode
- [ ] `Alt + Arrow` / `Alt + WASD` to move draw area
- [ ] `Esc` to exit drawing mode and restore cursor

---

## Out of Scope for MVP

- Color picker, pen size, undo, save
- Multi-cell grid
- Fullscreen mode
- Packaging to `.exe`
- Pressure sensitivity
