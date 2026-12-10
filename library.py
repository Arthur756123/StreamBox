"""Local media-library scanner for StreamBox.

Understands a root folder containing optional Films/, Series/ and Andere media/ directories.
Series episodes are grouped by SxxExx; Other media is grouped by genre, creator and title.
Multiple resolution files are kept as variants for all supported media types.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import re
import os
import unicodedata
from typing import Iterable

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".m4v", ".wmv", ".webm", ".mpg", ".mpeg", ".ts", ".m2ts"}
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
SEASON_RE = re.compile(r"^(?:S|Season\s*)(\d{1,2})$", re.IGNORECASE)
EPISODE_RE = re.compile(r"S\s*(\d{1,2})\s*[-_. ]*E\s*(\d{1,3})", re.IGNORECASE)
RESOLUTION_RE = re.compile(r"(?i)(?<![a-z0-9])(2160p|1080p|720p|480p|4k|uhd|hd)(?![a-z0-9])")


@dataclass(frozen=True)
class MediaVariant:
    path: Path
    label: str


@dataclass
class Episode:
    media_id: str
    show_title: str
    season_number: int
    episode_number: int
    title: str
    variants: list[MediaVariant] = field(default_factory=list)
    thumbnail: Path | None = None

    @property
    def preferred_variant(self) -> MediaVariant:
        return sorted(self.variants, key=lambda v: resolution_rank(v.label), reverse=True)[0]


@dataclass
class Season:
    number: int
    episodes: list[Episode] = field(default_factory=list)
    thumbnail: Path | None = None


@dataclass
class Series:
    media_id: str
    title: str
    folder: Path
    seasons: list[Season] = field(default_factory=list)
    poster: Path | None = None
    backdrop: Path | None = None


@dataclass
class Movie:
    media_id: str
    title: str
    variants: list[MediaVariant]
    folder: Path
    poster: Path | None = None
    backdrop: Path | None = None

    @property
    def preferred_variant(self) -> MediaVariant:
        return sorted(self.variants, key=lambda v: resolution_rank(v.label), reverse=True)[0]


@dataclass
class OtherMediaItem:
    media_id: str
    title: str
    genre: str
    creator: str
    variants: list[MediaVariant] = field(default_factory=list)
    thumbnail: Path | None = None

    @property
    def preferred_variant(self) -> MediaVariant:
        return sorted(self.variants, key=lambda v: resolution_rank(v.label), reverse=True)[0]


@dataclass
class OtherMediaCreator:
    name: str
    items: list[OtherMediaItem] = field(default_factory=list)
    artwork: Path | None = None


@dataclass
class OtherMediaGenre:
    name: str
    creators: list[OtherMediaCreator] = field(default_factory=list)
    artwork: Path | None = None


@dataclass
class Library:
    root: Path
    movies: list[Movie] = field(default_factory=list)
    series: list[Series] = field(default_factory=list)
    other_media: list[OtherMediaGenre] = field(default_factory=list)

    @property
    def media_count(self) -> int:
        return (len(self.movies)
                + sum(sum(len(se.episodes) for se in show.seasons) for show in self.series)
                + sum(len(creator.items) for genre in self.other_media for creator in genre.creators))


def normalise_key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = value.casefold()
    value = RESOLUTION_RE.sub("", value)
    value = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", value)
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    return value or "media"


def clean_title(stem: str) -> str:
    title = RESOLUTION_RE.sub("", stem)
    title = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", title)
    title = re.sub(r"[._]+", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" -_")
    return title or stem


def resolution_label(path: Path) -> str:
    for part in reversed(path.parts):
        match = RESOLUTION_RE.search(part)
        if match:
            value = match.group(1).lower()
            return {"4k": "4K", "uhd": "UHD", "hd": "HD"}.get(value, value.upper())
    return "Origineel"


def resolution_rank(label: str) -> int:
    return {"4K": 2160, "2160P": 2160, "UHD": 2100, "1080P": 1080, "HD": 900, "720P": 720, "480P": 480}.get(label.upper(), 600)


def _walk_video_files(folder: Path, progress=None) -> Iterable[Path]:
    if not folder.exists():
        return []
    result: list[Path] = []
    seen = 0
    excluded = {"thumbnails", "thumbnail", "sample", "extras", "featurettes"}
    for current, directories, filenames in os.walk(folder):
        directories[:] = [name for name in directories if name.casefold() not in excluded]
        for filename in filenames:
            path = Path(current) / filename
            if path.suffix.lower() not in VIDEO_EXTENSIONS:
                continue
            result.append(path)
            seen += 1
            if progress and seen % 150 == 0:
                progress(seen)
    return sorted(result, key=lambda p: str(p).casefold())


def _find_image(candidates: Iterable[Path]) -> Path | None:
    """Resolve artwork to the real directory entry, preserving original casing on Windows.

    pathlib.is_file() on Windows accepts case-insensitive spelling and would return
    the caller's synthetic candidate path (e.g. ASMR.png) even if the actual entry
    is named asmr.PNG. Enumerating the directory first avoids that mismatch.
    """
    for candidate in candidates:
        if candidate.suffix.lower() not in IMAGE_EXTENSIONS:
            continue
        parent = candidate.parent
        if not parent.is_dir():
            continue
        try:
            entries = [child for child in parent.iterdir()
                       if child.is_file() and child.suffix.lower() in IMAGE_EXTENSIONS]
        except OSError:
            continue
        exact = next((child for child in entries if child.name == candidate.name), None)
        if exact:
            return exact
        folded = next((child for child in entries if child.name.casefold() == candidate.name.casefold()), None)
        if folded:
            return folded
        # Fallback for artwork with a matching stem but a different supported image extension.
        by_stem = next((child for child in entries if child.stem.casefold() == candidate.stem.casefold()), None)
        if by_stem:
            return by_stem
    return None


def mp4_duration_ms(path: str | Path) -> int:
    """Read the MP4/MOV movie-header duration without decoding media.

    This is metadata-only and performs bounded seeks, so HDD scans stay cheap.
    Returns 0 for containers that do not expose an ISO-BMFF mvhd atom.
    """
    import struct
    try:
        file_path = Path(path)
        file_size = file_path.stat().st_size
        with file_path.open("rb") as stream:
            def atoms(start: int, end: int):
                pos = start
                while pos + 8 <= end:
                    stream.seek(pos)
                    header = stream.read(8)
                    if len(header) != 8:
                        break
                    size32, atom_type = struct.unpack(">I4s", header)
                    header_size = 8
                    if size32 == 1:
                        ext = stream.read(8)
                        if len(ext) != 8:
                            break
                        atom_size = struct.unpack(">Q", ext)[0]
                        header_size = 16
                    elif size32 == 0:
                        atom_size = end - pos
                    else:
                        atom_size = size32
                    if atom_size < header_size or pos + atom_size > end:
                        break
                    yield atom_type, pos + header_size, pos + atom_size
                    pos += atom_size

            moov = next((atom for atom in atoms(0, file_size) if atom[0] == b"moov"), None)
            if not moov:
                return 0
            _, moov_start, moov_end = moov
            mvhd = next((atom for atom in atoms(moov_start, moov_end) if atom[0] == b"mvhd"), None)
            if not mvhd:
                return 0
            _, body, end = mvhd
            stream.seek(body)
            header = stream.read(min(40, end - body))
            if len(header) < 20:
                return 0
            version = header[0]
            if version == 1:
                if len(header) < 32:
                    return 0
                timescale = struct.unpack(">I", header[20:24])[0]
                duration = struct.unpack(">Q", header[24:32])[0]
            else:
                timescale = struct.unpack(">I", header[12:16])[0]
                duration = struct.unpack(">I", header[16:20])[0]
            return int(duration * 1000 / timescale) if timescale else 0
    except (OSError, ValueError, OverflowError):
        return 0


def _poster_candidates(folder: Path, title: str, resolution_dirs: list[Path] | None = None) -> tuple[Path | None, Path | None]:
    thumbs = folder / "Thumbnails"
    poster = _find_image([
        thumbs / f"{title}.jpg", thumbs / f"{title}.png", thumbs / f"{title}.webp",
        folder / f"{title}.jpg", folder / "poster.jpg", folder / "cover.jpg", folder / "folder.jpg",
    ])
    backdrop_candidates = [folder / "fanart.jpg", folder / "backdrop.jpg", folder / "background.jpg"]
    if resolution_dirs:
        for directory in resolution_dirs:
            backdrop_candidates.extend([directory / "fanart.jpg", directory / "backdrop.jpg"])
            poster_candidates = directory / "Thumbnails" / f"{title}.jpg"
            if poster is None:
                poster = _find_image([poster_candidates, directory / "poster.jpg"])
    backdrop = _find_image(backdrop_candidates)
    return poster, backdrop


def _episode_thumbnail(show_folder: Path, video_path: Path) -> Path | None:
    stem = video_path.stem
    candidates = [
        show_folder / "Thumbnails" / "1080p" / f"{stem}.jpg",
        show_folder / "Thumbnails" / f"{stem}.jpg",
        video_path.parent / "Thumbnails" / video_path.parent.name / f"{stem}.jpg",
        video_path.parent.parent / "Thumbnails" / video_path.parent.name / f"{stem}.jpg",
    ]
    # The supplied structure stores images under <quality>/Thumbnails/S1/.
    for parent in [video_path.parent, *video_path.parents[:3]]:
        season_name = video_path.parent.name if SEASON_RE.match(video_path.parent.name) else None
        if not season_name:
            season_name = next((p.name for p in video_path.parents if SEASON_RE.match(p.name)), None)
        if season_name:
            candidates.append(parent / "Thumbnails" / season_name / f"{stem}.jpg")
    return _find_image(candidates)


def _season_thumbnail(show_folder: Path, season_number: int) -> Path | None:
    name = f"S{season_number}"
    candidates = [
        show_folder / "Thumbnails" / f"{name}.jpg",
        show_folder / "Thumbnails" / f"{name}.png",
    ]
    for quality in show_folder.iterdir() if show_folder.is_dir() else []:
        if quality.is_dir() and quality.name.casefold() != "thumbnails":
            candidates.extend([quality / "Thumbnails" / f"{name}.jpg", quality / "Thumbnails" / f"{name}.png"])
    return _find_image(candidates)


def _other_media_key(stem: str) -> str:
    """Stable grouping key that removes resolution tags but keeps title qualifiers."""
    value = re.sub(r"(?i)\[(?:2160p|1080p|720p|480p|4k|uhd|hd)\]", " ", stem)
    value = re.sub(r"(?i)(?<![a-z0-9])(2160p|1080p|720p|480p|4k|uhd|hd)(?![a-z0-9])", " ", value)
    value = unicodedata.normalize("NFKC", value).casefold()
    value = re.sub(r"[^\w]+", "-", value, flags=re.UNICODE).replace("_", "-").strip("-")
    if value:
        return value
    digest = hashlib.sha1(stem.encode("utf-8", "surrogatepass")).hexdigest()[:12]
    return f"item-{digest}"


def _clean_other_title(stem: str) -> str:
    """Keep descriptive punctuation/parentheses; strip only quality labels."""
    value = re.sub(r"(?i)\[(?:2160p|1080p|720p|480p|4k|uhd|hd)\]", " ", stem)
    value = re.sub(r"(?i)(?<![a-z0-9])(2160p|1080p|720p|480p|4k|uhd|hd)(?![a-z0-9])", " ", value)
    value = re.sub(r"[._]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip(" -_")
    return value or stem


def _named_folder_artwork(parent: Path, folder_name: str) -> Path | None:
    """Find a category/creator image stored beside its matching directory.

    Examples:
      Andere media/ASMR.png beside Andere media/ASMR/
      Andere media/ASMR/Angelic Lofi ASMR.png beside the creator directory.
    """
    return _find_image([parent / f"{folder_name}{ext}" for ext in IMAGE_EXTENSIONS])


def _other_media_thumbnail(creator_folder: Path, paths: list[Path]) -> Path | None:
    """Find creator-level or quality-level thumbnails, including PNG/WebP images."""
    candidates: list[Path] = []
    thumbnail_roots = [creator_folder / "Thumbnails"]
    for media_path in paths:
        thumbnail_roots.extend([
            media_path.parent / "Thumbnails",
            creator_folder / "Thumbnails" / media_path.parent.name,
            media_path.parent / "Thumbnails" / media_path.parent.name,
        ])
        for root in thumbnail_roots:
            for ext in IMAGE_EXTENSIONS:
                candidates.append(root / f"{media_path.stem}{ext}")
    found = _find_image(candidates)
    if found:
        return found

    wanted = {_other_media_key(path.stem) for path in paths}
    # Images may use a different file extension or letter casing than the video.
    checked: set[Path] = set()
    for root in thumbnail_roots:
        try:
            resolved = root.resolve()
            if resolved in checked or not resolved.is_dir():
                continue
            checked.add(resolved)
            for image_path in resolved.iterdir():
                if image_path.is_file() and image_path.suffix.lower() in IMAGE_EXTENSIONS:
                    if _other_media_key(image_path.stem) in wanted:
                        return image_path
        except OSError:
            continue
    return None


def _scan_other_media(folder: Path, progress_callback=None) -> list[OtherMediaGenre]:
    genres: list[OtherMediaGenre] = []
    if not folder.is_dir():
        return genres

    try:
        genre_folders = sorted(
            (p for p in folder.iterdir() if p.is_dir() and p.name.casefold() not in {"thumbnails", "extras"}),
            key=lambda p: p.name.casefold(),
        )
    except OSError:
        return genres
    for genre_index, genre_folder in enumerate(genre_folders):
        if progress_callback:
            progress_callback(82 + int(5 * genre_index / max(1, len(genre_folders))),
                              f"Andere media · genre {genre_folder.name} doorzoeken…")
        genre = OtherMediaGenre(
            name=clean_title(genre_folder.name),
            artwork=_named_folder_artwork(folder, genre_folder.name),
        )
        try:
            creator_folders = sorted(
                (p for p in genre_folder.iterdir() if p.is_dir() and p.name.casefold() not in {"thumbnails", "extras"}),
                key=lambda p: p.name.casefold(),
            )
        except OSError:
            continue
        # Also support files placed directly inside a genre folder: group those under a neutral creator.
        try:
            direct_files = sorted(
                (p for p in genre_folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXTENSIONS),
                key=lambda p: p.name.casefold(),
            )
        except OSError:
            direct_files = []
        creator_sources: list[tuple[str, Path | None, list[Path]]] = []
        for creator_folder in creator_folders:
            files = list(_walk_video_files(creator_folder))
            if files:
                creator_sources.append((clean_title(creator_folder.name), creator_folder, files))
        if direct_files:
            creator_sources.append(("Algemeen", genre_folder, direct_files))

        for creator_name, creator_folder, files in creator_sources:
            groups: dict[str, list[Path]] = {}
            for path in files:
                groups.setdefault(_other_media_key(path.stem), []).append(path)
            creator_artwork = (
                _named_folder_artwork(genre_folder, creator_folder.name)
                if creator_folder is not None else None
            )
            creator = OtherMediaCreator(name=creator_name, artwork=creator_artwork)
            for key, variants_paths in sorted(groups.items(), key=lambda entry: _clean_other_title(entry[1][0].stem).casefold()):
                variants_paths.sort(
                    key=lambda path: (resolution_rank(resolution_label(path)), str(path).casefold()),
                    reverse=True,
                )
                thumbnail = _other_media_thumbnail(creator_folder or genre_folder, variants_paths)
                creator.items.append(OtherMediaItem(
                    media_id=f"other:{_other_media_key(genre.name)}:{_other_media_key(creator_name)}:{key}",
                    title=_clean_other_title(variants_paths[0].stem),
                    genre=genre.name,
                    creator=creator_name,
                    variants=[MediaVariant(path, resolution_label(path)) for path in variants_paths],
                    thumbnail=thumbnail,
                ))
            creator.items.sort(key=lambda item: item.title.casefold())
            if creator.items:
                genre.creators.append(creator)
        # Keep empty genre folders visible in the library so folders such as
        # "Natuur documentaires" appear before the first video is added.
        genres.append(genre)
    return genres


def scan_library(root: str | Path, progress_callback=None) -> Library:
    """Scan a selected library root without changing any media files."""
    root = Path(root).expanduser().resolve()

    def report(percent: int, message: str) -> None:
        if progress_callback:
            progress_callback(percent, message)

    report(12, "Films op je HDD zoeken…")
    library = Library(root=root)
    films_dir = root / "Films"
    series_dir = root / "Series"

    if films_dir.is_dir():
        movie_groups: dict[str, list[Path]] = {}
        for path in _walk_video_files(
            films_dir,
            progress=lambda count: report(min(34, 16 + count // 300), f"Films zoeken… {count} videobestanden gevonden"),
        ):
            key = normalise_key(path.stem)
            # If a folder contains a single movie, its folder name is a better stable title.
            parent = path.parent
            parent_name = parent.name if parent != films_dir else ""
            if parent_name and normalise_key(parent_name) == key:
                key = normalise_key(parent_name)
            movie_groups.setdefault(key, []).append(path)

        for key, paths in movie_groups.items():
            paths.sort(key=lambda p: (resolution_rank(resolution_label(p)), str(p).casefold()), reverse=True)
            first = paths[0]
            title = clean_title(first.stem)
            if first.parent.name.casefold() not in {"films", "film"} and normalise_key(first.parent.name) == key:
                title = clean_title(first.parent.name)
            variants = [MediaVariant(p, resolution_label(p)) for p in paths]
            poster_candidates = [
                first.parent / "Thumbnails" / f"{first.stem}.jpg",
                first.parent / f"{first.stem}.jpg",
                first.parent / "poster.jpg", first.parent / "cover.jpg",
                films_dir / "Thumbnails" / f"{title}.jpg",
            ]
            backdrop_candidates = [first.parent / "fanart.jpg", first.parent / "backdrop.jpg"]
            # Also inspect the movie folder above a quality subfolder (e.g. Films/Title/1080p/...).
            for ancestor in list(first.parents)[1:4]:
                poster_candidates.extend([
                    ancestor / "Thumbnails" / f"{title}.jpg",
                    ancestor / "poster.jpg", ancestor / "cover.jpg", ancestor / f"{title}.jpg",
                ])
                backdrop_candidates.extend([ancestor / "fanart.jpg", ancestor / "backdrop.jpg"])
            poster = _find_image(poster_candidates)
            backdrop = _find_image(backdrop_candidates)
            library.movies.append(Movie(f"movie:{key}", title, variants, first.parent, poster, backdrop))

    report(38, "Series en seizoenen op je HDD zoeken…")
    if series_dir.is_dir():
        show_folders = [p for p in series_dir.iterdir() if p.is_dir() and p.name.casefold() not in {"thumbnails", "extras"}]
        show_folders = sorted(show_folders, key=lambda p: p.name.casefold())
        for show_index, show_folder in enumerate(show_folders):
            base_progress = 40 + int(38 * show_index / max(1, len(show_folders)))
            report(base_progress, f"Serie {show_index + 1} van {len(show_folders)}: {show_folder.name}")
            show_title = clean_title(show_folder.name)
            resolution_dirs = [p for p in show_folder.iterdir() if p.is_dir() and p.name.casefold() not in {"thumbnails", "extras"}]
            episodes_by_key: dict[tuple[int, int], list[Path]] = {}
            episode_titles: dict[tuple[int, int], str] = {}
            for path in _walk_video_files(
                show_folder,
                progress=lambda count, base=base_progress, title=show_folder.name: report(
                    min(80, base + min(5, count // 300)), f"{title}: {count} bestanden gecontroleerd"
                ),
            ):
                match = EPISODE_RE.search(path.stem)
                if not match:
                    # Fallback: season directory S1 plus an E01/E1 token in the name.
                    season_match = next((SEASON_RE.match(p.name) for p in path.parents if SEASON_RE.match(p.name)), None)
                    episode_match = re.search(r"(?i)(?:^|[ ._-])E(?:p)?\s*(\d{1,3})(?:\D|$)", path.stem)
                    if season_match and episode_match:
                        season_no, episode_no = int(season_match.group(1)), int(episode_match.group(1))
                    else:
                        continue
                else:
                    season_no, episode_no = int(match.group(1)), int(match.group(2))
                if season_no < 1 or episode_no < 1:
                    continue
                key = (season_no, episode_no)
                episodes_by_key.setdefault(key, []).append(path)
                # Prefer text after the SxxExx marker as the friendly episode title.
                title_match = EPISODE_RE.search(path.stem)
                if title_match:
                    remainder = path.stem[title_match.end():].strip(" .-_–—")
                    if remainder and key not in episode_titles:
                        episode_titles[key] = clean_title(remainder)

            if not episodes_by_key:
                continue

            seasons_map: dict[int, Season] = {}
            for (season_no, episode_no), paths in sorted(episodes_by_key.items()):
                paths.sort(key=lambda p: (resolution_rank(resolution_label(p)), str(p).casefold()), reverse=True)
                first = paths[0]
                variants = [MediaVariant(p, resolution_label(p)) for p in paths]
                title = episode_titles.get((season_no, episode_no), f"Aflevering {episode_no}")
                episode = Episode(
                    media_id=f"episode:{normalise_key(show_title)}:s{season_no:02d}e{episode_no:02d}",
                    show_title=show_title,
                    season_number=season_no,
                    episode_number=episode_no,
                    title=title,
                    variants=variants,
                    thumbnail=_episode_thumbnail(show_folder, first),
                )
                season = seasons_map.setdefault(season_no, Season(season_no, thumbnail=_season_thumbnail(show_folder, season_no)))
                season.episodes.append(episode)
            for season in seasons_map.values():
                season.episodes.sort(key=lambda e: e.episode_number)
            poster, backdrop = _poster_candidates(show_folder, show_folder.name, resolution_dirs)
            library.series.append(Series(
                media_id=f"series:{normalise_key(show_title)}",
                title=show_title,
                folder=show_folder,
                seasons=sorted(seasons_map.values(), key=lambda s: s.number),
                poster=poster,
                backdrop=backdrop,
            ))

    report(82, "Other media and creators scanning…")
    # English is the default visible category/folder name, while keeping legacy
    # Dutch libraries fully compatible. If both roots exist, merge genres by name.
    other_roots = []
    try:
        other_roots = sorted(
            (entry for entry in root.iterdir()
             if entry.is_dir() and entry.name.casefold() in {"other media", "andere media"}),
            key=lambda entry: (entry.name.casefold() != "other media", entry.name.casefold()),
        )
    except OSError:
        other_roots = []
    merged_genres: dict[str, OtherMediaGenre] = {}
    for other_root in other_roots:
        for scanned_genre in _scan_other_media(other_root, progress_callback=progress_callback):
            genre_key = scanned_genre.name.casefold()
            target_genre = merged_genres.get(genre_key)
            if target_genre is None:
                merged_genres[genre_key] = scanned_genre
                continue
            if target_genre.artwork is None:
                target_genre.artwork = scanned_genre.artwork
            creator_map = {creator.name.casefold(): creator for creator in target_genre.creators}
            for scanned_creator in scanned_genre.creators:
                target_creator = creator_map.get(scanned_creator.name.casefold())
                if target_creator is None:
                    target_genre.creators.append(scanned_creator)
                    creator_map[scanned_creator.name.casefold()] = scanned_creator
                    continue
                if target_creator.artwork is None:
                    target_creator.artwork = scanned_creator.artwork
                known_ids = {item.media_id for item in target_creator.items}
                target_creator.items.extend(item for item in scanned_creator.items if item.media_id not in known_ids)
                target_creator.items.sort(key=lambda item: item.title.casefold())
    library.other_media = sorted(merged_genres.values(), key=lambda genre: genre.name.casefold())

    report(88, "Sorting library and linking artwork…")
    library.movies.sort(key=lambda m: m.title.casefold())
    library.series.sort(key=lambda s: s.title.casefold())
    library.other_media.sort(key=lambda genre: genre.name.casefold())
    report(90, "Bibliotheek bijna klaar…")
    return library
