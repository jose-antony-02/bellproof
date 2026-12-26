@echo off
rem Double-click me. Keep the window open while you use Bellproof.
title Bellproof
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m bellproof %* & goto end)
where python >nul 2>nul && (python -m bellproof %* & goto end)
echo Python is not installed. Get it from python.org, then double-click me again.
:end
pause
