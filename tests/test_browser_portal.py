import json
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import pytest

from backend import StreamBoxService
from database import Database
from web_server import BrowserShareHost, StreamBoxHTTPServer


def touch(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def make_service(tmp_path):
    root = tmp_path / "Media"
    video = root / "Films" / "Browser Demo" / "1080p" / "Browser Demo.mp4"
    poster = root / "Films" / "Browser Demo" / "poster.png"
    touch(video, b"0123456789abcdefghijklmnopqrstuvwxyz" * 32)
    touch(poster, b"poster-image")
    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    service.set_library(root)
    return service, video, poster


def test_browser_sharing_is_separate_and_opt_in(tmp_path):
    service, _, _ = make_service(tmp_path)
    try:
        assert service.state()["browserShare"]["enabled"] is False
        with pytest.raises(PermissionError):
            service.browser_catalog()
        service.set_browser_sharing(True)
        assert service.browser_sharing_enabled is True
        assert service.browser_catalog()["items"]
        service.set_browser_sharing(False)
        with pytest.raises(PermissionError):
            service.browser_catalog()
    finally:
        service.close()


def test_browser_portal_serves_read_only_catalog_assets_and_byte_ranges(tmp_path):
    service, video, poster = make_service(tmp_path)
    web_root = Path(__file__).resolve().parents[1] / "web"
    portal_root = web_root / "browser"
    service.set_browser_sharing(True)
    server = StreamBoxHTTPServer(
        ("127.0.0.1", 0), service, web_root,
        portal_root=portal_root, browser_portal=True,
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urlopen(base + "/") as response:
            assert response.status == 200
            assert b"STREAMBOX" in response.read()
        with urlopen(base + "/portal.css") as response:
            assert response.status == 200
            assert b"media-grid" in response.read()
        with urlopen(base + "/i18n.js") as response:
            assert response.status == 200
            assert b"setLanguage" in response.read()
        with urlopen(base + "/api/catalog") as response:
            catalog = json.loads(response.read().decode("utf-8"))
        assert len(catalog["items"]) == 1
        assert catalog["movies"] and catalog["movies"][0]["id"] == catalog["items"][0]["id"]
        assert catalog["language"] == "en"
        item = catalog["items"][0]
        assert item["kind"] == "movie"
        assert item["variants"][0]["url"].startswith("/api/media/")
        asset_url = item["poster"]
        with urlopen(base + asset_url) as response:
            assert response.read() == b"poster-image"
        request = Request(base + item["variants"][0]["url"], headers={"Range": "bytes=4-15"})
        with urlopen(request) as response:
            assert response.status == 206
            assert response.read() == video.read_bytes()[4:16]
        # The portal has no endpoint for local settings or state mutation.
        with pytest.raises(Exception):
            urlopen(base + "/api/state")
        with pytest.raises(Exception):
            urlopen(Request(base + "/api/catalog", data=b"{}", method="POST"))
    finally:
        server.shutdown()
        server.server_close()
        service.close()


def test_browser_host_falls_back_to_available_port_and_stops_cleanly(tmp_path):
    service, _, _ = make_service(tmp_path)
    web_root = Path(__file__).resolve().parents[1] / "web"
    host = BrowserShareHost(
        service, web_root, web_root / "browser",
        port_candidates=(0,), advertise_mdns=False,
    )
    try:
        service.attach_browser_share_host(host)
        service.set_browser_sharing(True)
        state = service.browser_share_state()
        assert state["enabled"] is True
        assert state["running"] is True
        assert state["port"] > 0
        assert state["ipUrl"] is None or state["ipUrl"].startswith("http://")
        service.set_browser_sharing(False)
        assert service.browser_share_state()["running"] is False
    finally:
        host.stop()
        service.close()


def test_settings_modal_has_viewport_bound_scrolling_and_browser_toggle():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "index.html").read_text(encoding="utf-8")
    css = (root / "web" / "styles.css").read_text(encoding="utf-8")
    js = (root / "web" / "app.js").read_text(encoding="utf-8")
    assert 'id="browserShareEnabled"' in html
    assert 'id="saveBrowserShareButton"' in html
    assert "max-height:calc(100vh - 40px)" in css
    assert "overflow-y:auto" in css
    assert "renderBrowserShare" in js
    assert "browser-share/settings" in js


def test_mdns_registration_advertises_streambox_local_with_supported_txt_keys(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import sys

    service, _, _ = make_service(tmp_path)
    web_root = Path(__file__).resolve().parents[1] / "web"
    captured = {}

    class FakeServiceInfo:
        def __init__(self, type_, name, **kwargs):
            captured.update({"type": type_, "name": name, **kwargs})

    class FakeZeroconf:
        def register_service(self, info):
            captured["registered"] = True

        def unregister_service(self, info):
            captured["unregistered"] = True

        def close(self):
            captured["closed"] = True

    monkeypatch.setitem(sys.modules, "zeroconf", SimpleNamespace(
        ServiceInfo=FakeServiceInfo, Zeroconf=FakeZeroconf
    ))
    monkeypatch.setattr("web_server._best_lan_ipv4", lambda: "192.168.1.25")
    host = BrowserShareHost(service, web_root, web_root / "browser", port_candidates=(80,))
    try:
        host.start()
        assert captured["registered"] is True
        assert captured["server"] == "streambox.local."
        assert set(captured["properties"]) == {"path", "application"}
        assert host.state()["hostname"] == "streambox.local"
        assert host.state()["url"] == "http://streambox.local/"
    finally:
        host.stop()
        service.close()
    assert captured["unregistered"] is True
    assert captured["closed"] is True


def test_zeroconf_requirement_keeps_python_310_compatible_and_build_scripts_collect_it():
    root = Path(__file__).resolve().parents[1]
    requirement = (root / "requirements.txt").read_text(encoding="utf-8")
    assert "zeroconf==0.151.5" in requirement
    for script in ("build_exe.bat", "build_single_exe.bat"):
        content = (root / script).read_text(encoding="utf-8")
        assert "--collect-all zeroconf" in content
        assert '--add-data "web;web"' in content
    assert not (root / "build_installer.bat").exists()
    assert not (root / "installer").exists()


def test_browser_portal_has_legacy_tv_fallback_for_poster_aspect_ratio():
    root = Path(__file__).resolve().parents[1]
    css = (root / "web" / "browser" / "portal.css").read_text(encoding="utf-8")
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    assert "padding-bottom:56.25%" in css
    assert ".media-art img{position:absolute;inset:0" in css
    assert "String.prototype.padStart" in js
    html = (root / "web" / "browser" / "index.html").read_text(encoding="utf-8")
    assert "playsinline webkit-playsinline" in html
    assert 'data-view="favorites"' in html
    assert "renderFavorites" in js
    assert "random-creator-video" in js
    assert "addEventListener('mousemove', scheduleHide" in js
    assert ".player-overlay.idle,.player-overlay.idle *{cursor:none!important}" in css


def test_browser_catalog_groups_series_seasons_and_other_media_with_real_artwork(tmp_path):
    import struct

    def atom(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I4s", 8 + len(body), kind) + body

    root = tmp_path / "Media"
    movie = root / "Films" / "Arrival" / "1080p" / "Arrival.mp4"
    movie_art = root / "Films" / "Arrival" / "Arrival.png"
    show = root / "Series" / "Friends"
    episode_name = "Friends - S1 E1 - First Episode"
    episode = show / "1080p" / "S1" / f"{episode_name}.mp4"
    episode_art = show / "Thumbnails" / "S1" / f"{episode_name}.jpg"
    other = root / "Other media"
    genre_art = other / "ASMR.png"
    creator_art = other / "ASMR" / "Maker.png"
    other_thumb = other / "ASMR" / "Maker" / "Thumbnails" / "Relax.png"
    other_video = other / "ASMR" / "Maker" / "1080p" / "Relax.mp4"

    duration_atom = atom(b"moov", atom(b"mvhd", b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, 1000, 125000)))
    touch(movie, duration_atom)
    touch(movie_art, b"movie-poster")
    touch(episode, duration_atom)
    touch(episode_art, b"episode-thumbnail")
    touch(show / "Thumbnails" / "Friends.jpg", b"show-poster")
    touch(genre_art, b"genre-art")
    touch(creator_art, b"creator-art")
    touch(other_thumb, b"other-thumb")
    touch(other_video, duration_atom)

    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    service.set_library(root)
    service.set_browser_sharing(True)
    try:
        catalog = service.browser_catalog()
        assert len(catalog["movies"]) == 1
        assert catalog["movies"][0]["poster"].startswith("/api/asset/")
        assert catalog["movies"][0]["durationMs"] == 125000
        assert len(catalog["series"]) == 1
        assert catalog["series"][0]["title"] == "Friends"
        assert catalog["series"][0]["seasons"][0]["number"] == 1
        assert catalog["series"][0]["seasons"][0]["episodes"][0]["thumbnail"].startswith("/api/asset/")
        genre = catalog["otherMedia"][0]
        creator = genre["creators"][0]
        assert genre["name"] == "ASMR"
        assert genre["artwork"].startswith("/api/asset/")
        assert creator["name"] == "Maker"
        assert creator["artwork"].startswith("/api/asset/")
        assert creator["items"][0]["thumbnail"].startswith("/api/asset/")
        assert creator["items"][0]["durationMs"] == 125000
    finally:
        service.close()


def test_browser_catalog_includes_favorited_series_in_my_list(tmp_path):
    root = tmp_path / "Media"
    episode = root / "Series" / "Friends" / "1080p" / "S1" / "Friends - S1 E1 - Pilot.mp4"
    touch(episode, b"video-data")
    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    try:
        state = service.set_library(root)
        show = state["series"][0]
        assert service.toggle_favorite(show["id"]) is True
        service.set_browser_sharing(True)
        favorites = service.browser_catalog()["favorites"]
        assert any(item["kind"] == "series" and item["id"] == show["id"] for item in favorites)
    finally:
        service.close()


def test_browser_portal_exposes_audio_tracks_when_browser_supports_them():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "browser" / "index.html").read_text(encoding="utf-8")
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    css = (root / "web" / "browser" / "portal.css").read_text(encoding="utf-8")
    assert 'id="audioWrap"' in html and 'id="audioSelect"' in html
    assert "function populateAudioTracks()" in js
    assert "video.audioTracks" in js
    assert "track.enabled = index === Number(audioSelect.value)" in js
    assert ".audio-control select" in css


def test_browser_player_hides_mouse_and_controls_even_after_pause():
    root = Path(__file__).resolve().parents[1]
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    css = (root / "web" / "browser" / "portal.css").read_text(encoding="utf-8")
    assert "setTimeout(function () { if (!player.classList.contains('hidden')) player.classList.add('idle'); }, 2600)" in js
    assert "addEventListener('mousemove', scheduleHide" in js
    assert ".player-overlay.idle,.player-overlay.idle *{cursor:none!important}" in css
    assert "scheduleHide();" in js[js.index("player.addEventListener('mouseleave'"):js.index("document.addEventListener('keydown'")]


def test_bilingual_dictionary_round_trips_key_dynamic_ui_messages():
    root = Path(__file__).resolve().parents[1]
    source = (root / "web" / "i18n.js").read_text(encoding="utf-8")
    browser_copy = (root / "web" / "browser" / "i18n.js").read_text(encoding="utf-8")
    required_pairs = [
        "['Playback could not be started.','Afspelen is niet gelukt.']",
        "['Your list is empty. Add favorites in the StreamBox desktop app.','Je lijst is leeg. Voeg favorieten toe in de StreamBox-desktopapp.']",
        "['Other media','Andere media']",
        "['GPU-accelerated interface','GPU-versnelde interface']",
    ]
    for pair in required_pairs:
        assert pair in source
        assert pair in browser_copy
    assert "var language = 'en'" in source
    assert "language = next === 'nl' ? 'nl' : 'en'" in source


def test_streambox_exe_icon_contains_visible_white_s_mark():
    from PIL import Image

    root = Path(__file__).resolve().parents[1]
    png = Image.open(root / "assets" / "streambox-icon.png").convert("RGBA")
    ico = Image.open(root / "assets" / "streambox.ico")
    assert png.size == (512, 512)
    pixels = png.load()
    white_pixels = sum(
        1 for y in range(png.height) for x in range(png.width)
        if (lambda rgba: rgba[3] > 220 and rgba[0] > 235 and rgba[1] > 235 and rgba[2] > 235)(pixels[x, y])
    )
    assert white_pixels > 10000
    assert ico.format == "ICO"
    ico_large = ico.ico.getimage((256, 256)).convert("RGBA")
    ico_pixels = ico_large.load()
    ico_white = sum(
        1 for y in range(ico_large.height) for x in range(ico_large.width)
        if (lambda rgba: rgba[3] > 220 and rgba[0] > 235 and rgba[1] > 235 and rgba[2] > 235)(ico_pixels[x, y])
    )
    assert ico_white > 5000
    for script in ("build_exe.bat", "build_single_exe.bat"):
        text = (root / script).read_text(encoding="utf-8")
        assert '--icon "assets\\streambox.ico"' in text



def test_browser_portal_has_external_subtitle_upload_and_srt_to_vtt_conversion():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "browser" / "index.html").read_text(encoding="utf-8")
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    assert 'id="subtitleFile"' in html and 'accept=".srt,.vtt"' in html
    assert "function loadExternalSubtitle(file)" in js
    assert "WEBVTT\\n\\n" in js
    assert "URL.createObjectURL(blob)" in js
    assert "URL.revokeObjectURL(externalSubtitleUrl)" in js


