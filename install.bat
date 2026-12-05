@echo off
rem Sets up JammyVoice and adds it to the Start menu and desktop.
cd /d "%~dp0"
uv sync || goto :fail
uv run python scripts\install.py || goto :fail
pause
exit /b 0
:fail
echo.
echo Setup failed. If JammyVoice is running, quit it from the tray and try again.
pause
exit /b 1
