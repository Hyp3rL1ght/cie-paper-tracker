@echo off
setlocal DisableDelayedExpansion
"%~dp0runtime\python.exe" -B -u "%~dp0app\windows_runtime.py" %*
exit /b %ERRORLEVEL%
