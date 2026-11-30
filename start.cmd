@echo off
cd /d "%~dp0"
python larp.py %*
if errorlevel 1 pause
