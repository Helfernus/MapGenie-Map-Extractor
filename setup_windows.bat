@echo off
setlocal
cd /d "%~dp0"
set "SETUP_EXIT=0"
set "SETUP_NO_PAUSE="
if /i "%~1"=="--no-pause" set "SETUP_NO_PAUSE=1"
if not "%~1"=="" if not defined SETUP_NO_PAUSE (
    echo Usage: setup_windows.bat [--no-pause]
    set "SETUP_EXIT=2"
    goto finish
)

if exist ".venv\Scripts\python.exe" goto install
py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "SETUP_PYTHON=py -3"
    goto create_venv
)
python -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 (
    set "SETUP_PYTHON=python"
    goto create_venv
)
echo Python 3.11 or newer was not found. Install it with the Python launcher or add it to PATH.
set "SETUP_EXIT=1"
goto finish

:create_venv
echo Creating project environment in .venv...
%SETUP_PYTHON% -m venv ".venv"
if errorlevel 1 goto failed

:install
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo The existing .venv requires Python 3.11 or newer. Rename it and rerun setup.
    set "SETUP_EXIT=1"
    goto finish
)
echo Installing/updating Map Extractor dependencies in .venv...
".venv\Scripts\python.exe" -m pip install --upgrade -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "import requests, PIL, curl_cffi, tkinter; print('Dependencies OK; curl_cffi', curl_cffi.__version__)"
if errorlevel 1 goto failed
echo Setup complete. Run run_gui.bat or use .venv\Scripts\python.exe for CLI commands.
goto finish

:failed
echo Setup failed. Review the error above. For proxy certificate errors, configure pip with your trusted CA bundle.
set "SETUP_EXIT=1"

:finish
if not defined SETUP_NO_PAUSE pause
exit /b %SETUP_EXIT%
