@echo off
rem Windows build: run from the project root. Needs Python 3.9+ (py launcher) and optionally Inno Setup 6.
cd /d "%~dp0\.."
chcp 65001 >nul
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe py -3 -m venv .venv || goto :fail
.venv\Scripts\python -m pip install -q --only-binary :all: -r requirements/base.txt -r requirements/build.txt -c packaging\constraints.txt || goto :fail
.venv\Scripts\python packaging\build_win.py || goto :fail
echo.
echo Build finished. See the dist folder.
pause
exit /b 0
:fail
echo Build FAILED.
pause
exit /b 1
