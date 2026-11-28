"""Tests for update_lock."""

import time
from pathlib import Path

import pytest

from app_dir_launcher import update_lock


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv('HOME', str(tmp_path))
    return tmp_path


def test_lock_unlock():
    update_lock.lock('Foo')
    assert update_lock.is_locked('Foo') is True
    update_lock.unlock('Foo')
    assert update_lock.is_locked('Foo') is False


def test_lock_expires(monkeypatch):
    update_lock.lock('Foo')
    real_time = time.time
    monkeypatch.setattr(time, 'time', lambda: real_time() + update_lock.LOCK_TTL_SECONDS + 1)
    assert update_lock.is_locked('Foo') is False


def test_old_list_format_is_ignored(home: Path):
    f = home / '.config' / 'applications-directory-launcher' / 'lock.json'
    f.parent.mkdir(parents=True)
    f.write_text('["Foo"]')
    assert update_lock.is_locked('Foo') is False


def test_keep_old_releases_all_locks():
    """Test that all locks are released after update-with-keep install completes."""
    # Lock both the plain name and the versioned name (simulating update-with-keep)
    update_lock.lock('Google Chrome')
    update_lock.lock('Google Chrome v156.0.8078.79')

    # Verify both are locked
    assert update_lock.is_locked('Google Chrome') is True
    assert update_lock.is_locked('Google Chrome v156.0.8078.79') is True

    # Simulate release (what the wizard does after successful install)
    update_lock.unlock('Google Chrome')
    update_lock.unlock('Google Chrome v156.0.8078.79')

    # Verify both are unlocked
    assert update_lock.is_locked('Google Chrome') is False
    assert update_lock.is_locked('Google Chrome v156.0.8078.79') is False
