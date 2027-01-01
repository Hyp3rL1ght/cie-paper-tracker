@echo off
setlocal DisableDelayedExpansion
if not exist "%~dp0.venv\Scripts\python.exe" (
    >&2 echo Run py -3 desktop.py setup from the repository first.
    set "tracker_exit=1"
    goto done
)
"%~dp0.venv\Scripts\python.exe" "%~dp0desktop.py" start %*
set "tracker_exit=%errorlevel%"
:done
if not "%tracker_exit%"=="0" if defined TRACKER_PAUSE_ON_ERROR pause
exit /b %tracker_exit%
