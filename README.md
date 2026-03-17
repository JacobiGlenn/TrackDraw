# TrackDraw

Turn your laptop trackpad into a drawing tablet (Wacom-style). Absolute position mapping: finger position on trackpad = draw position on screen.

## Run

```bash
python main.py
```

Requires **Windows 10/11** and **Python 3.10+**. Uses only the standard library (tkinter + ctypes for Win32).

### 1:1 trackpad mapping (e.g. Lenovo Legion / I2C touchpad)

Build the exe once with **`scripts\build_exe.bat`** so the batch file can launch it.

If the cursor or drawing don’t match your finger (no WM_INPUT on your driver):

1. Download **AbsoluteTouchEx** (or install via terminal, see below) and put **atloader.exe** and **atdll.dll** in the project’s `AbsoluteTouchEx` folder.
2. Build once: **`scripts\build_exe.bat`** (needs `pip install pyinstaller`). Creates `dist\TrackDraw.exe`.
3. Run **`Run with AbsoluteTouchEx.bat`** or the green button; then **Shift+F6** and **Shift+F7** in the app.

## Usage

1. Click **Start Drawing** in the launcher.
2. Draw area appears (gray border). Cursor is confined and hidden; trackpad maps 1:1 to the area.
3. **Left button down** = start stroke at current position. **Drag** = extend stroke. **Left button up** = end stroke.
4. **Alt + Arrow keys** or **Alt + W/A/S/D** — move the draw area 10 px.
5. **Esc** — exit drawing mode and restore cursor.

## Project layout

- `main.py` — Entry point.
- `app.py` — Launcher and drawing mode; pumps hook event queue.
- `input_hook.py` — Low-level mouse hook (thread); `ClipCursor`, `ShowCursor`, `SetCursorPos`.
- `draw_area.py` — Tkinter canvas and stroke rendering.
- `config.py` — Constants (sizes, colors, step).
- `CURSOR_PROJECT_BRIEF.md` — Full specification.
