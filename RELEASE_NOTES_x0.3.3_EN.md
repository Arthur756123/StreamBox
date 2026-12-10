# StreamBox x0.3.3 — EXE build and browser player

## Fixed
- The EXE build now installs the build/test dependencies from `requirements-build.txt` in advance, including Pillow for the ICO validation test.
- The normal StreamBox installation remains free of Pillow as a runtime dependency.
- The browser portal now has an explicit **Back to library** button in the top-left corner of the player.
- The close button in the top-right corner and the back button appear as soon as the player controls are visible and disappear together with the controls after inactivity.
- The browser back button also cleanly exits fullscreen and returns the viewer to the library.
- All visible version details, API version, Windows file metadata, and build documentation have been updated to x0.3.3.

## Building
1. Run `install.bat` (for the runtime dependencies).
2. Run `build_exe.bat` for the folder version or `build_single_exe.bat` for a single file.
3. Both build scripts now also install `requirements-build.txt` before the tests.