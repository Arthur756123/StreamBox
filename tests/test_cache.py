from pathlib import Path
import time

from backend import StreamBoxService
from cache_manager import DiskCache
from database import Database


def test_range_cache_serves_requested_bytes_and_respects_limit(tmp_path):
    source = tmp_path / "hdd-video.mp4"
    payload = bytes(range(256)) * 1024
    source.write_bytes(payload)
    cache = DiskCache(tmp_path / "cache", enabled=True, max_mb=64)

    blocks = list(cache.iter_range(source, 123, 2 * 1024 * 1024, chunk_size=256 * 1024))
    assert b"".join(blocks) == payload[123:123 + 2 * 1024 * 1024]
    assert cache.stats()["usedBytes"] <= cache.max_bytes


def test_cache_disabled_bypasses_storage(tmp_path):
    source = tmp_path / "video.mp4"
    source.write_bytes(b"a" * 1024)
    cache = DiskCache(tmp_path / "cache", enabled=False, max_mb=64)
    assert b"".join(cache.iter_range(source, 0, 1024)) == b"a" * 1024
    assert cache.stats()["usedBytes"] == 0


def test_startup_clears_cache_then_scans_saved_hdd_folder_in_background(tmp_path):
    root = tmp_path / "Media"
    movie = root / "Films" / "Arrival" / "Arrival.mp4"
    movie.parent.mkdir(parents=True)
    movie.write_bytes(b"movie")

    cache_folder = tmp_path / "app" / "cache"
    cache_folder.mkdir(parents=True)
    (cache_folder / "stale.cache").write_bytes(b"old cache")

    db = Database(tmp_path / "profile" / "streambox.sqlite3")
    db.set_setting("library_root", str(root))
    service = StreamBoxService(db, cache_dir=cache_folder)
    assert service.state()["loading"] is True
    service.start_startup()

    deadline = time.time() + 10
    state = service.state()
    while state["loading"] and time.time() < deadline:
        time.sleep(0.03)
        state = service.state()

    assert state["loading"] is False
    assert state["counts"]["movies"] == 1
    assert not (cache_folder / "stale.cache").exists()
    assert service.cache.stats()["usedBytes"] == 0
    service.close()


def test_cache_settings_persist_and_disable_cache(tmp_path):
    db = Database(tmp_path / "profile.sqlite3")
    service = StreamBoxService(db, cache_dir=tmp_path / "cache")
    result = service.set_cache_settings(False, 1024)
    assert result["enabled"] is False
    assert result["maxMb"] == 1024
    assert db.get_setting("cache_enabled") == "0"
    assert db.get_setting("cache_max_mb") == "1024"
    service.close()


def test_cache_evicts_old_blocks_before_reaching_limit(tmp_path):
    source = tmp_path / "large-sparse-video.mp4"
    size = 66 * 1024 * 1024
    with source.open("wb") as stream:
        stream.truncate(size)
    cache = DiskCache(tmp_path / "cache", enabled=True, max_mb=64)

    # Force more data through the cache than the configured limit can hold.
    consumed = sum(len(block) for block in cache.iter_range(source, 0, size))
    assert consumed == size
    assert cache.stats()["usedBytes"] <= cache.max_bytes
    assert len(list(cache.folder.glob("*.cache"))) <= 16


def test_cache_is_disabled_by_default_and_does_not_create_folder(tmp_path):
    db = Database(tmp_path / "profile.sqlite3")
    cache_folder = tmp_path / "app" / "cache"
    service = StreamBoxService(db, cache_dir=cache_folder)
    assert service.cache.enabled is False
    assert not cache_folder.exists()
    service.close()



def test_remote_range_cache_is_removed_after_last_reader_when_cache_is_disabled(tmp_path):
    cache = DiskCache(tmp_path / "cache", enabled=True, max_mb=64)
    with cache.open_remote_range("peer:clip:0", 0, 4, lambda: b"data") as stream:
        cached_path = next(cache.folder.glob("remote-*.cache"))
        assert stream.read() == b"data"
        cache.configure(False, 64)
        # On Windows an open file cannot always be deleted immediately.
    assert not cached_path.exists()
    assert cache.stats()["usedBytes"] == 0
