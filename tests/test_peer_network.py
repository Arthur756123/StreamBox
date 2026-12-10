import json
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote

from backend import StreamBoxService
from database import Database
from peer_network import PeerDiscovery, PeerRegistry
from web_server import StreamBoxHTTPServer


def _touch(path: Path, payload: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def test_peer_registry_requires_private_address_and_expires_peer():
    registry = PeerRegistry(timeout=10)
    assert not registry.touch("public", "bad", "8.8.8.8", 1234, now=1)
    assert registry.touch("device-a", "Computer A", "192.168.1.20", 48494, now=1)
    assert registry.update_catalog("device-a", [{"id": "movie:one"}])
    assert registry.snapshots(now=5)[0]["mediaCount"] == 1
    assert registry.expire(now=12) == ["device-a"]
    assert registry.snapshots(now=12) == []


def test_media_sharing_is_opt_in_and_settings_persist(tmp_path):
    db_path = tmp_path / "profile.sqlite3"
    service = StreamBoxService(Database(db_path))
    try:
        assert service.state()["network"]["enabled"] is False
        try:
            service.peer_catalog()
            assert False, "peer catalog should not be available while sharing is off"
        except PermissionError:
            pass
        result = service.set_network_settings(True, "medium")
        assert result["enabled"] is True
        assert result["quality"] == "medium"
        check_db = Database(db_path)
        try:
            assert check_db.get_setting("media_sharing_enabled") == "1"
            assert check_db.get_setting("stream_quality") == "medium"
        finally:
            check_db.close()
    finally:
        service.close()


def test_peer_catalog_contains_only_local_media(tmp_path):
    root = tmp_path / "Media"
    _touch(root / "Films" / "Local" / "1080p" / "Local.mp4", b"0123456789")
    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    try:
        service.set_library(root)
        service.set_network_settings(True, "auto")
        catalog = service.peer_catalog()
        assert len(catalog["items"]) == 1
        assert catalog["items"][0]["kind"] == "movie"
        assert catalog["items"][0]["variants"][0]["size"] == 10
        assert all(not item["id"].startswith("remote:") for item in catalog["items"])
    finally:
        service.close()


def test_peer_http_proxy_streams_byte_ranges_without_copying_media(tmp_path):
    source_root = tmp_path / "Source"
    payload = bytes(range(256)) * 1024
    _touch(source_root / "Films" / "Demo" / "Demo.mp4", payload)
    source = StreamBoxService(Database(tmp_path / "source.sqlite3"))
    receiver = StreamBoxService(Database(tmp_path / "receiver.sqlite3"))
    source.set_library(source_root)
    source.set_network_settings(True, "auto")
    receiver_root = tmp_path / "Receiver"
    receiver_root.mkdir()
    receiver.set_library(receiver_root)
    receiver.set_network_settings(True, "auto")

    web_root = Path(__file__).resolve().parents[1] / "web"
    source_server = StreamBoxHTTPServer(("127.0.0.1", 0), source, web_root)
    source_thread = threading.Thread(target=source_server.serve_forever, daemon=True)
    source_thread.start()

    manager = PeerDiscovery(receiver, 0, receiver.device_id, "Receiver", lambda: receiver.media_sharing_enabled)
    receiver.peer_network = manager
    source_catalog = source.peer_catalog()["items"]
    manager.registry.touch(source.device_id, "Source PC", "127.0.0.1", source_server.server_port)
    manager.registry.update_catalog(source.device_id, source_catalog, bandwidth_mbps=80)

    receiver_server = StreamBoxHTTPServer(("127.0.0.1", 0), receiver, web_root)
    receiver_thread = threading.Thread(target=receiver_server.serve_forever, daemon=True)
    receiver_thread.start()
    try:
        state = receiver.state()
        remote = state["movies"][0]
        assert remote["isRemote"] is True
        assert remote["variants"][0]["mimeType"] == "video/mp4"
        assert remote["sourceDevice"] == "Source PC"
        assert not receiver.cache.folder.exists()  # default cache remains disabled
        url = f"http://127.0.0.1:{receiver_server.server_port}/remote/{quote(remote['id'], safe='')}/0"
        request = Request(url, headers={"Range": "bytes=17-63"})
        with urlopen(request, timeout=5) as response:
            assert response.status == 206
            assert response.headers["Content-Range"] == f"bytes 17-63/{len(payload)}"
            assert response.headers["Content-Type"] == "video/mp4"
            assert response.read() == payload[17:64]

        # A peer lease expiry removes exclusive remote media from the live library.
        manager.registry.expire(now=time.monotonic() + 30)
        offline = receiver.state()
        assert offline["movies"] == []
        assert receiver.remote_variant_info(remote["id"], 0) is None
    finally:
        receiver_server.shutdown()
        source_server.shutdown()
        receiver_server.server_close()
        source_server.server_close()
        receiver.close()
        source.close()


def test_remote_range_uses_bounded_receiver_cache(tmp_path):
    from cache_manager import DiskCache
    cache = DiskCache(tmp_path / "remote-cache", enabled=True, max_mb=64)
    payload = b"z" * 2048
    fetched = []
    def fetch():
        fetched.append(True)
        return payload
    with cache.open_remote_range("peer:media:0", 10, len(payload), fetch) as stream:
        assert stream.read() == payload
    with cache.open_remote_range("peer:media:0", 10, len(payload), lambda: (_ for _ in ()).throw(AssertionError("cache miss"))) as stream:
        assert stream.read() == payload
    assert len(fetched) == 1
    assert cache.stats()["usedBytes"] <= cache.max_bytes



def test_remote_lan_client_cannot_change_local_settings_or_library(tmp_path, monkeypatch):
    from web_server import StreamBoxRequestHandler

    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    web_root = Path(__file__).resolve().parents[1] / "web"
    server = StreamBoxHTTPServer(("127.0.0.1", 0), service, web_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Simulate the same handler receiving a non-loopback LAN client address.
    monkeypatch.setattr(StreamBoxRequestHandler, "_remote_client", lambda self: True)
    try:
        request = Request(
            f"http://127.0.0.1:{server.server_port}/api/network/settings",
            data=json.dumps({"enabled": True, "quality": "high"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urlopen(request, timeout=3)
            assert False, "non-loopback client must be refused"
        except Exception as exc:
            assert getattr(exc, "code", None) == 403
        assert service.media_sharing_enabled is False
    finally:
        server.shutdown()
        server.server_close()
        service.close()


def test_remote_other_media_merges_into_local_genre_and_creator(tmp_path):
    local_root = tmp_path / "Local"
    remote_root = tmp_path / "Remote"
    _touch(local_root / "Andere media" / "ASMR" / "Eigen" / "1080p" / "Local.mp4", b"local")
    _touch(remote_root / "Andere media" / "ASMR" / "Gast" / "1080p" / "Remote.mp4", b"remote")

    receiver = StreamBoxService(Database(tmp_path / "receiver.sqlite3"))
    source = StreamBoxService(Database(tmp_path / "source.sqlite3"))
    receiver.set_library(local_root)
    source.set_library(remote_root)
    receiver.set_network_settings(True, "auto")
    source.set_network_settings(True, "auto")
    receiver.peer_network = PeerDiscovery(receiver, 0, receiver.device_id, "Receiver",
                                           lambda: receiver.media_sharing_enabled)

    try:
        # Attach catalog data without depending on OS broadcast availability in unit tests.
        receiver.peer_network.registry.touch(source.device_id, "Source", "127.0.0.1", 48494)
        receiver.peer_network.registry.update_catalog(source.device_id, source.peer_catalog()["items"], 80)
        state = receiver.state()
        asmr = [genre for genre in state["otherMedia"] if genre["name"].casefold() == "asmr"]
        assert len(asmr) == 1
        creators = {creator["name"]: creator for creator in asmr[0]["creators"]}
        assert set(creators) == {"Eigen", "Gast"}
        assert creators["Eigen"]["itemCount"] == 1
        assert creators["Gast"]["itemCount"] == 1
        assert creators["Gast"]["items"][0]["isRemote"] is True
        assert state["counts"]["otherMedia"] == 2
    finally:
        receiver.close()
        source.close()


def test_remote_series_from_multiple_peers_merge_into_one_show(tmp_path):
    roots = [tmp_path / "PeerOne", tmp_path / "PeerTwo"]
    _touch(roots[0] / "Series" / "Friends" / "1080p" / "S1" / "Friends - S1 E1 - Pilot.mp4", b"one")
    _touch(roots[1] / "Series" / "Friends" / "1080p" / "S1" / "Friends - S1 E2 - Second.mp4", b"two")
    receiver_root = tmp_path / "Receiver"
    receiver_root.mkdir()
    receiver = StreamBoxService(Database(tmp_path / "receiver.sqlite3"))
    sources = []
    receiver.set_library(receiver_root)
    receiver.set_network_settings(True, "auto")
    receiver.peer_network = PeerDiscovery(receiver, 0, receiver.device_id, "Receiver",
                                           lambda: receiver.media_sharing_enabled)
    try:
        for index, root in enumerate(roots):
            source = StreamBoxService(Database(tmp_path / f"source-{index}.sqlite3"))
            source.set_library(root)
            source.set_network_settings(True, "auto")
            sources.append(source)
            receiver.peer_network.registry.touch(source.device_id, f"Peer {index}", "127.0.0.1", 48494 + index)
            receiver.peer_network.registry.update_catalog(source.device_id, source.peer_catalog()["items"], 80)
        state = receiver.state()
        friends = [show for show in state["series"] if show["title"].casefold() == "friends"]
        assert len(friends) == 1
        assert friends[0]["episodeCount"] == 2
        assert [episode["episode"] for episode in friends[0]["seasons"][0]["episodes"]] == [1, 2]
        assert all(episode["isRemote"] for episode in friends[0]["seasons"][0]["episodes"])
    finally:
        receiver.close()
        for source in sources:
            source.close()


def test_remote_lan_get_cannot_read_private_local_state_even_when_sharing_is_enabled(tmp_path, monkeypatch):
    from web_server import StreamBoxRequestHandler

    root = tmp_path / "Media"
    _touch(root / "Films" / "Local" / "1080p" / "Local.mp4", b"video")
    service = StreamBoxService(Database(tmp_path / "profile.sqlite3"))
    service.set_library(root)
    service.set_network_settings(True, "auto")
    web_root = Path(__file__).resolve().parents[1] / "web"
    server = StreamBoxHTTPServer(("127.0.0.1", 0), service, web_root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(StreamBoxRequestHandler, "_remote_client", lambda self: True)
    try:
        private_url = f"http://127.0.0.1:{server.server_port}/api/state"
        try:
            urlopen(private_url, timeout=3)
            assert False, "LAN clients must not read local app state"
        except Exception as exc:
            assert getattr(exc, "code", None) == 403
    finally:
        server.shutdown()
        server.server_close()
        service.close()
