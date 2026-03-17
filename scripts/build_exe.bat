@echo off
REM Build TrackDraw.exe so "Run with AbsoluteTouchEx.bat" can launch it for 1:1 trackpad.
REM Requires: pip install pyinstaller

cd /d "%~dp0\.."
if not exist "main.py" (
    echo Run this from the TrackDraw project folder.
    pause
    exit /b 1
)

pip install pyinstaller --quiet
REM Use --onedir so Python DLL loads reliably when run under AbsoluteTouchEx (onefile often fails with "Failed to load Python DLL")
python -m PyInstaller --onedir --windowed --name TrackDraw --clean main.py
if %ERRORLEVEL% neq 0 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Built: dist\TrackDraw\TrackDraw.exe
echo Now "Run with AbsoluteTouchEx.bat" will use it for 1:1 trackpad.
pause
