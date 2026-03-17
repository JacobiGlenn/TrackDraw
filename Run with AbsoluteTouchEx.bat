@echo off
REM Run TrackDraw through AbsoluteTouchEx for 1:1 trackpad mapping.
REM Requires: AbsoluteTouchEx\atloader.exe + atdll.dll, and dist\TrackDraw.exe (build with scripts\build_exe.bat).

cd /d "%~dp0"

if not exist "AbsoluteTouchEx\atloader.exe" (
    echo AbsoluteTouchEx not found. Put atloader.exe and atdll.dll in the AbsoluteTouchEx folder.
    pause
    exit /b 1
)

REM Atloader only launches one .exe. Build once with: scripts\build_exe.bat
REM Prefer onedir build (dist\TrackDraw\TrackDraw.exe); fallback to onefile (dist\TrackDraw.exe)
if exist "dist\TrackDraw\TrackDraw.exe" (
    AbsoluteTouchEx\atloader.exe "%~dp0dist\TrackDraw\TrackDraw.exe"
) else if exist "dist\TrackDraw.exe" (
    AbsoluteTouchEx\atloader.exe "%~dp0dist\TrackDraw.exe"
) else (
    echo For 1:1 trackpad, build the exe first:
    echo   scripts\build_exe.bat
    echo.
    echo Then run this batch file again. Or run "python main.py" for normal mode.
    pause
    exit /b 1
)
