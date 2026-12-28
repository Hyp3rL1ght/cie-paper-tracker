@echo off
call "%~dp0start.cmd" --stop %*
if errorlevel 1 (
    pause
    exit /b 1
)
