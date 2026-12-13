@echo off
rem Builds dist\GestureOS\GestureOS.exe (no Python needed on the target PC).
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run install.bat first / Lancez d'abord install.bat
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-dev.txt || exit /b 1
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean packaging\gestureos.spec || exit /b 1
dist\GestureOS\GestureOS-cli.exe --check
