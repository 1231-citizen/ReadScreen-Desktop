@echo off
rem Build the Windows exe. Requires PyInstaller in the active Python env.
rem Optional: set READ_SCREEN_PYTHON to a specific interpreter path.
setlocal
cd /d "%~dp0"
set "PY=%READ_SCREEN_PYTHON%"
if not defined PY set "PY=python"
"%PY%" -m PyInstaller --noconfirm --clean read_screen.spec
if errorlevel 1 exit /b 1
echo.
echo Built: dist\ReadScreenDir\ReadScreen.exe
endlocal
