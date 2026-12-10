from database import Database


def test_settings_progress_watched_and_favourites_persist(tmp_path):
    db_path = tmp_path / "data" / "streambox.sqlite3"
    db = Database(db_path)
    db.set_setting("library_root", "D:/Media")
    assert db.get_setting("library_root") == "D:/Media"

    db.save_progress("movie:inception", "D:/Media/Films/Inception.mp4", 60_000, 600_000)
    progress = db.get_progress("movie:inception")
    assert progress is not None
    assert progress.position_ms == 60_000
    assert progress.completed is False
    assert len(db.continue_watching()) == 1

    db.mark_watched("episode:friends:s01e01", "D:/Media/episode.mp4")
    assert db.is_watched("episode:friends:s01e01") is True

    assert db.toggle_favourite("series:friends") is True
    assert db.is_favourite("series:friends") is True
    assert db.toggle_favourite("series:friends") is False
    assert db.is_favourite("series:friends") is False
    db.close()

    reopened = Database(db_path)
    assert reopened.get_setting("library_root") == "D:/Media"
    assert reopened.get_progress("movie:inception") is not None
    assert reopened.is_watched("episode:friends:s01e01") is True
    reopened.close()


def test_completion_threshold_removes_item_from_continue_watching(tmp_path):
    db = Database(tmp_path / "stream.sqlite3")
    db.save_progress("movie:test", "/tmp/movie.mp4", 950, 1000)
    assert db.is_watched("movie:test") is True
    assert db.continue_watching() == []
    db.close()
