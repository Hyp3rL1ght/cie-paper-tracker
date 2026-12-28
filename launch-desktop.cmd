@echo off
call "%~dp0start.cmd" --background %*
if errorlevel 1 (
    pause
    exit /b 1
)
