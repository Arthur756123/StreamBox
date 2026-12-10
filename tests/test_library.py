from pathlib import Path

from library import scan_library, normalise_key


def _touch(path: Path, content: bytes = b"media"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def test_scans_series_seasons_variants_and_thumbnails(tmp_path):
    root = tmp_path / "Media"
    episode_name = "Friends - S1 E1 - The One Where Monica Gets a Roommate"
    _touch(root / "Series" / "Friends" / "1080p" / "S1" / f"{episode_name}.mp4")
    _touch(root / "Series" / "Friends" / "720p" / "S1" / f"{episode_name}.mp4")
    _touch(root / "Series" / "Friends" / "1080p" / "Thumbnails" / "S1" / f"{episode_name}.jpg")
    _touch(root / "Series" / "Friends" / "Thumbnails" / "Friends.jpg")
    _touch(root / "Series" / "Friends" / "Thumbnails" / "S1.jpg")

    library = scan_library(root)

    assert len(library.series) == 1
    show = library.series[0]
    assert show.title == "Friends"
    assert show.poster is not None and show.poster.name == "Friends.jpg"
    assert len(show.seasons) == 1
    season = show.seasons[0]
    assert season.number == 1
    assert season.thumbnail is not None and season.thumbnail.name == "S1.jpg"
    assert len(season.episodes) == 1
    episode = season.episodes[0]
    assert episode.episode_number == 1
    assert episode.title == "The One Where Monica Gets a Roommate"
    assert len(episode.variants) == 2
    assert episode.preferred_variant.label == "1080P"
    assert episode.thumbnail is not None


def test_scans_movies_and_groups_quality_variants(tmp_path):
    root = tmp_path / "Media"
    _touch(root / "Films" / "Inception" / "1080p" / "Inception.mp4")
    _touch(root / "Films" / "Inception" / "2160p" / "Inception.mkv")

    library = scan_library(root)

    assert len(library.movies) == 1
    movie = library.movies[0]
    assert movie.title == "Inception"
    assert len(movie.variants) == 2
    assert movie.preferred_variant.label == "2160P"


def test_normalise_key_ignores_resolution_suffix():
    assert normalise_key("My.Show.1080p") == normalise_key("My Show 720p")


def test_episode_numbers_are_sorted_numerically_across_seasons(tmp_path):
    root = tmp_path / "Media"
    base = root / "Series" / "Demo" / "1080p"
    _touch(base / "S1" / "Demo - S1 E10 - Tien.mp4")
    _touch(base / "S1" / "Demo - S1 E2 - Twee.mp4")
    _touch(base / "S2" / "Demo - S02E01 - Nieuwe start.mp4")

    library = scan_library(root)
    show = library.series[0]
    assert [season.number for season in show.seasons] == [1, 2]
    assert [episode.episode_number for episode in show.seasons[0].episodes] == [2, 10]
    assert show.seasons[1].episodes[0].title == "Nieuwe start"


def test_scans_other_media_by_genre_creator_and_groups_resolution_variants(tmp_path):
    root = tmp_path / "Media"
    creator = root / "Andere media" / "ASMR" / "Angelic Lofi ASMR"
    title = "ASMR 1 HOUR of SPIT PAINTING & INVISIBLE SLIME trigger (slow and fast) SUPER TINGLY"
    _touch(creator / "1080p" / f"{title} [1080p].mp4")
    _touch(creator / "720p" / f"{title} [720p].mp4")
    thumb = creator / "Thumbnails" / f"{title} [1080p].png"
    _touch(thumb, b"png-image")

    library = scan_library(root)

    assert len(library.other_media) == 1
    genre = library.other_media[0]
    assert genre.name == "ASMR"
    assert len(genre.creators) == 1
    creator_result = genre.creators[0]
    assert creator_result.name == "Angelic Lofi ASMR"
    assert len(creator_result.items) == 1
    item = creator_result.items[0]
    assert "(slow and fast)" in item.title
    assert len(item.variants) == 2
    assert item.preferred_variant.label == "1080P"
    assert item.thumbnail == thumb


def test_other_media_ids_are_scoped_by_genre_and_creator(tmp_path):
    root = tmp_path / "Media"
    _touch(root / "Andere media" / "ASMR" / "Creator A" / "1080p" / "Relax.mp4")
    _touch(root / "Andere media" / "Natuur documentaires" / "Creator B" / "1080p" / "Relax.mp4")

    library = scan_library(root)
    items = [item for genre in library.other_media for creator in genre.creators for item in creator.items]

    assert len(items) == 2
    assert len({item.media_id for item in items}) == 2
    assert {item.genre for item in items} == {"ASMR", "Natuur documentaires"}


def test_other_media_does_not_parse_episode_like_titles_as_seasons(tmp_path):
    root = tmp_path / "Media"
    _touch(root / "Andere media" / "Natuur documentaires" / "Maker" / "1080p" / "Ocean - S1 E1 - Deep Blue.mp4")
    library = scan_library(root)
    genre = library.other_media[0]
    item = genre.creators[0].items[0]
    assert item.title == "Ocean - S1 E1 - Deep Blue"
    assert item.media_id.startswith("other:")
    assert library.series == []
    assert library.media_count == 1


def test_empty_other_media_genre_folder_remains_available(tmp_path):
    root = tmp_path / "Media"
    (root / "Andere media" / "Natuur documentaires").mkdir(parents=True)
    library = scan_library(root)
    assert len(library.other_media) == 1
    assert library.other_media[0].name == "Natuur documentaires"
    assert library.other_media[0].creators == []


def test_scans_other_media_genre_and_creator_artwork_next_to_folders(tmp_path):
    root = tmp_path / "Media"
    other = root / "Andere media"
    genre = other / "ASMR"
    creator = genre / "Angelic Lofi ASMR"
    genre_art = other / "ASMR.png"
    creator_art = genre / "Angelic Lofi ASMR.png"
    video = creator / "1080p" / "Relaxing Sounds.mp4"
    _touch(genre_art, b"genre-png")
    _touch(creator_art, b"creator-png")
    _touch(video)

    library = scan_library(root)

    assert len(library.other_media) == 1
    scanned_genre = library.other_media[0]
    assert scanned_genre.artwork == genre_art
    assert len(scanned_genre.creators) == 1
    scanned_creator = scanned_genre.creators[0]
    assert scanned_creator.artwork == creator_art
    assert scanned_creator.items[0].title == "Relaxing Sounds"


def test_scans_other_media_artwork_case_insensitively(tmp_path):
    root = tmp_path / "Media"
    other = root / "Andere media"
    genre = other / "ASMR"
    creator = genre / "Maker"
    _touch(other / "asmr.PNG", b"genre")
    _touch(genre / "maker.JpG", b"creator")
    _touch(creator / "1080p" / "Clip.mp4")

    scanned = scan_library(root).other_media[0]
    assert scanned.artwork.name == "asmr.PNG"
    assert scanned.creators[0].artwork.name == "maker.JpG"
