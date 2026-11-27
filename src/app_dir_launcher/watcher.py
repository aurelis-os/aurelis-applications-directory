"""File watcher using inotify with polling fallback."""

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import inotify.adapters
import inotify.constants

from .utils import is_appimage, wait_for_stable_size

logger = logging.getLogger(__name__)

IN_ALL_EVENTS = (
    inotify.constants.IN_CREATE
    | inotify.constants.IN_DELETE
    | inotify.constants.IN_MOVED_TO
    | inotify.constants.IN_MOVED_FROM
    | inotify.constants.IN_CLOSE_WRITE
    | inotify.constants.IN_ATTRIB
)

EventCallback = Callable[[Path, str], Awaitable[None]]
AppSymlinkCheck = Callable[[str], bool]
LockCheck = Callable[[str], bool]


def is_desktop_file(file_path: Path) -> bool:
    """Check if a file is a .desktop file or a symlink pointing to one."""
    if file_path.suffix.lower() == '.desktop':
        return True
    try:
        if file_path.is_symlink():
            target = file_path.resolve()
            return target.suffix.lower() == '.desktop'
    except OSError:
        pass
    return False


def is_watched_file(file_path: Path) -> bool:
    """Check if a file should be watched (AppImage or .desktop)."""
    return is_appimage(file_path) or is_desktop_file(file_path)


