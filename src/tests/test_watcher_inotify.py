"""Real inotify smoke test (Linux only)."""

import asyncio
import time
from pathlib import Path

import pytest

from app_dir_launcher.watcher import FileWatcher


async def test_new_appimage_is_reported_quickly(tmp_path: Path):
    watch = tmp_path / 'watch'
    watch.mkdir()
    seen: list[tuple[str, str]] = []

    async def callback(path: Path, event_type: str):
        seen.append((path.name, event_type))

    watcher = FileWatcher(watch, 30, 0.2, lambda p: False)
    task = asyncio.create_task(watcher.start(callback))
    try:
        await asyncio.sleep(0.3)
        start = time.monotonic()
        (watch / 'x.AppImage').write_text('data')
        while not seen and time.monotonic() - start < 6:
            await asyncio.sleep(0.1)
        assert ('x.AppImage', 'created') in seen
        assert time.monotonic() - start < 4
    finally:
        await watcher.stop()
        task.cancel()