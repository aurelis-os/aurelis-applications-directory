"""Tests for seen store."""

from pathlib import Path

import pytest

from app_dir_launcher import seen


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv('HOME', str(tmp_path))
    return tmp_path


def test_seen_roundtrip(tmp_path: Path):
    f = tmp_path / 'a.AppImage'
    f.write_text('one')
    assert seen.is_seen(f) is False
    seen.mark_seen(f)
    assert seen.is_seen(f) is True


def test_changed_file_is_not_seen(tmp_path: Path):
    f = tmp_path / 'a.AppImage'
    f.write_text('one')
    seen.mark_seen(f)
    f.write_text('different size now')
    assert seen.is_seen(f) is False


def test_missing_file_is_not_seen(tmp_path: Path):
    assert seen.is_seen(tmp_path / 'nope') is False
    seen.mark_seen(tmp_path / 'nope')  # must not raise
