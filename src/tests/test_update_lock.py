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


def test_rename_refreshes_lock(home: Path, monkeypatch):
    """Test that rename_watch_dir_link refreshes the lock on the old name."""
    import json

    from app_dir_launcher.config import Config
    from app_dir_launcher.operations import InstallOperations

    # Set up config
    watch_dir = home / 'Applications'
    watch_dir.mkdir(parents=True)
    install_dir = home / '.local' / 'share' / 'appimages'
    install_dir.mkdir(parents=True)
    config = Config.load()

    # Create a fake manifest with a watch_dir link
    old_link_name = 'Foo'
    old_link_path = watch_dir / old_link_name
    old_link_path.symlink_to(install_dir / 'Foo-1.0' / 'Foo-1.0.desktop')

    manifest = {
        'id': 'Foo-1.0',
        'name': 'Foo',
        'version': '1.0',
        'entries': [
            {
                'type': 'symlink',
                'path': str(old_link_path),
                'size': 0,
            }
        ],
    }
    manifest_path = install_dir / 'Foo-1.0.manifest'
    manifest_path.write_text(json.dumps(manifest))

    # Lock the old name with a known timestamp
    update_lock.lock(old_link_name)
    original_stamp = update_lock._read()[old_link_name]

    # Advance time slightly
    real_time = time.time
    monkeypatch.setattr(time, 'time', lambda: real_time() + 60)

    # Call rename_watch_dir_link
    ops = InstallOperations(config)
    ops.rename_watch_dir_link(manifest)

    # Verify the lock timestamp for the old name has been updated
    current_stamp = update_lock._read().get(old_link_name)
    assert current_stamp is not None
    assert current_stamp > original_stamp
    assert update_lock.is_locked(old_link_name) is True

    # Verify the rename actually happened
    assert not old_link_path.exists()
    new_link_path = watch_dir / 'Foo v1.0'
    assert new_link_path.is_symlink()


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
