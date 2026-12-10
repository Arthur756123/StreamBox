@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title StreamBox - EXE bouwen

set "PY=%~dp0.venv\Scripts\python.exe"
set "LOG=%~dp0build-exe.log"

if not exist "%PY%" (
  echo FOUT: Python omgeving ontbreekt.
  echo Start eerst install.bat en probeer daarna opnieuw.
  pause
  exit /b 1
)

>"%LOG%" echo StreamBox x0.3.3 EXE build - %DATE% %TIME%
echo Build- en testafhankelijkheden installeren (inclusief Pillow voor de ICO-test)...
"%PY%" -m pip install --upgrade -r requirements.txt -r requirements-build.txt pyinstaller pytest >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

echo Tests uitvoeren...
"%PY%" -m pytest -q >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

echo Oude buildbestanden opruimen...
if exist build rmdir /s /q build
if exist dist\StreamBox rmdir /s /q dist\StreamBox

 echo Windows-app bouwen...
"%PY%" -m PyInstaller --noconfirm --clean --windowed --onedir --name StreamBox --icon "assets\streambox.ico" --version-file "assets\version_info.txt" --contents-directory _internal --add-data "web;web" --collect-all webview --collect-all pythonnet --collect-all zeroconf --hidden-import clr --hidden-import pythonnet --hidden-import webview._pythonnet --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms app.py >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

if not exist "dist\StreamBox\StreamBox.exe" goto :failed

echo.
echo ============================================================
echo  BUILD GESLAAGD
echo  Start: dist\StreamBox\StreamBox.exe
echo  Kopieer de HELE map dist\StreamBox wanneer je wilt delen.
echo  Details: build-exe.log
echo ============================================================
echo.
pause
exit /b 0

:failed
echo.
echo ============================================================
echo  BUILD MISLUKT - laatste logregels:
if exist "%LOG%" powershell -NoProfile -Command "Get-Content -LiteralPath '%LOG%' -Tail 45"
echo.
echo Volledig logbestand: "%LOG%"
echo ============================================================
echo.
pause
exit /b 1