def test_browser_language_files_are_synchronised_and_have_english_default():
    root = Path(__file__).resolve().parents[1]
    desktop = (root / "web" / "i18n.js").read_text(encoding="utf-8")
    portal = (root / "web" / "browser" / "i18n.js").read_text(encoding="utf-8")
    assert desktop == portal
    assert "var language = 'en'" in desktop
    assert "language = next === 'nl' ? 'nl' : 'en'" in desktop
    assert "['Playback could not be started.','Afspelen is niet gelukt.']" in desktop
    assert "['Your list is empty. Add favorites in the StreamBox desktop app.','Je lijst is leeg. Voeg favorieten toe in de StreamBox-desktopapp.']" in desktop
    assert "element.closest('.media-title,.collection-title,.episode-title,.detail-title" in desktop



def test_browser_home_series_cards_open_the_season_view():
    root = Path(__file__).resolve().parents[1]
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    assert "var isSeries = item.kind === 'series' || Array.isArray(item.seasons)" in js
    assert "var action = isSeries ? 'choose-series' : 'play-item'" in js
    assert "else if (action === 'choose-series') openShow(showById" in js



def test_browser_home_featured_series_opens_series_detail_instead_of_player():
    root = Path(__file__).resolve().parents[1]
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    assert "featured.kind === 'series' || Array.isArray(featured.seasons)" in js
    assert "openShow(featured); else openPlayer(featured, true)" in js


