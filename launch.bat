@echo off
setlocal EnableExtensions
 title StreamBox
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo StreamBox is nog niet geinstalleerd.
    echo Start eerst install.bat en controleer eventuele foutmeldingen.
    echo.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 (
    echo.
    echo StreamBox is gestopt met een fout.
    echo Controleer of Microsoft Edge WebView2 Runtime is geinstalleerd.
    echo.
    pause
)
