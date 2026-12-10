De buildscripts installeren ook de build/test-afhankelijkheden uit `requirements-build.txt` (waaronder Pillow voor de ICO-test).

# StreamBox x0.3.3 — Building the Windows EXE

The Inno Setup installer builder has been intentionally omitted. Use the two separate `.bat` scripts.

## Recommended: folder version

1. Extract the full ZIP archive.
2. Run `install.bat` to install the virtual environment and required packages.
3. Run `build_exe.bat`.
4. Wait until pytest succeeds and PyInstaller has built the app.
5. Run `dist\StreamBox\StreamBox.exe`.

When distributing, copy the entire `dist\StreamBox` folder, including `_internal`, not just the EXE.

## Optional: single EXE

Run `build_single_exe.bat`. The result is located in `dist\StreamBox.exe`. A one-file build extracts the bundled files into a temporary folder on startup and can therefore start more slowly. Prefer the folder version.

## Tests and logs

Both scripts run `pytest` before the PyInstaller build. If a single test fails, they stop automatically. Refer to `build-exe.log` or `build-single-exe.log`.

The browser portal is located under `web\browser` and is included via `--add-data "web;web"`. The mDNS host advertisement uses `zeroconf==0.151.5` in `requirements.txt` and is collected by PyInstaller.

Microsoft Edge WebView2 Runtime is required for the native desktop app. For the browser portal on a TV or phone, only a suitable browser with HTML5 video is required.

A self-built, unsigned EXE may be warned about or blocked by Smart App Control or SmartScreen. A product name or icon is not a code signature. Use a valid Authenticode certificate if you want to display a trusted publisher.


The build scripts also install the build/test dependencies from `requirements-build.txt` (including Pillow for the ICO test).