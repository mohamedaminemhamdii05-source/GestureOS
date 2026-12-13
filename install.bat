@echo off
rem Installs GestureOS in a private environment (.venv) next to this file.
setlocal
cd /d "%~dp0"
set "PY="
for %%V in (3.11 3.12) do if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
)
if not defined PY (
    python -c "import sys; sys.exit(sys.version_info[:2] not in ((3, 11), (3, 12)))" >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo Python 3.11 or 3.12 ^(64-bit^) is required: https://www.python.org/downloads/
    echo Python 3.11 ou 3.12 ^(64 bits^) est requis.
    goto :failed
)
echo Creating the environment / Creation de l'environnement...
%PY% -m venv .venv || goto :failed
echo Installing / Installation ^(about 1 GB, a few minutes^)...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :failed
echo.
".venv\Scripts\python.exe" -m gestureos --check
echo.
echo Done. Start GestureOS with run.bat / Termine. Lancez GestureOS avec run.bat
if not defined GESTUREOS_NO_PAUSE pause
exit /b 0

:failed
echo.
echo Installation failed / Echec de l'installation.
if not defined GESTUREOS_NO_PAUSE pause
exit /b 1
