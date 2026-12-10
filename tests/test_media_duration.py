import struct
from pathlib import Path

from library import mp4_duration_ms


def atom(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind) + body


def test_reads_mp4_version_zero_movie_duration(tmp_path: Path):
    # fullbox version/flags, creation, modification, timescale, duration
    mvhd = atom(b"mvhd", b"\x00\x00\x00\x00" + struct.pack(">IIII", 0, 0, 1000, 135400))
    file_path = tmp_path / "demo.mp4"
    file_path.write_bytes(atom(b"ftyp", b"isom0000") + atom(b"moov", mvhd))
    assert mp4_duration_ms(file_path) == 135400


def test_reads_mp4_version_one_movie_duration(tmp_path: Path):
    body = b"\x01\x00\x00\x00" + struct.pack(">QQIQ", 0, 0, 1000, 3723000)
    file_path = tmp_path / "long.mp4"
    file_path.write_bytes(atom(b"moov", atom(b"mvhd", body)))
    assert mp4_duration_ms(file_path) == 3723000


def test_non_mp4_or_missing_duration_returns_zero(tmp_path: Path):
    file_path = tmp_path / "bad.mp4"
    file_path.write_bytes(b"not an mp4")
    assert mp4_duration_ms(file_path) == 0
    assert mp4_duration_ms(tmp_path / "missing.mp4") == 0
