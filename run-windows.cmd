@echo off
rem Start Paper League. The first run builds the app's own Python environment under %LOCALAPPDATA%,
rem outside any synced folder, and installs what requirements.txt lists.
setlocal
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
set "VENV=%LOCALAPPDATA%\PaperLeague\venv"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
fc /b requirements.txt "%VENV%\requirements.txt" >nul 2>nul
if errorlevel 1 call :prepare
if exist "%VENV%\Scripts\python.exe" (
  "%VENV%\Scripts\python.exe" -B arena.py %*
) else (
  %PY% -B arena.py %*
)
if errorlevel 1 (
  echo Paper League requires Python 3.9 or later.
  pause
)
exit /b

:prepare
echo Paper League: preparing its Python environment. This happens once.
if exist "%VENV%\Scripts\python.exe" goto install
%PY% -m venv "%VENV%"
if errorlevel 1 goto failed
:install
"%VENV%\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
copy /y requirements.txt "%VENV%\requirements.txt" >nul
exit /b 0
:failed
echo Paper League: could not install the packages. PDF analysis stays off until a later start succeeds.
exit /b 0
