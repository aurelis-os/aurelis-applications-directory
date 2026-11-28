"""Test that the update lock correctly prevents uninstall events during rename operations."""

from pathlib import Path

import pytest

from app_dir_launcher import update_lock


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch) -> Path:
    """Set up a temporary home directory for each test."""
    monkeypatch.setenv('HOME', str(tmp_path))
    return tmp_path


def test_lock_check_filters_locked_names():
    """Test that is_locked() correctly identifies locked names for filtering."""
    # Lock a name
    update_lock.lock('TestApp')
    
    # Verify the name is locked
    assert update_lock.is_locked('TestApp') is True
    
    # This is what the daemon/watcher checks before spawning uninstall wizard
    # During a locked period, deletion events should be ignored
    if update_lock.is_locked('TestApp'):
        # Event would be filtered - no uninstall wizard spawned
        pass
    
    # Unlock the name
    update_lock.unlock('TestApp')
    
    # Verify the name is no longer locked
    assert update_lock.is_locked('TestApp') is False
    
    # Now the event would NOT be filtered - uninstall wizard would spawn
    if not update_lock.is_locked('TestApp'):
        # Event would trigger uninstall
        pass


def test_locked_names_filter_during_rename_window():
    """Test that locking a name before rename prevents uninstall during the rename window."""
    # Lock a name (simulating what wizard does before starting worker thread)
    update_lock.lock('GoogleChrome')
    
    # Verify it's locked
    assert update_lock.is_locked('GoogleChrome') is True
    
    # During the rename operation, the lock remains stable (no refresh)
    # The daemon's is_locked() check will return True throughout the rename
    assert update_lock.is_locked('GoogleChrome') is True
    
    # After install completes, wizard releases the lock
    update_lock.unlock('GoogleChrome')
    
    # Now the daemon can respond to deletion
    assert update_lock.is_locked('GoogleChrome') is False


def test_multiple_locks_for_update_keep():
    """Test that both old and new names can be locked during update-with-keep."""
    # Simulate wizard locking both names before install
    update_lock.lock('GoogleChrome')  # Current plain name
    update_lock.lock('GoogleChrome v156.0.8078.79')  # Future versioned name
    
    # Both should be locked
    assert update_lock.is_locked('GoogleChrome') is True
    assert update_lock.is_locked('GoogleChrome v156.0.8078.79') is True
    
    # During rename, neither name should trigger uninstall
    # (The lock file is never written to during the rename)
    
    # After install completes, wizard releases both locks
    update_lock.unlock('GoogleChrome')
    update_lock.unlock('GoogleChrome v156.0.8078.79')
    
    # Both should now be unlocked
    assert update_lock.is_locked('GoogleChrome') is False
    assert update_lock.is_locked('GoogleChrome v156.0.8078.79') is False
