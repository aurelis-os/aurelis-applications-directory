"""Tests for extract module."""

import struct
from pathlib import Path

import pytest

from app_dir_launcher import extract
from app_dir_launcher.extract import ExtractError, extract_appimage, squashfs_offset


def _fake_appimage(path: Path, shoff: int = 128, shentsize: int = 64, shnum: int = 2) -> int:
    header = bytearray(64)
    header[0:4] = b'\x7fELF'
    header[4] = 2  # 64-bit
    header[5] = 1  # little endian
    struct.pack_into('<Q', header, 0x28, shoff)
    struct.pack_into('<HH', header, 0x3A, shentsize, shnum)
    offset = shoff + shentsize * shnum
    data = bytearray(offset + 16)
    data[: len(header)] = header
    data[offset : offset + 4] = b'hsqs'
    path.write_bytes(bytes(data))
    return offset


def test_squashfs_offset_found(tmp_path: Path):
    f = tmp_path / 'a.AppImage'
    expected = _fake_appimage(f)
    assert squashfs_offset(f) == expected


def test_squashfs_offset_rejects_non_elf_and_missing_magic(tmp_path: Path):
    text = tmp_path / 't'
    text.write_text('hello')
    assert squashfs_offset(text) is None
    bad = tmp_path / 'b'
    _fake_appimage(bad)
    data = bytearray(bad.read_bytes())
    data[-16:-12] = b'XXXX'
    bad.write_bytes(bytes(data))
    assert squashfs_offset(bad) is None
    assert squashfs_offset(tmp_path / 'missing') is None


def test_no_unsquashfs_and_no_permission_to_execute_raises(tmp_path: Path, monkeypatch):
    f = tmp_path / 'a.AppImage'
    _fake_appimage(f)
    monkeypatch.setattr(extract.shutil, 'which', lambda name: None)
    with pytest.raises(ExtractError):
        extract_appimage(f, tmp_path, allow_execute=False)
    assert not f.stat().st_mode & 0o111  # the file was not made executable
