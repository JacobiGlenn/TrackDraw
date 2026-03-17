# main.py ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
# Entry point: launch the TrackDraw application (launcher + drawing mode).
# Run with: python main.py
# For 1:1 trackpad: run "Run with AbsoluteTouchEx.bat" instead.

from __future__ import annotations

from app import TrackDrawApp


def main() -> None:
    app = TrackDrawApp()
    app.run()


if __name__ == "__main__":
    main()
