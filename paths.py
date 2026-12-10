"""Per-user data/cache locations for StreamBox."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping


def default_cache_dir(
    *,
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """Return a writable per-user cache path, independent of the install folder.

    This is important for standard installs under Program Files, which are not
    writable by ordinary users. The cache remains disabled by default; this
    function only calculates its path and does not create the directory.
    """
    env = os.environ if environ is None else environ
    os_name = os.name if platform is None else platform
    user_home = Path.home() if home is None else Path(home)

    if os_name == "nt":
        base = Path(env.get("LOCALAPPDATA", user_home / "AppData" / "Local"))
    else:
        base = Path(env.get("XDG_CACHE_HOME", user_home / ".cache"))

    return base / "StreamBox" / "cache"
