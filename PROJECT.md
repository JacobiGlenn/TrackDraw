# TrackDraw — Project description

**Read this, tweak it, then we restart the implementation.**

---

## What the app is

TrackDraw turns your **laptop trackpad into a drawing tablet** (like a Wacom). You don’t “move a mouse” — you draw by touching the trackpad. The draw area on screen behaves like the tablet surface: **same size and shape, 1:1 mapping**. Touch a spot on the trackpad → that spot on the draw area. Lift your finger → stop drawing.

- **No hotkeys.** You start and stop drawing with a **“Start drawing”** button (and an “Exit” or “Stop” to leave drawing mode). No global hotkey, no tray required for toggling.
- **Drawing tablet behavior:**  
  - **Pen down** (finger on trackpad, button held or contact) = draw.  
  - **Pen up** (finger lifted) = stop drawing.  
  One stroke per “touch–drag–lift”.
- **Draw area = trackpad mapping:**  
  The on-screen draw area (the “gray box” or cell) is the **same logical size** as the trackpad:  
  - Top-left of trackpad = top-left of the box.  
  - Bottom-right of trackpad = bottom-right of the box.  
  - Middle of trackpad = middle of the box.  
  So if you imagine the trackpad as a grid (e.g. 10×10) and the box as the same grid, touching squares (2,2), (2,3), (2,4) on the trackpad draws on those same squares in the box.
- **Cursor in draw mode:**  
  While drawing, the system cursor is **bound to the draw area** and **invisible**. You are not “moving a cursor” — you’re touching a point on the trackpad and that point is where the line is drawn. The cursor does not wander or snap to top-left; it stays at the current draw point (or is hidden).
- **Exit drawing:**  
  A clear way to leave drawing mode (e.g. “Exit” or “Stop drawing” button). Esc can also exit. No reliance on hotkeys or tray.

---

## Core behavior (summary)

1. **Launch**  
   App opens. User sees a simple launcher with a **“Start drawing”** button (and maybe app title / short instructions). No hotkey is mentioned or required.

2. **Start drawing**  
   User clicks **“Start drawing”**.  
   - Full-screen drawing mode starts.  
   - A **draw area** (e.g. one gray-outlined box, or a grid of cells) is shown.  
   - Cursor is **confined to the draw area** (and optionally toolbar) and **hidden** in the draw area.  
   - Trackpad is now in **1:1 mapping** with that draw area: touch position on trackpad = draw position in the box.  
   - **Finger down + move** = draw a line. **Finger up** = end that stroke. Same as a drawing tablet.

3. **While drawing**  
   - Draw only when the user is “pen down” (e.g. left mouse button held, or primary touch contact).  
   - Lift finger / release button = stop drawing (end stroke).  
   - Optional: toolbar for colors, pen size, undo, save, and an **“Exit”** (or “Stop drawing”) button.  
   - Optional: switch between pen and eraser (e.g. click or toolbar).  
   - Optional: multiple “cells” or regions (e.g. 3×N grid) and a way to move between them (e.g. Ctrl+arrows or buttons).  

4. **Exit drawing**  
   User clicks **“Exit”** (or “Stop drawing”) or presses Esc.  
   - Drawing mode ends.  
   - Cursor is unbound and visible again.  
   - Launcher or main window returns. No hotkey needed.

---

## What we are *not* doing

- **No global hotkey** to toggle drawing (no “Right Alt twice”, no “Ctrl+Shift+Alt+D”, no tray-only toggle). Start = button. Stop = button or Esc.
- **No “move the cursor around”** in draw mode — cursor is bound and hidden; input is **position on trackpad → position in draw box**.
- **No cursor stuck at top-left** or snapping back when the user lifts their finger; behavior should match a real drawing tablet.

---

## Technical notes (for when we rebuild)

- **Platform:** Windows (laptop). Single primary screen; no multi-monitor requirement.
- **Input:** Trackpad (and possibly mouse). Drawing only when “pen down” (e.g. left button held). 1:1 mapping from trackpad space to draw-area space (absolute or delta-based so that trackpad bounds = box bounds).
- **UI:** Launcher with “Start drawing”; full-screen or full-area drawing view with draw box(es); optional toolbar (colors, size, undo, save, Exit). No hotkey UI.
- **Build:** Can be a single executable (e.g. PyInstaller) later; not required for first version.

---

## Your tweaks

Edit this file to add, remove, or change anything so it matches exactly what you want. Once you’re happy with the description, we’ll restart the project from here.