class FileWatcher:
    def __init__(
        self,
        watch_dir: Path,
        poll_interval: int,
        debounce_seconds: int,
        should_ignore: Callable[[Path], bool],
        is_app_symlink: AppSymlinkCheck | None = None,
        is_locked: LockCheck | None = None,
    ):
        self.watch_dir = watch_dir
        self.poll_interval = poll_interval
        self.debounce_seconds = debounce_seconds
        self.should_ignore = should_ignore
        self._is_app_symlink = is_app_symlink
        self._is_locked = is_locked
        self._inotify: inotify.adapters.Inotify | None = None
        self._running = False
        self._pending_files: dict[Path, str] = {}
        self._lock = threading.Lock()
        self._debounce_thread: threading.Thread | None = None
        self._stop_debounce = threading.Event()
        self._poll_task: asyncio.Task | None = None
        self._inotify_task: asyncio.Task | None = None
        self._last_scan: dict[str, float] = {}
        self._callback: EventCallback | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    async def start(self, callback: EventCallback) -> None:
        self._callback = callback
        self._loop = asyncio.get_running_loop()
        self._running = True
        self.watch_dir.mkdir(parents=True, exist_ok=True)

        try:
            self._init_inotify()
            self._inotify_task = asyncio.create_task(self._inotify_loop())
            logger.info('Started inotify watcher on %s', self.watch_dir)
        except (OSError, PermissionError) as e:
            logger.warning('inotify unavailable, falling back to polling: %s', e)
            self._poll_task = asyncio.create_task(self._poll_loop())
            logger.info(
                'Started polling watcher on %s (interval: %ds)', self.watch_dir, self.poll_interval
            )

        try:
            if self._inotify_task:
                await self._inotify_task
            elif self._poll_task:
                await self._poll_task
        except asyncio.CancelledError:
            pass

    async def stop(self) -> None:
        self._running = False
        self._stop_debounce.set()
        if self._debounce_thread and self._debounce_thread.is_alive():
            self._debounce_thread.join(timeout=5)
        for task in (self._inotify_task, self._poll_task):
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        if self._inotify is not None:
            try:
                self._inotify.remove_watch(str(self.watch_dir))
            except Exception:
                pass
            self._inotify = None
        logger.info('File watcher stopped')

    async def scan_once(self, callback: EventCallback) -> None:
        self._callback = callback
        self._loop = asyncio.get_running_loop()
        await self._scan_directory_sync()
        await self._process_pending()

    async def _process_pending(self) -> None:
        ready = []
        with self._lock:
            pending = list(self._pending_files.items())

        for path, event_type in pending:
            if event_type == 'deleted' or not path.exists():
                ready.append((path, 'deleted'))
                with self._lock:
                    self._pending_files.pop(path, None)
            elif event_type == 'created':
                stable = await asyncio.get_running_loop().run_in_executor(
                    None, wait_for_stable_size, path, 0.5, self.debounce_seconds
                )
                if stable:
                    ready.append((path, 'created'))
                    with self._lock:
                        self._pending_files.pop(path, None)

        for path, event_type in ready:
            try:
                await self._callback(path, event_type)
            except Exception as e:
                logger.error('Error handling event for %s: %s', path, e)

    def _init_inotify(self) -> None:
        self._inotify = inotify.adapters.Inotify()
        self._inotify.add_watch(str(self.watch_dir), mask=IN_ALL_EVENTS)

    async def _inotify_loop(self) -> None:
        assert self._inotify is not None
        loop = asyncio.get_running_loop()
        while self._running:
            try:
                events = await loop.run_in_executor(None, self._read_inotify_events)
                for path, event_type in events:
                    if self.should_ignore(path):
                        continue
                    if event_type == 'deleted':
                        # Check if link is locked (update in progress) - check name first, before file type
                        if self._is_locked and self._is_locked(path.name):
                            logger.debug('Skipping deleted event for locked link: %s', path.name)
                            continue
                        if self._is_app_symlink and self._is_app_symlink(path.name):
                            logger.info('Detected deleted app symlink: %s', path.name)
                            self._schedule_immediate(path, 'deleted')
                        elif is_desktop_file(path):
                            self._schedule_immediate(path, 'deleted')
                        else:
                            self._schedule_debounce(path)
                    elif is_appimage(path):
                        self._schedule_debounce(path)
            except asyncio.CancelledError:
                raise
            except OSError:
                if not self._running:
                    break
                logger.exception('inotify read failed; watcher stopping')
                raise

    def _read_inotify_events(self) -> list[tuple[Path, str]]:
        assert self._inotify is not None
        events = []
        for event in self._inotify.event_gen(yield_nones=False, timeout_s=1.0):
            _, mask, _, name = event
            if not name:
                continue

            mask_flags = set(mask) if isinstance(mask, list) else {mask}
            if mask_flags & {'IN_CREATE', 'IN_MOVED_TO'}:
                path = self.watch_dir / name
                events.append((path, 'created'))
            elif mask_flags & {'IN_DELETE', 'IN_MOVED_FROM'}:
                path = self.watch_dir / name
                events.append((path, 'deleted'))
        return events

    def _schedule_immediate(self, path: Path, event_type: str) -> None:
        with self._lock:
            self._pending_files[path] = event_type

        if self._debounce_thread is None or not self._debounce_thread.is_alive():
            self._stop_debounce.clear()
            self._debounce_thread = threading.Thread(target=self._debounce_loop, daemon=True)
            self._debounce_thread.start()

    async def _poll_loop(self) -> None:
        while self._running:
            await self._scan_directory()
            await asyncio.sleep(self.poll_interval)

    async def _scan_directory(self) -> None:
        current = {}
        try:
            for entry in self.watch_dir.iterdir():
                if self.should_ignore(entry) or not is_watched_file(entry):
                    continue
                try:
                    mtime = entry.stat().st_mtime
                    current[entry.name] = mtime
                except OSError:
                    continue
        except OSError:
            return

        for name, mtime in current.items():
            path = self.watch_dir / name
            if is_appimage(path):
                if name not in self._last_scan:
                    self._schedule_debounce(path)
                elif self._last_scan[name] != mtime:
                    self._schedule_debounce(path)

        for name in self._last_scan:
            if name not in current:
                path = self.watch_dir / name
                # Check if link is locked (update in progress) - check name first, before file type
                if self._is_locked and self._is_locked(name):
                    logger.debug('Skipping deleted event for locked link: %s', name)
                    continue
                if is_desktop_file(path):
                    self._schedule_immediate(path, 'deleted')
                else:
                    self._schedule_debounce(path)

        self._last_scan = current

    async def _scan_directory_sync(self) -> None:
        current = {}
        try:
            for entry in self.watch_dir.iterdir():
                if self.should_ignore(entry) or not is_watched_file(entry):
                    continue
                try:
                    mtime = entry.stat().st_mtime
                    current[entry.name] = mtime
                except OSError:
                    continue
        except OSError:
            return

        for name, mtime in current.items():
            path = self.watch_dir / name
            if is_appimage(path):
                if name not in self._last_scan:
                    with self._lock:
                        self._pending_files[path] = 'created'
                elif self._last_scan[name] != mtime:
                    with self._lock:
                        self._pending_files[path] = 'created'

        for name in self._last_scan:
            if name not in current:
                path = self.watch_dir / name
                # Check if link is locked (update in progress) - check name first, before file type
                if self._is_locked and self._is_locked(name):
                    logger.debug('Skipping deleted event for locked link: %s', name)
                    continue
                if is_desktop_file(path):
                    with self._lock:
                        self._pending_files[path] = 'deleted'
                else:
                    with self._lock:
                        self._pending_files[path] = 'created'

        self._last_scan = current

    def _schedule_debounce(self, path: Path) -> None:
        with self._lock:
            self._pending_files[path] = 'created'

        if self._debounce_thread is None or not self._debounce_thread.is_alive():
            self._stop_debounce.clear()
            self._debounce_thread = threading.Thread(target=self._debounce_loop, daemon=True)
            self._debounce_thread.start()

    def _dispatch(self, path: Path, event_type: str) -> None:
        if not (self._loop and self._callback):
            return
        future = asyncio.run_coroutine_threadsafe(self._callback(path, event_type), self._loop)
        future.add_done_callback(self._log_future_error)

    @staticmethod
    def _log_future_error(future) -> None:
        if future.cancelled():
            return
        exc = future.exception()
        if exc is not None:
            logger.error('Event handler failed: %r', exc, exc_info=exc)

    def _debounce_loop(self) -> None:
        while not self._stop_debounce.is_set():
            time.sleep(0.5)

            with self._lock:
                pending = list(self._pending_files.items())

            for file_path, event_type in pending:
                if event_type == 'deleted' or not file_path.exists():
                    with self._lock:
                        self._pending_files.pop(file_path, None)
                    self._dispatch(file_path, 'deleted')
                    continue

                if wait_for_stable_size(
                    file_path, interval=0.5, stable_duration=self.debounce_seconds
                ):
                    with self._lock:
                        self._pending_files.pop(file_path, None)
                    self._dispatch(file_path, 'created')
