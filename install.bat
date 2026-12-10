@echo off
setlocal EnableExtensions
title StreamBox - Installatie
cd /d "%~dp0"

set "LOG=%~dp0install.log"
set "PYEXE="
set "PYARGS="

echo ============================================================
echo  StreamBox - installatie
echo  Logbestand: "%LOG%"
echo ============================================================
echo.

rem Zoek eerst de officiele Python Launcher, daarna python.exe.
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
    if not errorlevel 1 (
        set "PYEXE=py"
        set "PYARGS=-3"
    )
)

if not defined PYEXE (
    where python >nul 2>nul
    if not errorlevel 1 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
        if not errorlevel 1 set "PYEXE=python"
    )
)

if not defined PYEXE (
    echo FOUT: Python 3.10 of nieuwer is niet gevonden.
    echo Installeer Python 3.10+ vanaf https://www.python.org/downloads/windows/
    echo Vink tijdens installatie 'Add python.exe to PATH' aan.
    goto :failed
)

>"%LOG%" echo StreamBox installatie - %DATE% %TIME%
echo Python gevonden:
%PYEXE% %PYARGS% --version
if errorlevel 1 goto :failed

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo Virtuele Python-omgeving aanmaken...
    %PYEXE% %PYARGS% -m venv .venv >>"%LOG%" 2>&1
    if errorlevel 1 goto :failed
)

if not exist ".venv\Scripts\python.exe" (
    echo FOUT: de virtuele omgeving is niet aangemaakt.
    goto :failed
)

echo.
echo Benodigde onderdelen installeren. Dit kan even duren...
echo Uitvoer wordt opgeslagen in install.log.
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

".venv\Scripts\python.exe" -c "import webview; print('pywebview import OK')" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

echo.
echo ============================================================
echo  Installatie voltooid!
echo  Start StreamBox met launch.bat.
echo ============================================================
echo.
pause
exit /b 0

:failed
echo.
echo ============================================================
echo  INSTALLATIE MISLUKT
if exist "%LOG%" (
    echo.
    echo Laatste logregels:
    powershell -NoProfile -Command "Get-Content -LiteralPath '%LOG%' -Tail 35" 2>nul
    echo.
    echo Volledig logbestand: "%LOG%"
)
echo.
echo Maak een screenshot van dit venster of stuur install.log door.
echo ============================================================
echo.
pause
exit /b 1
