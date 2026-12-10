"""Local HTTP backend for StreamBox's lightweight WebView interface."""
from __future__ import annotations

import hashlib
import mimetypes
from pathlib import Path
import threading
import socket
import uuid
from typing import Any
from urllib.parse import quote

from database import Database
from cache_manager import DiskCache
from library import Library, Episode, Movie, Series, scan_library, mp4_duration_ms
from peer_network import PeerDiscovery, DISCOVERY_PORT


class StreamBoxService:
    def __init__(self, db: Database | None = None, cache_dir: str | Path | None = None):
        self.db = db or Database()
        self._lock = threading.RLock()
        self.root: Path | None = None
        self.library = Library(root=Path.cwd())
        self._media: dict[str, list[Path]] = {}
        self._assets: dict[str, Path] = {}
        self._items: dict[str, dict[str, Any]] = {}
        self._remote_media: dict[str, dict[str, Any]] = {}
        self.peer_network: PeerDiscovery | None = None
        self.browser_share_host = None
        self.device_id = self.db.get_setting('device_id') or str(uuid.uuid4())
        self.db.set_setting('device_id', self.device_id)
        self.media_sharing_enabled = self.db.get_setting('media_sharing_enabled', '0') == '1'
        self.browser_sharing_enabled = self.db.get_setting('browser_sharing_enabled', '0') == '1'
        self.stream_quality = self.db.get_setting('stream_quality', 'auto') or 'auto'
        if self.stream_quality not in {'auto', 'high', 'medium', 'low'}:
            self.stream_quality = 'auto'
        self.language = (self.db.get_setting('ui_language', 'en') or 'en').lower()
        if self.language not in {'en', 'nl'}:
            self.language = 'en'
        self.default_resolution = (self.db.get_setting('default_resolution', 'highest') or 'highest').lower()
        if self.default_resolution not in {'highest', 'auto', '2160p', '1080p', '720p', '480p'}:
            self.default_resolution = 'highest'
        self.gpu_acceleration = self.db.get_setting('gpu_acceleration', '1') != '0'
        self._loading = True
        self._loading_progress = 3
        self._loading_message = "StreamBox voorbereiden…"
        self._startup_thread: threading.Thread | None = None
        saved = self.db.get_setting("library_root")
        if saved:
            candidate = Path(saved).expanduser()
            if candidate.is_dir():
                self.root = candidate.resolve()
        cache_enabled = self.db.get_setting("cache_enabled", "0") != "0"
        cache_max_mb = int(self.db.get_setting("cache_max_mb", "512") or "512")
        self.cache = DiskCache(cache_dir or (Path(__file__).resolve().parent / "cache"),
                               enabled=cache_enabled, max_mb=cache_max_mb)

    def start_network(self, port: int) -> None:
        """Start LAN discovery; no media is advertised until the user opts in."""
        if self.peer_network is not None:
            return
        name = socket.gethostname() or "StreamBox"
        self.peer_network = PeerDiscovery(
            self, port, self.device_id, name, lambda: self.media_sharing_enabled
        )
        self.peer_network.start()

    def set_network_settings(self, enabled: bool, quality: str = "auto") -> dict[str, Any]:
        quality = str(quality or "auto").lower()
        if quality not in {"auto", "high", "medium", "low"}:
            raise ValueError("Ongeldige streamingkwaliteit.")
        with self._lock:
            self.media_sharing_enabled = bool(enabled)
            self.stream_quality = quality
            self.db.set_setting("media_sharing_enabled", "1" if enabled else "0")
            self.db.set_setting("stream_quality", quality)
            if not enabled and self.peer_network:
                self.peer_network.registry.clear()
            return self.network_state()

    def attach_browser_share_host(self, host) -> None:
        """Attach the optional read-only browser portal host."""
        with self._lock:
            self.browser_share_host = host
            enabled = self.browser_sharing_enabled
        if enabled:
            try:
                host.start()
            except Exception:
                # A browser-share port or interface problem must never prevent
                # the main StreamBox desktop app from starting.
                with self._lock:
                    self.browser_sharing_enabled = False
                    self.db.set_setting("browser_sharing_enabled", "0")

    def set_browser_sharing(self, enabled: bool) -> dict[str, Any]:
        """Enable or disable the separate browser-only media portal."""
        with self._lock:
            self.browser_sharing_enabled = bool(enabled)
            self.db.set_setting("browser_sharing_enabled", "1" if enabled else "0")
            host = self.browser_share_host
        if host is not None:
            if enabled:
                try:
                    host.start()
                except Exception:
                    with self._lock:
                        self.browser_sharing_enabled = False
                        self.db.set_setting("browser_sharing_enabled", "0")
                    raise
            else:
                host.stop()
        return self.browser_share_state()

    def browser_share_state(self) -> dict[str, Any]:
        with self._lock:
            enabled = self.browser_sharing_enabled
            host = self.browser_share_host
        info = host.state() if host is not None else {
            "running": False, "url": None, "ipUrl": None,
            "hostname": None, "port": None, "mdnsAvailable": False,
        }
        return {"enabled": enabled, **info}

    def network_state(self) -> dict[str, Any]:
        peers = self.peer_network.peers() if self.peer_network and self.media_sharing_enabled else []
        return {
            "enabled": self.media_sharing_enabled,
            "quality": self.stream_quality,
            "deviceName": socket.gethostname() or "StreamBox",
            "discoveryPort": DISCOVERY_PORT,
            "peers": [
                {"id": p["deviceId"], "name": p["name"], "mediaCount": p["mediaCount"],
                 "bandwidthMbps": round(p["bandwidthMbps"], 1)}
                for p in peers
            ],
        }

    def ui_preferences(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "defaultResolution": self.default_resolution,
            "gpuAcceleration": self.gpu_acceleration,
        }

    def set_ui_preferences(self, language: str, default_resolution: str, gpu_acceleration: bool) -> dict[str, Any]:
        language = str(language or "en").lower()
        default_resolution = str(default_resolution or "highest").lower()
        if language not in {"en", "nl"}:
            raise ValueError("Unsupported language.")
        if default_resolution not in {"highest", "auto", "2160p", "1080p", "720p", "480p"}:
            raise ValueError("Unsupported default resolution.")
        with self._lock:
            self.language = language
            self.default_resolution = default_resolution
            self.gpu_acceleration = bool(gpu_acceleration)
            self.db.set_setting("ui_language", language)
            self.db.set_setting("default_resolution", default_resolution)
            self.db.set_setting("gpu_acceleration", "1" if self.gpu_acceleration else "0")
            return self.ui_preferences()

    def _local_media_catalog(self) -> dict[str, Any]:
        """Build metadata for local files only; remote peer media is never re-shared."""
        with self._lock:
            payload = []
            other_artwork: dict[tuple[str, str], tuple[str | None, str | None]] = {}
            for genre in self.library.other_media:
                genre_url = self._asset_url(genre.artwork)
                for creator in genre.creators:
                    other_artwork[(genre.name, creator.name)] = (genre_url, self._asset_url(creator.artwork))
            for media_id, item in self._items.items():
                paths = self._media.get(media_id, [])
                variants = []
                for index, variant_path in enumerate(paths):
                    try:
                        size = variant_path.stat().st_size
                    except OSError:
                        continue
                    variant_meta = item["variants"][index] if index < len(item["variants"]) else {}
                    duration_ms = int(variant_meta.get("durationMs") or 0)
                    bitrate = int(size * 8 / max(0.1, duration_ms / 1000) / 1000) if duration_ms else 0
                    variants.append({"label": variant_meta.get("label") or "Original", "size": size,
                                     "durationMs": duration_ms, "bitrateKbps": bitrate,
                                     "mimeType": variant_meta.get("mimeType") or mimetypes.guess_type(variant_path.name)[0] or "application/octet-stream"})
                if not variants:
                    continue
                progress = item.get("progress") or self._progress_json(self.db.get_progress(media_id))
                payload.append({
                    "id": media_id, "kind": item.get("kind"), "title": item.get("title"),
                    "poster": item.get("poster"), "backdrop": item.get("backdrop"),
                    "thumbnail": item.get("thumbnail"), "showTitle": item.get("showTitle"),
                    "showPoster": item.get("showPoster"), "showBackdrop": item.get("showBackdrop"),
                    "season": item.get("season"), "episode": item.get("episode"),
                    "genre": item.get("genre"), "creator": item.get("creator"),
                    "genreArtwork": other_artwork.get((str(item.get("genre")), str(item.get("creator"))), (None, None))[0],
                    "creatorArtwork": other_artwork.get((str(item.get("genre")), str(item.get("creator"))), (None, None))[1],
                    "durationMs": item.get("durationMs", 0), "progress": progress,
                    "watched": bool(item.get("watched", progress.get("completed", False))),
                    "favorite": bool(item.get("favorite", self.db.is_favourite(media_id))),
                    "variants": variants,
                })
            return {"deviceId": self.device_id, "deviceName": socket.gethostname() or "StreamBox",
                    "items": payload}

    def peer_catalog(self) -> dict[str, Any]:
        """Return local media metadata for another StreamBox installation."""
        if not self.media_sharing_enabled:
            raise PermissionError("Media delen staat uit op dit apparaat.")
        return self._local_media_catalog()

    def browser_catalog(self) -> dict[str, Any]:
        """Return a structured, local-only catalog for the read-only browser portal."""
        if not self.browser_sharing_enabled:
            raise PermissionError("Browser sharing is disabled on this device.")
        catalog = self._local_media_catalog()
        items = catalog.get("items", [])

        def browser_asset(value):
            return ("/api/asset/" + value.rsplit("/", 1)[-1]
                    if isinstance(value, str) and value.startswith("/asset/") else value)

        for item in items:
            for key in ("poster", "backdrop", "thumbnail", "showPoster", "showBackdrop",
                        "genreArtwork", "creatorArtwork"):
                item[key] = browser_asset(item.get(key))
            item_id = quote(str(item.get("id", "")), safe="")
            for index, variant in enumerate(item.get("variants", [])):
                variant["url"] = f"/api/media/{item_id}/{index}"

        movies = sorted((item for item in items if item.get("kind") == "movie"),
                        key=lambda item: str(item.get("title", "")).casefold())
        series_map: dict[str, dict[str, Any]] = {}
        library_show_ids = {show.title.casefold(): show.media_id for show in self.library.series}
        for item in items:
            if item.get("kind") != "episode":
                continue
            show_title = str(item.get("showTitle") or "Unknown series")
            key = show_title.casefold()
            show_id = library_show_ids.get(key, "series:" + key)
            show = series_map.setdefault(key, {
                "id": show_id, "title": show_title,
                "poster": item.get("showPoster") or item.get("thumbnail"),
                "backdrop": item.get("showBackdrop"), "seasons": {},
                "episodeCount": 0, "favorite": self.db.is_favourite(show_id),
            })
            season_no = max(1, int(item.get("season") or 1))
            season = show["seasons"].setdefault(season_no, {
                "number": season_no, "thumbnail": item.get("showPoster") or item.get("thumbnail"),
                "episodes": [],
            })
            season["episodes"].append(item)
            show["episodeCount"] += 1
        series = []
        for show in series_map.values():
            show["seasons"] = [
                {**season, "episodes": sorted(season["episodes"], key=lambda episode: int(episode.get("episode") or 0))}
                for _, season in sorted(show["seasons"].items())
            ]
            series.append(show)
        series.sort(key=lambda show: show["title"].casefold())

        genre_map: dict[str, dict[str, Any]] = {}
        # Include empty genre folders so the browser has the same category structure as desktop.
        for genre in self.library.other_media:
            genre_map[genre.name.casefold()] = {
                "name": genre.name, "artwork": browser_asset(self._asset_url(genre.artwork)),
                "creators": [], "itemCount": 0, "watchedCount": 0,
            }
        for item in items:
            if item.get("kind") != "other-media":
                continue
            genre_name = str(item.get("genre") or "Other media")
            genre = genre_map.setdefault(genre_name.casefold(), {
                "name": genre_name, "artwork": item.get("genreArtwork"),
                "creators": [], "itemCount": 0, "watchedCount": 0,
            })
            creator_name = str(item.get("creator") or "Unknown creator")
            creator = next((entry for entry in genre["creators"]
                            if entry["name"].casefold() == creator_name.casefold()), None)
            if creator is None:
                creator = {"name": creator_name, "artwork": item.get("creatorArtwork"),
                           "items": [], "itemCount": 0, "watchedCount": 0}
                genre["creators"].append(creator)
            creator["items"].append(item)
            creator["itemCount"] += 1
            creator["watchedCount"] += int(bool(item.get("watched")))
            genre["itemCount"] += 1
            genre["watchedCount"] += int(bool(item.get("watched")))
        other_media = sorted(genre_map.values(), key=lambda genre: genre["name"].casefold())
        for genre in other_media:
            genre["creators"].sort(key=lambda creator: creator["name"].casefold())
            for creator in genre["creators"]:
                creator["items"].sort(key=lambda item: item["title"].casefold())

        continue_watching = [item for item in items
                             if item.get("progress", {}).get("positionMs", 0) > 30_000
                             and not item.get("progress", {}).get("completed", False)]
        continue_watching.sort(key=lambda item: item.get("progress", {}).get("updatedAt") or 0, reverse=True)
        recently_watched = [item for item in items
                            if item.get("progress", {}).get("positionMs", 0) > 0
                            or item.get("progress", {}).get("completed", False)]
        recently_watched.sort(key=lambda item: item.get("progress", {}).get("updatedAt") or 0, reverse=True)
        favorites = [item for item in items if item.get("favorite")]
        # The desktop app allows whole series to be added to My List. Include those
        # collection cards in the browser portal as well as individual media.
        favorites.extend({**show, "kind": "series"} for show in series if show.get("favorite"))
        return {
            "deviceId": catalog.get("deviceId"), "deviceName": catalog.get("deviceName"),
            "language": self.language, "defaultResolution": self.default_resolution,
            "items": items, "movies": movies, "series": series, "otherMedia": other_media,
            "continueWatching": continue_watching[:30], "recentlyWatched": recently_watched[:30],
            "favorites": favorites, "counts": {"movies": len(movies), "series": len(series),
                "episodes": sum(show["episodeCount"] for show in series),
                "otherMedia": sum(genre["itemCount"] for genre in other_media)},
        }

    def remote_variant_info(self, media_id: str, variant: int) -> dict[str, Any] | None:
        with self._lock:
            info = self._remote_media.get(media_id)
            if not info or not self.media_sharing_enabled or self.peer_network is None:
                return None
            live_peer = next((p for p in self.peer_network.peers()
                              if p["deviceId"] == info["peerId"]), None)
            if not live_peer:
                return None
            variants = info["variants"]
            if variant < 0 or variant >= len(variants):
                return None
            return {
                "address": live_peer["address"], "port": live_peer["port"],
                "sourceId": info["sourceId"], "sourceVariant": variant,
                "variant": variants[variant], "peerId": info["peerId"],
            }

    def _set_loading(self, progress: int, message: str) -> None:
        with self._lock:
            self._loading_progress = max(0, min(100, int(progress)))
            self._loading_message = str(message)

    def start_startup(self) -> None:
        """Clear stale cache and scan the HDD in the background, never before the UI appears."""
        if self._startup_thread and self._startup_thread.is_alive():
            return

        def worker():
            try:
                self._set_loading(4, "Tijdelijke cache veilig leegmaken…")
                self.cache.clear(lambda fraction: self._set_loading(
                    4 + int(fraction * 5), "Tijdelijke cache veilig leegmaken…"
                ))
                if self.root and self.root.is_dir():
                    self.set_library(self.root, persist=False)
                else:
                    self._set_loading(100, "Startpagina klaarmaken…")
                    with self._lock:
                        self._loading = False
            except Exception as exc:
                with self._lock:
                    self._loading = False
                    self._loading_message = f"Opstartfout: {exc}"
        self._startup_thread = threading.Thread(target=worker, name="StreamBoxStartup", daemon=True)
        self._startup_thread.start()

    def set_cache_settings(self, enabled: bool, max_mb: int) -> dict[str, Any]:
        max_mb = max(64, min(16384, int(max_mb)))
        with self._lock:
            self.cache.configure(bool(enabled), max_mb)
            self.db.set_setting("cache_enabled", "1" if enabled else "0")
            self.db.set_setting("cache_max_mb", str(max_mb))
            return self.cache.stats()

    @staticmethod
    def _asset_key(path: Path) -> str:
        return hashlib.sha256(str(path.resolve()).encode("utf-8", "surrogatepass")).hexdigest()[:24]

    def _asset_url(self, path: Path | None) -> str | None:
        if not path or not path.is_file():
            return None
        key = self._asset_key(path)
        self._assets[key] = path.resolve()
        return f"/asset/{key}"

    @staticmethod
    def _variant_label(label: str) -> str:
        return label.replace("P", "p") if label.upper().endswith("P") else label

    def _register_item(self, media_id: str, title: str, kind: str, variants, poster=None,
                       backdrop=None, thumbnail=None, show_title=None, season=None, episode=None,
                       genre=None, creator=None):
        valid_variants = []
        for variant in variants:
            path = variant.path.resolve()
            try:
                stat = path.stat()
            except OSError:
                continue
            if not path.is_file():
                continue
            # Read container duration once per file. This matters for HDD libraries.
            duration_ms = mp4_duration_ms(path)
            valid_variants.append((path, variant, stat.st_size, duration_ms))
        variant_paths = [entry[0] for entry in valid_variants]
        self._media[media_id] = variant_paths
        progress = self.db.get_progress(media_id)
        item = {
            "id": media_id,
            "title": title,
            "kind": kind,
            "poster": self._asset_url(poster),
            "backdrop": self._asset_url(backdrop),
            "thumbnail": self._asset_url(thumbnail),
            "variants": [
                {"label": self._variant_label(variant.label), "url": f"/media/{quote(media_id, safe='')}/{i}",
                 "durationMs": duration_ms, "size": size,
                 "mimeType": mimetypes.guess_type(path.name)[0] or "application/octet-stream"}
                for i, (path, variant, size, duration_ms) in enumerate(valid_variants)
            ],
            "durationMs": next((entry[3] for entry in valid_variants if entry[3] > 0), 0),
            "isRemote": False,
            "progress": self._progress_json(progress),
            "watched": bool(progress and progress.completed),
            "favorite": self.db.is_favourite(media_id),
        }
        if show_title is not None:
            item["showTitle"] = show_title
        if season is not None:
            item["season"] = season
        if episode is not None:
            item["episode"] = episode
        if genre is not None:
            item["genre"] = genre
        if creator is not None:
            item["creator"] = creator
        self._items[media_id] = item
        return item

    @staticmethod
    def _progress_json(progress):
        if not progress:
            return {"positionMs": 0, "durationMs": 0, "completed": False, "fraction": 0, "updatedAt": None}
        return {
            "positionMs": progress.position_ms,
            "durationMs": progress.duration_ms,
            "completed": progress.completed,
            "fraction": progress.fraction,
            "updatedAt": progress.updated_at,
        }

    def set_library(self, root: str | Path, *, persist: bool = True) -> dict[str, Any]:
        folder = Path(root).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError("De gekozen map bestaat niet.")
        with self._lock:
            self.root = folder
            if persist:
                self.db.set_setting("library_root", str(folder))
            self._loading = True
            self._loading_progress = 10
            self._loading_message = "Bibliotheek op je HDD doorzoeken…"
        try:
            def progress(percent: int, message: str):
                self._set_loading(percent, message)

            library = scan_library(folder, progress_callback=progress)
            with self._lock:
                self.library = library
                self._media.clear()
                self._assets.clear()
                self._items.clear()
                self._set_loading(91, "Posters, thumbnails en kijkgeschiedenis koppelen…")
                for movie in self.library.movies:
                    self._register_item(movie.media_id, movie.title, "movie", movie.variants,
                                        movie.poster, movie.backdrop, movie.poster)
                for show in self.library.series:
                    for season in show.seasons:
                        for episode in season.episodes:
                            self._register_item(
                                episode.media_id, episode.title, "episode", episode.variants,
                                thumbnail=episode.thumbnail or season.thumbnail or show.poster,
                                show_title=show.title, season=season.number, episode=episode.episode_number,
                            )
                            self._items[episode.media_id]["showPoster"] = self._asset_url(show.poster)
                            self._items[episode.media_id]["showBackdrop"] = self._asset_url(show.backdrop)
                for genre in self.library.other_media:
                    for creator in genre.creators:
                        for media in creator.items:
                            self._register_item(
                                media.media_id, media.title, "other-media", media.variants,
                                thumbnail=media.thumbnail, genre=genre.name, creator=creator.name,
                            )
                self._refresh_progress_and_favourites()
                self._loading_progress = 100
                self._loading_message = "Je bibliotheek is klaar!"
                self._loading = False
                return self.state()
        except Exception:
            with self._lock:
                self._loading = False
            raise

    def _refresh_progress_and_favourites(self):
        for media_id, item in self._items.items():
            progress = self.db.get_progress(media_id)
            item["progress"] = self._progress_json(progress)
            item["watched"] = bool(progress and progress.completed)
            item["favorite"] = self.db.is_favourite(media_id)

    def _remote_items(self):
        """Build ephemeral remote records from live peer catalogs; never copy media."""
        remote_movies: list[dict[str, Any]] = []
        remote_episodes: dict[str, list[dict[str, Any]]] = {}
        remote_all_items: list[dict[str, Any]] = []
        remote_genres: dict[tuple[str, str], dict[str, Any]] = {}
        remote_map: dict[str, dict[str, Any]] = {}
        if not self.media_sharing_enabled or not self.peer_network:
            self._remote_media = {}
            return remote_movies, remote_episodes, remote_genres, remote_all_items
        seen_source_ids = set(self._items)
        for peer in self.peer_network.peers():
            base = f"http://{peer['address']}:{peer['port']}"
            for source in peer.get("catalog", []):
                source_id = str(source.get("id", ""))
                if not source_id or source_id in seen_source_ids:
                    continue
                seen_source_ids.add(source_id)
                remote_id = f"remote:{peer['deviceId']}:{source_id}"
                source_variants = source.get("variants") or []
                if not source_variants:
                    continue
                variants = []
                for index, variant in enumerate(source_variants):
                    variants.append({
                        "label": variant.get("label") or f"Versie {index + 1}",
                        "url": f"/remote/{quote(remote_id, safe='')}/{index}",
                        "bitrateKbps": int(variant.get("bitrateKbps") or 0),
                        "size": int(variant.get("size") or 0),
                        "mimeType": variant.get("mimeType") or "application/octet-stream",
                    })
                def remote_asset(path):
                    return f"{base}{path}" if path else None
                progress = self._progress_json(self.db.get_progress(remote_id))
                item = {
                    "id": remote_id, "sourceId": source_id, "title": source.get("title") or "Onbekende titel",
                    "kind": source.get("kind") or "movie", "poster": remote_asset(source.get("poster")),
                    "backdrop": remote_asset(source.get("backdrop")),
                    "thumbnail": remote_asset(source.get("thumbnail")),
                    "durationMs": int(source.get("durationMs") or 0),
                    "variants": variants, "progress": progress, "watched": bool(progress["completed"]),
                    "favorite": self.db.is_favourite(remote_id), "isRemote": True,
                    "sourceDevice": peer["name"], "sourcePeerId": peer["deviceId"],
                    "peerBandwidthMbps": peer.get("bandwidthMbps", 0),
                }
                if source.get("showTitle") is not None:
                    item["showTitle"] = source.get("showTitle")
                    item["showPoster"] = remote_asset(source.get("showPoster"))
                    item["showBackdrop"] = remote_asset(source.get("showBackdrop"))
                    item["season"] = int(source.get("season") or 1)
                    item["episode"] = int(source.get("episode") or 1)
                if source.get("genre") is not None:
                    item["genre"] = source.get("genre")
                    item["creator"] = source.get("creator")
                    item["genreArtwork"] = remote_asset(source.get("genreArtwork"))
                    item["creatorArtwork"] = remote_asset(source.get("creatorArtwork"))
                remote_map[remote_id] = {
                    "peerId": peer["deviceId"], "sourceId": source_id,
                    "variants": source_variants,
                }
                remote_all_items.append(item)
                if item["kind"] == "movie":
                    remote_movies.append(item)
                elif item["kind"] == "episode":
                    key = str(item["showTitle"]).casefold()
                    remote_episodes.setdefault(key, []).append(item)
                elif item["kind"] == "other-media":
                    genre_key = (peer["deviceId"], str(item["genre"] or "Andere media"))
                    genre = remote_genres.setdefault(genre_key, {
                        "name": genre_key[1], "artwork": item.get("genreArtwork"), "creators": {},
                        "items": [], "remote": True, "sourceDevice": peer["name"],
                    })
                    creator_name = str(item.get("creator") or "Maker onbekend")
                    creator = genre["creators"].setdefault(creator_name, {
                        "name": creator_name, "artwork": item.get("creatorArtwork"), "itemCount": 0,
                        "watchedCount": 0, "items": [],
                    })
                    creator["items"].append(item)
                    creator["itemCount"] += 1
                    creator["watchedCount"] += int(bool(item["watched"]))
                    genre["items"].append(item)
        self._remote_media = remote_map
        return remote_movies, remote_episodes, remote_genres, remote_all_items

    def state(self) -> dict[str, Any]:
        with self._lock:
            movies = []
            for movie in self.library.movies:
                movies.append(self._items.get(movie.media_id, {}))
            series = []
            for show in self.library.series:
                seasons = []
                all_episode_items = []
                for season in show.seasons:
                    episodes = [self._items[e.media_id] for e in season.episodes if e.media_id in self._items]
                    all_episode_items.extend(episodes)
                    seasons.append({
                        "number": season.number,
                        "thumbnail": self._asset_url(season.thumbnail or show.poster),
                        "episodes": episodes,
                    })
                show_progress = [e for e in all_episode_items if e["progress"]["positionMs"] > 30_000 and not e["progress"]["completed"]]
                latest = max(show_progress, key=lambda e: e["progress"]["updatedAt"] or 0, default=None)
                series.append({
                    "id": show.media_id,
                    "title": show.title,
                    "poster": self._asset_url(show.poster),
                    "backdrop": self._asset_url(show.backdrop),
                    "seasons": seasons,
                    "favorite": self.db.is_favourite(show.media_id),
                    "latestEpisode": latest,
                    "episodeCount": len(all_episode_items),
                })
            other_media = []
            other_media_items = []
            for genre in self.library.other_media:
                creators = []
                genre_items = []
                genre_watched = 0
                for creator in genre.creators:
                    creator_items = [self._items[item.media_id] for item in creator.items if item.media_id in self._items]
                    creator_items.sort(key=lambda item: item["title"].casefold())
                    creator_watched = sum(1 for item in creator_items if item["watched"])
                    creators.append({
                        "name": creator.name,
                        "artwork": self._asset_url(creator.artwork),
                        "itemCount": len(creator_items),
                        "watchedCount": creator_watched,
                        "items": creator_items,
                    })
                    genre_items.extend(creator_items)
                    genre_watched += creator_watched
                other_media_items.extend(genre_items)
                other_media.append({
                    "name": genre.name,
                    "artwork": self._asset_url(genre.artwork),
                    "itemCount": len(genre_items),
                    "watchedCount": genre_watched,
                    "creators": creators,
                    "items": genre_items,
                })

            remote_movies, remote_episode_groups, remote_genre_groups, remote_all_items = self._remote_items()
            movies.extend(remote_movies)
            for show_key, episodes in remote_episode_groups.items():
                show_title = str(episodes[0]["showTitle"])
                peer_names = sorted({str(episode.get("sourceDevice") or "Ander apparaat") for episode in episodes})
                peer_name = ", ".join(peer_names)
                show_id = f"remote-series:{show_key}"
                season_map: dict[int, list[dict[str, Any]]] = {}
                for episode_item in episodes:
                    season_map.setdefault(int(episode_item.get("season") or 1), []).append(episode_item)
                remote_seasons = [
                    {"number": number, "thumbnail": episodes[0].get("showPoster"),
                     "episodes": sorted(values, key=lambda x: int(x.get("episode") or 0))}
                    for number, values in sorted(season_map.items())
                ]
                episode_count = sum(len(season["episodes"]) for season in remote_seasons)
                show_progress = [e for season in remote_seasons for e in season["episodes"]
                                 if e["progress"]["positionMs"] > 30_000 and not e["progress"]["completed"]]
                latest = max(show_progress, key=lambda e: e["progress"]["updatedAt"] or 0, default=None)
                existing = next((show for show in series if show["title"].casefold() == show_key), None)
                if existing:
                    for remote_season in remote_seasons:
                        target = next((s for s in existing["seasons"] if s["number"] == remote_season["number"]), None)
                        if target:
                            known = {e["id"] for e in target["episodes"]}
                            target["episodes"].extend(e for e in remote_season["episodes"] if e["id"] not in known)
                            target["episodes"].sort(key=lambda episode: int(episode.get("episode") or 0))
                        else:
                            existing["seasons"].append(remote_season)
                    existing["seasons"].sort(key=lambda s: s["number"])
                    existing["episodeCount"] = sum(len(s["episodes"]) for s in existing["seasons"])
                    if latest:
                        existing["latestEpisode"] = latest
                else:
                    series.append({
                        "id": show_id, "title": show_title, "poster": episodes[0].get("showPoster"),
                        "backdrop": episodes[0].get("showBackdrop"), "seasons": remote_seasons,
                        "favorite": False, "latestEpisode": latest, "episodeCount": episode_count,
                        "isRemote": True, "sourceDevice": peer_name,
                    })
            for (peer_id, genre_name), remote_genre in remote_genre_groups.items():
                target_genre = next((genre for genre in other_media
                                     if str(genre["name"]).casefold() == str(genre_name).casefold()), None)
                if target_genre is None:
                    target_genre = {
                        "name": genre_name, "artwork": remote_genre.get("artwork"),
                        "itemCount": 0, "watchedCount": 0, "creators": [], "items": [],
                        "remote": True, "sourceDevice": remote_genre["sourceDevice"],
                    }
                    other_media.append(target_genre)
                elif not target_genre.get("artwork") and remote_genre.get("artwork"):
                    target_genre["artwork"] = remote_genre["artwork"]
                known_genre_ids = {item["id"] for item in target_genre["items"]}
                for remote_item in remote_genre["items"]:
                    if remote_item["id"] not in known_genre_ids:
                        target_genre["items"].append(remote_item)
                        known_genre_ids.add(remote_item["id"])
                        other_media_items.append(remote_item)
                for remote_creator in remote_genre["creators"].values():
                    target_creator = next((creator for creator in target_genre["creators"]
                                           if str(creator["name"]).casefold() == str(remote_creator["name"]).casefold()), None)
                    if target_creator is None:
                        target_creator = {
                            "name": remote_creator["name"], "artwork": remote_creator.get("artwork"),
                            "itemCount": 0, "watchedCount": 0, "items": [],
                        }
                        target_genre["creators"].append(target_creator)
                    elif not target_creator.get("artwork") and remote_creator.get("artwork"):
                        target_creator["artwork"] = remote_creator["artwork"]
                    known_creator_ids = {item["id"] for item in target_creator["items"]}
                    target_creator["items"].extend(item for item in remote_creator["items"]
                                                    if item["id"] not in known_creator_ids)
                    target_creator["itemCount"] = len(target_creator["items"])
                    target_creator["watchedCount"] = sum(1 for item in target_creator["items"] if item["watched"])
                target_genre["creators"].sort(key=lambda creator: str(creator["name"]).casefold())
                target_genre["items"].sort(key=lambda item: str(item["title"]).casefold())
                target_genre["itemCount"] = len(target_genre["items"])
                target_genre["watchedCount"] = sum(1 for item in target_genre["items"] if item["watched"])

            continue_items = []
            available_remote = {item["id"]: item for item in remote_all_items}
            for progress in self.db.continue_watching(50):
                item = self._items.get(progress.media_id) or available_remote.get(progress.media_id) or next((x for x in movies + other_media_items
                    if x["id"] == progress.media_id), None)
                if item:
                    continue_items.append({**item, "progress": self._progress_json(progress)})
            recent_items = []
            for progress in self.db.all_progress()[:60]:
                item = self._items.get(progress.media_id) or available_remote.get(progress.media_id) or next((x for x in movies + other_media_items
                    if x["id"] == progress.media_id), None)
                if item and (progress.position_ms > 0 or progress.completed):
                    recent_items.append({**item, "progress": self._progress_json(progress)})
            favorites = [
                {**item, "favorite": True}
                for item in self._items.values() if self.db.is_favourite(item["id"])
            ]
            for remote_item in [item for item in remote_all_items if item.get("favorite")]:
                favorites.append({**remote_item, "favorite": True})
            for show in series:
                if show["favorite"]:
                    favorites.append({
                        "id": show["id"], "title": show["title"], "kind": "series",
                        "poster": show["poster"], "backdrop": show["backdrop"], "favorite": True,
                    })
            featured = None
            if series:
                featured = next((s for s in series if s["backdrop"]), series[0])
                featured = {**featured, "kind": "series"}
            elif movies:
                featured = {**movies[0], "kind": "movie"}
            elif other_media_items:
                featured = {**other_media_items[0], "kind": "other-media"}
            return {
                "root": str(self.root) if self.root else "",
                "configured": self.root is not None,
                "loading": self._loading,
                "loadingProgress": self._loading_progress,
                "loadingMessage": self._loading_message,
                "cache": self.cache.stats(),
                "network": self.network_state(),
                "browserShare": self.browser_share_state(),
                "ui": self.ui_preferences(),
                "counts": {
                    "movies": len(movies),
                    "series": len(series),
                    "episodes": sum(s["episodeCount"] for s in series),
                    "otherMedia": len(other_media_items),
                    "otherMediaWatched": sum(1 for item in other_media_items if item["watched"]),
                },
                "movies": movies,
                "series": series,
                "otherMedia": other_media,
                "otherMediaItems": other_media_items,
                "continueWatching": continue_items,
                "recentlyWatched": recent_items,
                "favorites": favorites,
                "featured": featured,
            }

    def video_path(self, media_id: str, variant: int) -> Path | None:
        with self._lock:
            paths = self._media.get(media_id, [])
            if 0 <= variant < len(paths) and paths[variant].is_file():
                return paths[variant]
            return None

    def asset_path(self, asset_id: str) -> Path | None:
        with self._lock:
            path = self._assets.get(asset_id)
            return path if path and path.is_file() else None

    def save_progress(self, data: dict[str, Any]) -> dict[str, Any]:
        media_id = str(data.get("id", ""))
        with self._lock:
            paths = self._media.get(media_id, [])
            remote = self._remote_media.get(media_id)
            if not paths and not remote:
                raise ValueError("Deze video staat niet meer in de bibliotheek.")
            variant = max(0, min(int(data.get("variant", 0)), (len(paths) if paths else len(remote["variants"])) - 1))
            position = max(0, int(float(data.get("positionMs", data.get("position", 0)))))
            duration = max(0, int(float(data.get("durationMs", data.get("duration", 0)))))
            source_path = paths[variant] if paths else f"remote://{remote['peerId']}/{remote['sourceId']}"
            self.db.save_progress(media_id, source_path, position, duration)
            progress = self.db.get_progress(media_id)
            if media_id in self._items:
                self._items[media_id]["progress"] = self._progress_json(progress)
                self._items[media_id]["watched"] = bool(progress and progress.completed)
            return self._progress_json(progress)

    def save_browser_progress(self, data: dict[str, Any]) -> dict[str, Any]:
        """Persist playback progress from the shared browser portal for local media only."""
        media_id = str(data.get("id", ""))
        with self._lock:
            if media_id not in self._items or media_id not in self._media:
                raise ValueError("This item is not part of the shared local library.")
        return self.save_progress(data)

    def mark_watched(self, media_id: str) -> None:
        with self._lock:
            paths = self._media.get(media_id, [])
            remote = self._remote_media.get(media_id)
            if not paths and not remote:
                raise ValueError("Video niet gevonden.")
            source_path = str(paths[0]) if paths else f"remote://{remote['peerId']}/{remote['sourceId']}"
            self.db.mark_watched(media_id, source_path)
            self._refresh_progress_and_favourites()

    def toggle_favorite(self, media_id: str) -> bool:
        with self._lock:
            enabled = self.db.toggle_favourite(media_id)
            if media_id in self._items:
                self._items[media_id]["favorite"] = enabled
            return enabled

    def close(self):
        if self.browser_share_host:
            self.browser_share_host.stop()
        if self.peer_network:
            self.peer_network.stop()
        thread = self._startup_thread
        if thread and thread.is_alive():
            thread.join(timeout=1.0)
        # Do not close a SQLite connection still used by a background scan.
        # The daemon worker is terminated with the app process if it has not finished.
        if not thread or not thread.is_alive():
            self.db.close()
