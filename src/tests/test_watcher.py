"""Tests for file watcher."""

import asyncio
from pathlib import Path

import pytest

from app_dir_launcher.utils import is_appimage
from app_dir_launcher.watcher import FileWatcher


@pytest.fixture
def watch_dir(tmp_path: Path) -> Path:
    d = tmp_path / 'watch'
    d.mkdir()
    return d


def test_should_ignore():
    def should_ignore(path: Path) -> bool:
        return path.name.startswith('ignore-')

    watcher = FileWatcher(Path('/tmp'), 30, 2, should_ignore)
    assert watcher.should_ignore(Path('ignore-test.AppImage')) is True
    assert watcher.should_ignore(Path('test.AppImage')) is False


def test_is_appimage_extension():
    """Test that is_appimage detects .appimage extension."""
    assert is_appimage(Path('test.appimage')) is True
    assert is_appimage(Path('test.AppImage')) is True
    assert is_appimage(Path('test.txt')) is False


async def test_scan_once_detects_new_appimage(watch_dir: Path):
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def should_ignore(path: Path) -> bool:
        return False

    watcher = FileWatcher(watch_dir, 30, 0.1, should_ignore)

    test_file = watch_dir / 'new.AppImage'
    test_file.write_text('content')

    await watcher.scan_once(callback)

    # Wait for debounce time
    await asyncio.sleep(0.2)

    assert len(events) == 1
    assert events[0][0].name == 'new.AppImage'
    assert events[0][1] == 'created'


async def test_scan_once_detects_deleted_file(watch_dir: Path):
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def should_ignore(path: Path) -> bool:
        return False

    watcher = FileWatcher(watch_dir, 30, 0.1, should_ignore)

    test_file = watch_dir / 'existing.AppImage'
    test_file.write_text('content')

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)
    events.clear()

    test_file.unlink()

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    assert len(events) == 1
    assert events[0][0].name == 'existing.AppImage'
    assert events[0][1] == 'deleted'


async def test_ignore_patterns(watch_dir: Path):
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def should_ignore(path: Path) -> bool:
        return path.name.startswith('ignore-')

    watcher = FileWatcher(watch_dir, 30, 0.1, should_ignore)

    ignored_file = watch_dir / 'ignore-test.AppImage'
    ignored_file.write_text('content')

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    assert len(events) == 0


async def test_desktop_file_not_detected(watch_dir: Path):
    """Desktop files should not be detected as AppImages."""
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def should_ignore(path: Path) -> bool:
        return False

    watcher = FileWatcher(watch_dir, 30, 0.1, should_ignore)

    desktop_file = watch_dir / 'test.desktop'
    desktop_file.write_text('[Desktop Entry]\nName=Test\n')

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    assert len(events) == 0


async def test_non_appimage_extension_not_detected(watch_dir: Path):
    """Files without .appimage extension should not be detected unless they have magic bytes."""
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def should_ignore(path: Path) -> bool:
        return False

    watcher = FileWatcher(watch_dir, 30, 0.1, should_ignore)

    # Create a file with .txt extension (not an AppImage)
    test_file = watch_dir / 'test.txt'
    test_file.write_text('content')
    test_file.chmod(0o755)

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    assert len(events) == 0


async def test_desktop_file_deletion_detected(watch_dir: Path):
    """Desktop file deletions should be detected to trigger uninstall."""
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def should_ignore(path: Path) -> bool:
        return False

    watcher = FileWatcher(watch_dir, 30, 0.1, should_ignore)

    desktop_file = watch_dir / 'test.desktop'
    desktop_file.write_text('[Desktop Entry]\nName=Test\n')

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)
    events.clear()

    desktop_file.unlink()

    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    assert len(events) == 1
    assert events[0][0].name == 'test.desktop'
    assert events[0][1] == 'deleted'


async def test_dispatch_logs_handler_errors(watch_dir: Path, caplog):
    async def boom(path: Path, event_type: str):
        raise RuntimeError('handler exploded')

    watcher = FileWatcher(watch_dir, 30, 0.1, lambda p: False)
    watcher._callback = boom
    watcher._loop = asyncio.get_running_loop()
    watcher._dispatch(watch_dir / 'x', 'created')
    await asyncio.sleep(0.2)
    assert 'handler exploded' in caplog.text


async def test_process_pending_does_not_block_loop(watch_dir: Path):
    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            await asyncio.sleep(0.05)
            ticks += 1

    async def callback(path: Path, event_type: str):
        pass

    f = watch_dir / 'a.AppImage'
    f.write_text('x')
    watcher = FileWatcher(watch_dir, 30, 0.6, lambda p: False)
    task = asyncio.create_task(ticker())
    await watcher.scan_once(callback)
    task.cancel()
    assert ticks >= 3  # the loop kept running during the 0.6s stability wait


async def test_locked_desktop_file_deletion_ignored(watch_dir: Path):
    """Watcher should not dispatch deletion events for locked desktop files."""
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def is_locked(name: str) -> bool:
        return name == 'locked.desktop'

    watcher = FileWatcher(watch_dir, 30, 0.1, lambda p: False, is_locked=is_locked)

    # Create two desktop files
    locked_file = watch_dir / 'locked.desktop'
    locked_file.write_text('[Desktop Entry]\nName=Locked\n')
    unlocked_file = watch_dir / 'unlocked.desktop'
    unlocked_file.write_text('[Desktop Entry]\nName=Unlocked\n')

    # Initial scan to establish baseline
    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)
    events.clear()

    # Delete both files
    locked_file.unlink()
    unlocked_file.unlink()

    # Scan again
    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    # Only the unlocked file deletion should be reported
    assert len(events) == 1
    assert events[0][0].name == 'unlocked.desktop'
    assert events[0][1] == 'deleted'


async def test_locked_link_deletion_ignored_even_when_target_missing(watch_dir: Path):
    """Lock check should work even when is_desktop_file returns False.
    
    This reproduces the exact bug: during an update-keep rename, the old symlink
    is deleted but its target no longer resolves, so is_desktop_file(path) returns
    False. The lock check must still fire based on filename alone.
    """
    events = []

    async def callback(path: Path, event_type: str):
        events.append((path, event_type))

    def is_locked(name: str) -> bool:
        return name == 'App'  # The plain-name link is locked during rename

    watcher = FileWatcher(watch_dir, 30, 0.1, lambda p: False, is_locked=is_locked)

    # Create a symlink to a desktop file that doesn't exist
    # (simulates the scenario where the target has been moved/deleted)
    broken_link = watch_dir / 'App'
    broken_link.symlink_to('/nonexistent/path/to/App.desktop')

    # Initial scan to establish baseline
    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)
    events.clear()

    # Delete the symlink (while it's locked)
    broken_link.unlink()

    # Scan again
    await watcher.scan_once(callback)
    await asyncio.sleep(0.2)

    # No deletion event should be reported because the link is locked
    assert len(events) == 0

