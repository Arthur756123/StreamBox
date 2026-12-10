import json
import threading
from pathlib import Path
from urllib.request import Request, urlopen

from backend import StreamBoxService
from database import Database
from web_server import start_server


def _touch(path: Path, content: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_service_exposes_library_and_preserves_resume_position(tmp_path):
    root = tmp_path / "Media"
    movie = root / "Films" / "Arrival" / "1080p" / "Arrival.mp4"
    _touch(movie, b"0123456789" * 100)
    service = StreamBoxService(Database(tmp_path / "profile" / "streambox.sqlite3"))
    state = service.set_library(root)
    assert state["counts"]["movies"] == 1
    item = state["movies"][0]
    assert item["variants"][0]["label"] == "1080p"
    service.save_progress({"id": item["id"], "variant": 0, "positionMs": 125000, "durationMs": 600000})
    refreshed = service.state()
    assert refreshed["continueWatching"][0]["progress"]["positionMs"] == 125000
    assert refreshed["recentlyWatched"][0]["id"] == item["id"]
    service.close()


def test_http_server_serves_video_byte_ranges_and_state(tmp_path):
    root = tmp_path / "Media"
    video = root / "Films" / "Demo" / "Demo.mp4"
    payload = b"0123456789abcdefghijklmnopqrstuvwxyz"
    _touch(video, payload)
    service = StreamBoxService(Database(tmp_path / "db.sqlite3"))
    state = service.set_library(root)
    item = state["movies"][0]
    web_root = tmp_path / "web"
    web_root.mkdir()
    (web_root / "index.html").write_text("<h1>StreamBox</h1>", encoding="utf-8")
    server, base = start_server(service, web_root)
    try:
        request = Request(base + item["variants"][0]["url"].lstrip("/"), headers={"Range": "bytes=5-12"})
        with urlopen(request) as response:
            assert response.status == 206
            assert response.headers["Content-Range"] == f"bytes 5-12/{len(payload)}"
            assert response.read() == payload[5:13]
        with urlopen(base + "api/state") as response:
            fetched = json.loads(response.read().decode("utf-8"))
            assert fetched["counts"]["movies"] == 1
    finally:
        server.shutdown()
        server.server_close()
        service.close()


def test_series_resume_points_to_incomplete_episode_not_completed_episode(tmp_path):
    root = tmp_path / "Media"
    first = root / "Series" / "Show" / "1080p" / "S1" / "Show - S1 E1 - First.mp4"
    second = root / "Series" / "Show" / "1080p" / "S1" / "Show - S1 E2 - Second.mp4"
    _touch(first, b"video-one")
    _touch(second, b"video-two")
    service = StreamBoxService(Database(tmp_path / "db.sqlite3"))
    state = service.set_library(root)
    show = state["series"][0]
    episode_one, episode_two = show["seasons"][0]["episodes"]
    service.save_progress({"id": episode_one["id"], "positionMs": 560000, "durationMs": 600000})
    service.save_progress({"id": episode_two["id"], "positionMs": 90000, "durationMs": 600000})
    refreshed = service.state()
    assert refreshed["series"][0]["latestEpisode"]["id"] == episode_two["id"]
    service.close()


def test_http_media_stream_is_cached_in_small_ranges(tmp_path):
    root = tmp_path / "Media"
    payload = b"cache-test-payload-" * 400000
    video = root / "Films" / "Demo" / "Demo.mp4"
    _touch(video, payload)
    cache_dir = tmp_path / "app" / "cache"
    db = Database(tmp_path / "db.sqlite3")
    db.set_setting("cache_enabled", "1")  # This test explicitly exercises the opt-in cache.
    service = StreamBoxService(db, cache_dir=cache_dir)
    item = service.set_library(root)["movies"][0]
    web_root = tmp_path / "web"
    web_root.mkdir()
    (web_root / "index.html").write_text("ok", encoding="utf-8")
    server, base = start_server(service, web_root)
    try:
        request = Request(base + item["variants"][0]["url"].lstrip("/"), headers={"Range": "bytes=0-1048575"})
        with urlopen(request) as response:
            assert response.status == 206
            assert response.read() == payload[:1048576]
        assert service.cache.stats()["usedBytes"] == 1048576
    finally:
        server.shutdown()
        server.server_close()
        service.close()


def test_other_media_is_exposed_as_individual_videos_with_independent_progress(tmp_path):
    root = tmp_path / "Media"
    video = root / "Andere media" / "ASMR" / "Angelic Lofi ASMR" / "1080p" / "Relaxing Sounds.mp4"
    _touch(video, b"other-media-video")
    service = StreamBoxService(Database(tmp_path / "db.sqlite3"))
    state = service.set_library(root)
    try:
        assert state["counts"]["otherMedia"] == 1
        assert state["otherMedia"][0]["name"] == "ASMR"
        assert state["otherMedia"][0]["creators"][0]["name"] == "Angelic Lofi ASMR"
        item = state["otherMediaItems"][0]
        assert item["kind"] == "other-media"
        assert item["genre"] == "ASMR"
        assert item["creator"] == "Angelic Lofi ASMR"
        service.save_progress({"id": item["id"], "variant": 0, "positionMs": 42000, "durationMs": 120000})
        refreshed = service.state()
        assert refreshed["continueWatching"][0]["id"] == item["id"]
        assert refreshed["otherMedia"][0]["watchedCount"] == 0
        service.mark_watched(item["id"])
        watched = service.state()
        assert watched["otherMedia"][0]["watchedCount"] == 1
        assert watched["counts"]["otherMediaWatched"] == 1
    finally:
        service.close()


def test_state_exposes_other_media_genre_and_creator_artwork_urls(tmp_path):
    root = tmp_path / "Media"
    other = root / "Andere media"
    genre = other / "ASMR"
    creator = genre / "Angelic Lofi ASMR"
    genre_art = other / "ASMR.png"
    creator_art = genre / "Angelic Lofi ASMR.png"
    _touch(genre_art, b"genre-image")
    _touch(creator_art, b"creator-image")
    _touch(creator / "1080p" / "Relax.mp4", b"video-data")

    service = StreamBoxService(Database(tmp_path / "profile" / "streambox.sqlite3"))
    try:
        state = service.set_library(root)
        scanned_genre = state["otherMedia"][0]
        scanned_creator = scanned_genre["creators"][0]
        assert scanned_genre["artwork"].startswith("/asset/")
        assert scanned_creator["artwork"].startswith("/asset/")
        genre_key = scanned_genre["artwork"].split("/", 2)[2]
        creator_key = scanned_creator["artwork"].split("/", 2)[2]
        assert service.asset_path(genre_key) == genre_art.resolve()
        assert service.asset_path(creator_key) == creator_art.resolve()
    finally:
        service.close()


def test_http_server_serves_other_media_genre_and_creator_artwork(tmp_path):
    root = tmp_path / "Media"
    other = root / "Andere media"
    genre = other / "ASMR"
    creator = genre / "Maker"
    _touch(other / "ASMR.png", b"genre-artwork-bytes")
    _touch(genre / "Maker.png", b"creator-artwork-bytes")
    _touch(creator / "1080p" / "Clip.mp4", b"video-data")

    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    web_root = Path(__file__).resolve().parents[1] / "web"
    state = service.set_library(root)
    server, base = start_server(service, web_root)
    try:
        genre_url = base.rstrip("/") + state["otherMedia"][0]["artwork"]
        creator_url = base.rstrip("/") + state["otherMedia"][0]["creators"][0]["artwork"]
        with urlopen(genre_url) as response:
            assert response.read() == b"genre-artwork-bytes"
        with urlopen(creator_url) as response:
            assert response.read() == b"creator-artwork-bytes"
    finally:
        server.shutdown()
        server.server_close()
        service.close()