def test_browser_cards_show_placeholder_only_when_artwork_is_missing_or_broken():
    root = Path(__file__).resolve().parents[1]
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    css = (root / "web" / "browser" / "portal.css").read_text(encoding="utf-8")
    assert "image ? 'media-art' : 'media-art no-image'" in js
    assert "image ? 'collection-art' : 'collection-art no-image'" in js
    assert "image ? 'episode-art' : 'episode-art no-image'" in js
    assert "this.parentNode.classList.add(\\'no-image\\')" in js
    assert ".media-art:not(.no-image) .art-fallback{display:none}" in css
    assert ".collection-art:not(.no-image) .collection-fallback{display:none}" in css


def test_browser_player_has_visible_back_to_library_control_when_ui_is_active():
    root = Path(__file__).resolve().parents[1]
    html = (root / "web" / "browser" / "index.html").read_text(encoding="utf-8")
    js = (root / "web" / "browser" / "portal.js").read_text(encoding="utf-8")
    css = (root / "web" / "browser" / "portal.css").read_text(encoding="utf-8")
    assert 'id="backLibrary"' in html
    assert "$('backLibrary').addEventListener('click', closePlayer)" in js
    assert '.player-overlay:not(.idle) .close-player,.player-overlay:not(.idle) .back-library' in css
    assert '.player-overlay.idle .player-controls,.player-overlay.idle .close-player,.player-overlay.idle .back-library' in css


def test_exe_build_scripts_install_pillow_build_dependency_before_tests():
    root = Path(__file__).resolve().parents[1]
    build_requirements = (root / "requirements-build.txt").read_text(encoding="utf-8")
    assert "Pillow" in build_requirements
    for script in ("build_exe.bat", "build_single_exe.bat"):
        content = (root / script).read_text(encoding="utf-8")
        assert "-r requirements-build.txt" in content
        assert content.index("pip install") < content.index("pytest -q")
