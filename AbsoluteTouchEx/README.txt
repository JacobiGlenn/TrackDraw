Put the AbsoluteTouchEx files here:
  - atloader.exe
  - atdll.dll

Option 1 - Download from: https://github.com/apsun/AbsoluteTouchEx/releases

Option 2 - Install from terminal (run from project root):
  powershell -ExecutionPolicy Bypass -File scripts/install-absolutetouchex.ps1

Use the same bitness as your Python (x64 for 64-bit Python, x86 for 32-bit).
Check with: python -c "import struct; print(64 if struct.calcsize('P')*8==64 else 32)"

Then run TrackDraw from the project root with:
  "Run with AbsoluteTouchEx.bat"
