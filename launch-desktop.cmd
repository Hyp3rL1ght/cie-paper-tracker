@echo off
setlocal DisableDelayedExpansion
set "TRACKER_PAUSE_ON_ERROR=1"
"%~dp0start.cmd" --background %*
