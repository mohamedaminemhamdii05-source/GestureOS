@echo off
rem Starts GestureOS. With options (e.g. run.bat --check) the output stays in this window.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run install.bat first / Lancez d'abord install.bat
    pause
    exit /b 1
)
if "%~1"=="" (
    start "" ".venv\Scripts\pythonw.exe" -m gestureos
) else (
    ".venv\Scripts\python.exe" -m gestureos %*
)
