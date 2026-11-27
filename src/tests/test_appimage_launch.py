"""Tests for launch preference keys."""

import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from app_dir_launcher.appimage_launch import _file_key  # noqa: E402


def test_key_changes_with_content_and_name(tmp_path: Path):
    a = tmp_path / 'a.AppImage'
    a.write_bytes(b'x' * 100)
    b = tmp_path / 'b.AppImage'
    b.write_bytes(b'x' * 100)
    key_a = _file_key(a)
    assert key_a == _file_key(a)
    assert key_a != _file_key(b)  # different name
    a.write_bytes(b'y' * 100)
    assert _file_key(a) != key_a  # different content


def test_key_depends_on_tail_of_large_files(tmp_path: Path):
    a = tmp_path / 'a.AppImage'
    a.write_bytes(b'x' * (3 * 1024 * 1024))
    key = _file_key(a)
    data = bytearray(a.read_bytes())
    data[-1] = ord('y')
    a.write_bytes(bytes(data))
    assert _file_key(a) != key
