@echo off
rem Starts the GTA VI Launcher (needs Python 3 from python.org).
cd /d "%~dp0launcher"
where pyw >nul 2>nul && (start "" pyw -3 launcher.py & exit /b 0)
where pythonw >nul 2>nul && (start "" pythonw launcher.py & exit /b 0)
echo.
echo Python 3 is needed to run the launcher, and it is not installed.
echo.
echo Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"),
echo or open a Command Prompt and run:   winget install Python.Python.3.13
echo Then double-click "Start GTA VI.cmd" again.
echo.
pause
