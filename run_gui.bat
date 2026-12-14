@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project environment not found. Run setup_windows.bat first.
    pause
    exit /b 1
)
".vent\Scripts\python.exe" gui.py
set "GUI_EXIT=%ERRORLEVEL%"
if not "%GUI_EXIT%"=="0" pause
exit /b %GUI_EXIT%
