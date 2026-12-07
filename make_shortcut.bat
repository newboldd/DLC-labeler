@echo off
REM Double-click this to put a DLC Labeler shortcut on the desktop and in
REM the Start menu, with the app icon, ready to pin to the taskbar.
REM It is scripts\make_shortcut.ps1 that does the work (see there).
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\make_shortcut.ps1"
echo.
pause
