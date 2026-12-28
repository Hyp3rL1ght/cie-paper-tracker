@echo off
setlocal
if not exist "%~dp0.venv\Scripts\python.exe" (
    >&2 echo Run py -3 desktop.py setup from the repository first.
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" "%~dp0desktop.py" start %*
exit /b %errorlevel%
