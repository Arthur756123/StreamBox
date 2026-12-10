@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title StreamBox - Single EXE bouwen
set "PY=%~dp0.venv\Scripts\python.exe"
set "LOG=%~dp0build-single-exe.log"
if not exist "%PY%" (
  echo FOUT: Start eerst install.bat.
  pause
  exit /b 1
)
>"%LOG%" echo StreamBox x0.3.3 single-file build - %DATE% %TIME%
"%PY%" -m pip install --upgrade -r requirements.txt -r requirements-build.txt pyinstaller pytest >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
"%PY%" -m pytest -q >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
if exist build rmdir /s /q build
"%PY%" -m PyInstaller --noconfirm --clean --windowed --onefile --name StreamBox --icon "assets\streambox.ico" --version-file "assets\version_info.txt" --add-data "web;web" --collect-all webview --collect-all pythonnet --collect-all zeroconf --hidden-import clr --hidden-import pythonnet --hidden-import webview._pythonnet --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms app.py >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
if not exist "dist\StreamBox.exe" goto :failed
echo.
echo Single EXE gemaakt: dist\StreamBox.exe
echo Test deze build grondig voordat je ze verspreidt.
echo Logbestand: %LOG%
pause
exit /b 0
:failed
echo BUILD MISLUKT. Laatste logregels:
if exist "%LOG%" powershell -NoProfile -Command "Get-Content -LiteralPath '%LOG%' -Tail 45"
echo Volledig logbestand: "%LOG%"
pause
exit /b 1
