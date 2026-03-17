# config.py
# Application constants: one trackpad-sized box, top-left, low opacity so you see text behind.

# Draw area: one box, about trackpad size, in top-left of screen.
DRAW_AREA_WIDTH = 320
DRAW_AREA_HEIGHT = 200
DRAW_AREA_OFFSET_X = 16
DRAW_AREA_OFFSET_Y = 16
# Fullscreen overlay transparency (low = see text behind).
OVERLAY_ALPHA = 0.25

# Move step in pixels when user presses Alt+Arrow or Alt+WASD.
MOVE_STEP_PX = 10

# Launcher window size (wide enough for wrapped text).
LAUNCHER_WIDTH = 420
LAUNCHER_HEIGHT = 280

# Draw area: gray outline, low-opacity gray fill so you see text behind (global text drawing).
DRAW_AREA_BORDER_COLOR = "#606060"
DRAW_AREA_BORDER_WIDTH = 2
DRAW_AREA_BG_COLOR = "#c0c0c0"

# Stroke color (MVP: single color).
STROKE_COLOR = "#000000"
STROKE_WIDTH = 2

# HID trackpad Y axis (only when not using saved calibration). False = pad top -> canvas top. True = pad bottom -> canvas top. Use Calibrate in-app to fix mapping.
HID_Y_FLIP = False
