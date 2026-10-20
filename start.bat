@echo off
rem Run from source. Optional: set READ_SCREEN_PYTHON to a specific interpreter path.
setlocal
cd /d "%~dp0"
set "PYW=%READ_SCREEN_PYTHON%"
if not defined PYW set "PYW=pythonw"
start "" "%PYW%" "%~dp0main.py"
endlocal
