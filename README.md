# StreamBox
StreamBox is a local Windows media library with a WebView2 UI, HTML5 video player, and optional local browser portal for TVs, phones, and tablets. Supports movies, series, and other media, watch progress, subtitles, and LAN/mDNS streaming without transcoding.

# StreamBox x0.3.3

StreamBox is a local media library for Windows with a WebView2 interface, HTML5 video player, and an optional browser portal for TVs, phones, and tablets.

## New in x0.3.3

- English is the default language; Dutch can be selected in Settings. The language choice applies to the desktop app and the local browser portal.
- Browser portal shows the same library structure: Movies, Series with seasons and episodes, and Other media with genres and creators.
- Real posters, episode thumbnails, genre and creator images, and video duration badges are used when present in the library.
- Browser portal includes Continue Watching, Recently Watched, My List, search, quality selection, subtitles, external SRT/VTT subtitles, and random video on the creator page.
- Audio track selection is visible when the browser being used provides `HTMLMediaElement.audioTracks`. Many smart TV browsers do not provide this API; in that case, the control remains hidden.
- Mouse and player controls disappear after 2.6 seconds of inactivity, even when the video is paused.
- Settings are organized by category and include a search field. The settings content is vertically scrollable.
- Configurable GPU acceleration (change takes effect after restart) and default playback resolution.
- The StreamBox app icon has been rebuilt with a clear white S across all ICO resolutions.
- The home page shows only genre cards for Other media; videos are only shown on the creator page.
- The EXE installer builder is not included. Use the separate `.bat` build scripts.

## Installation from source

1. Extract the full ZIP into its own folder.
2. Run `install.bat` (Python 3.10+ required).
3. Run `launch.bat`.
4. Open Settings and select the root folder containing `Films`/`Movies`, `Series`, and `Andere media`/`Other media`.

The scanner continues to recognize both `Andere media` and `Other media`, so existing libraries do not need to be renamed.

## Building the EXE

Recommended folder version:

1. Run `install.bat`.
2. Run `build_exe.bat`.
3. The app is placed in `dist\StreamBox\StreamBox.exe`. Copy the full `dist\StreamBox` folder, including `_internal`, to use the app on another Windows computer.

Optional: `build_single_exe.bat` builds a single file `dist\StreamBox.exe`. A one-file build usually starts more slowly because embedded files are extracted to a temporary folder on every launch. The folder version is recommended.

Both build scripts run the full pytest suite first and stop on a test failure. Logs are located in `build-exe.log` or `build-single-exe.log`.

## Browser sharing

1. Start StreamBox on the PC where the media files are stored.
2. Open Settings → Network and enable **Browser access (TV, phone, tablet)**.
3. Save the settings.
4. Open the displayed address on the other device. Try `http://streambox.local`; use the numeric IP address as an alternative.
5. Both devices must be on the same trusted private network. Guest Wi-Fi, client isolation, or a VPN can block local access.

The browser portal is intended for viewing only. It cannot manage local media files or change settings. Watch progress can be saved on the host computer. Videos are streamed directly; no full media copy is downloaded to the viewing device.

## Browser and codec limitations

- Browser sharing is disabled by default. If you enable it, any device that can reach your private network can view the shared catalog and streams. There is no user login, TLS, or device pairing. Only enable this on your trusted home network and do not set up port forwarding.
- `streambox.local` uses mDNS/Bonjour. Not every smart TV operating system resolves `.local`; in that case, use the displayed IP address and port.
- The host tries TCP port 80, then 8765, and then a free port.
- The browser must support the video codec format itself. H.264 video with AAC audio in MP4 generally has broad support. StreamBox does not transcode.
- Support for external subtitles depends on the browser and file format. The browser portal can load SRT/VTT as external subtitles. Audio track selection is only available if the browser supports the audio tracks API.
- Windows Firewall must allow incoming connections on the private network. The server is only active when Browser sharing is enabled.

## Settings and data

- The default language is English; Dutch is available as a language option.
- The default resolution can be set to highest available, automatic, or a chosen maximum.
- GPU acceleration is enabled by default; changing it requires a restart.
- The temporary cache is disabled by default. The configured cache limit remains in effect when you enable cache.
- Watch history and settings are stored separately from the program folder in `%APPDATA%\StreamBox`.
- The optional cache is located in `%LOCALAPPDATA%\StreamBox\cache`.
- StreamBox does not modify or move your original media files.


See also `RELEASE_NOTES_x0.3.3_EN.md` for the changes in this release.

## x0.3.3 — EXE build and browser player
- The browser video player now has a visible **Back to library** button in the top-left corner. The button disappears together with the player controls after inactivity.
- The close button in the top-right corner is now also visible when the controls are active.
- `build_exe.bat` and `build_single_exe.bat` now install `requirements-build.txt` before the tests. This file contains Pillow, which is used by the ICO validation test.
- Pillow is only a build/test dependency and is not installed by `install.bat` for everyday use.
- All version numbers, including the Windows EXE file metadata, have been updated to x0.3.3.
