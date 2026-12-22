@echo off
rem MiniCode asztali app indito (Windows). Dupla klikk: megnyitja az app-ablakot.
rem A munkakonyvtar alapbol: %USERPROFILE%\MiniCode-workspace (ha nem letezik, letrehozza).
rem Extra kapcsolok atadhatok, pl.:  MiniCode.cmd --port 8787   vagy   MiniCode.cmd --root D:\projektek\sajat
setlocal
chcp 65001 >nul
set "MC_DIR=%~dp0"
set "MC_WORK=%USERPROFILE%\MiniCode-workspace"
if not exist "%MC_WORK%" mkdir "%MC_WORK%" >nul 2>&1
set "PYTHONPATH=%MC_DIR%;%PYTHONPATH%"
set "PY_CMD="
where py >nul 2>&1 && set "PY_CMD=py -3"
if not defined PY_CMD (
  where python >nul 2>&1 && set "PY_CMD=python"
)
if not defined PY_CMD (
  echo Nem talalom a Pythont. Telepitsd a Python 3.10 vagy ujabb verziot: https://www.python.org/downloads/
  echo Telepiteskor pipald be: "Add python.exe to PATH".
  pause
  exit /b 1
)
%PY_CMD% -m minicode --app --root "%MC_WORK%" %*
if errorlevel 1 pause
endlocal
