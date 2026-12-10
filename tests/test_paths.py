from pathlib import Path

from paths import default_cache_dir


def test_windows_cache_is_per_user_and_not_install_directory(tmp_path):
    result = default_cache_dir(
        environ={"LOCALAPPDATA": str(tmp_path / "Local")},
        platform="nt",
        home=tmp_path,
    )
    assert result == tmp_path / "Local" / "StreamBox" / "cache"
    assert not result.exists()


def test_windows_cache_uses_home_fallback(tmp_path):
    result = default_cache_dir(environ={}, platform="nt", home=tmp_path)
    assert result == tmp_path / "AppData" / "Local" / "StreamBox" / "cache"


def test_linux_cache_uses_xdg_path(tmp_path):
    result = default_cache_dir(
        environ={"XDG_CACHE_HOME": str(tmp_path / ".cache-root")},
        platform="posix",
        home=tmp_path,
    )
    assert result == tmp_path / ".cache-root" / "StreamBox" / "cache"
