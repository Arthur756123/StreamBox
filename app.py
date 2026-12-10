from __future__ import annotations

import os
import sys
from pathlib import Path

import webview

from backend import StreamBoxService
from web_server import start_server
from paths import default_cache_dir


class NativeBridge:
    """Only native OS interaction: folder picker and graceful app exit."""
    def __init__(self):
        # pywebview recursively inspects public js_api attributes. Keep its native
        # Window reference private to avoid walking WinForms AccessibilityObject.
        self._window = None
        self.fullscreen = False

    def select_folder(self):
        if self._window is None:
            return None
        try:
            result = self._window.create_file_dialog(webview.FOLDER_DIALOG, allow_multiple=False)
            return result[0] if result else None
        except Exception:
            return None

    def close_app(self):
        """Close the native StreamBox window from the in-app close control."""
        if self._window is not None:
            self._window.destroy()
        return True

    def set_fullscreen(self, enabled):
        """Toggle the native application window, not just the HTML video element."""
        enabled = bool(enabled)
        if self._window is None:
            return self.fullscreen
        if enabled != self.fullscreen:
            self._window.toggle_fullscreen()
            self.fullscreen = enabled
        return self.fullscreen


def resource_path(relative: str) -> Path:
    """Find bundled resources both in source mode and PyInstaller builds."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / relative



def main() -> int:
    # Do not add unsupported keys to webview.settings. The bridge exposes only
    # explicit methods and keeps the native Window reference private.
    service = StreamBoxService(cache_dir=default_cache_dir())
    bridge = NativeBridge()
    # WebView2 reads this variable when its Chromium environment is created.
    # Hardware acceleration is enabled by default; disabling it is useful for
    # older GPUs or remote-desktop sessions and requires an app restart.
    existing_args = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "")
    args = [arg for arg in existing_args.split() if arg.lower() != "--disable-gpu"]
    if not service.gpu_acceleration:
        args.append("--disable-gpu")
    if args:
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(args)
    else:
        os.environ.pop("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", None)
    web_root = resource_path("web")
    server, url = start_server(service, web_root)
    try:
        window = webview.create_window(
            "StreamBox", url, js_api=bridge, width=1440, height=920,
            min_size=(1000, 680), background_color="#080a10", text_select=False,
            fullscreen=True, frameless=True, easy_drag=False,
        )
        bridge._window = window
        # Cache cleanup and any HDD library scan run in the background. The
        # WebView can draw its animated splash screen immediately.
        service.start_startup()
        webview.start(gui="edgechromium", debug="--debug" in sys.argv, http_server=False)
    finally:
        server.shutdown()
        server.server_close()
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
