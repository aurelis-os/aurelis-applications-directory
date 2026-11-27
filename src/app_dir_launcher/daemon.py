"""Main daemon loop and single-instance management."""

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

from . import seen, update_lock
from .config import Config
from .installer import AppImageInstaller
from .operations import cleanup_extract_dirs
from .single_instance import SingleInstanceLock
from .uninstaller import AppImageUninstaller
from .watcher import FileWatcher

logger = logging.getLogger(__name__)


class Daemon:
    def __init__(self, config: Config, test_mode: bool = False):
        self.config = config
        self.test_mode = test_mode
        self.running = False
        self.watcher: FileWatcher | None = None
        self.installer = AppImageInstaller(config)
        self.uninstaller = AppImageUninstaller(config)
        self._lock = SingleInstanceLock(test_mode=test_mode)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._wizard_lock = asyncio.Lock()
        self._in_flight: set[Path] = set()

    @staticmethod
    def _has_display() -> bool:
        return bool(os.environ.get('WAYLAND_DISPLAY') or os.environ.get('DISPLAY'))

    async def start(self) -> None:
        if not self._lock.acquire():
            logger.error('Another instance is already running')
            sys.exit(1)

        logger.info('Starting app-dir-launcher daemon')
        self.config.ensure_dirs()
        cleanup_extract_dirs(self.config.install_dir)

        self.watcher = FileWatcher(
            self.config.watch_dir,
            self.config.poll_interval,
            self.config.debounce_seconds,
            self.config.should_ignore,
            is_app_symlink=lambda name: (
                self.uninstaller.find_manifest_by_link_name(name) is not None
            ),
            is_locked=update_lock.is_locked,
        )

        self._loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            self._loop.add_signal_handler(sig, lambda: asyncio.create_task(self.stop()))

        self.running = True
        watcher_task = asyncio.create_task(self.watcher.start(self._handle_event))
        await asyncio.sleep(0)  # let the watcher register its inotify watch first
        await self.watcher.scan_once(self._handle_event)
        await watcher_task
        if self.running:
            logger.error('File watcher stopped unexpectedly')
            sys.exit(1)

    async def stop(self) -> None:
        logger.info('Stopping app-dir-launcher daemon')
        self.running = False
        if self.watcher:
            await self.watcher.stop()
        self._lock.release()

    async def _handle_event(self, path: Path, event_type: str) -> None:
        """Serialize events: one wizard at a time, and never the same path twice at once."""
        key = path
        if key in self._in_flight:
            logger.debug('Already handling %s', path)
            return
        self._in_flight.add(key)
        try:
            async with self._wizard_lock:
                await self._handle_event_unlocked(path, event_type)
        finally:
            self._in_flight.discard(key)

    async def _handle_event_unlocked(self, path: Path, event_type: str) -> None:
        if event_type == 'created':
            if not path.exists():
                return
            if seen.is_seen(path):
                logger.debug('Already handled, not offering again: %s', path)
                return
            logger.info('Detected new AppImage: %s', path)
            if await self._spawn_install_wizard(path):
                seen.mark_seen(path)
        elif event_type == 'deleted':
            from . import update_lock

            if update_lock.is_locked(path.name):
                logger.info('Skipping uninstall for locked file: %s', path.name)
                return
            manifest = self.uninstaller.find_manifest_by_link_name(path.name)
            if not manifest:
                logger.debug('Removed entry is not a managed app link: %s', path.name)
                return
            logger.info('Detected removed app link: %s', path.name)
            desktop_path = self.uninstaller.desktop_path_for(manifest)
            if desktop_path.exists():
                await self._spawn_uninstall_wizard(desktop_path, path)
            else:
                logger.error('Desktop file not found: %s', desktop_path)

    async def _spawn_install_wizard(self, appimage_path: Path) -> bool:
        """Spawn the install wizard as a subprocess and handle exit codes."""
        if not self._has_display():
            logger.error(
                'No DISPLAY or WAYLAND_DISPLAY in the service environment; cannot show the '
                'install wizard for %s. Run: systemctl --user import-environment DISPLAY '
                'WAYLAND_DISPLAY XAUTHORITY',
                appimage_path,
            )
            return False
        cmd = [
            sys.executable,
            '-m',
            'app_dir_launcher',
            '--wizard-install',
            str(appimage_path),
        ]
        try:
            proc = await asyncio.create_subprocess_exec(*cmd)
            returncode = await proc.wait()
            if returncode == 0:
                logger.info('Install wizard completed successfully for %s', appimage_path)
            elif returncode == 1:
                logger.info('Install wizard cancelled for %s', appimage_path)
            elif returncode == 2:
                logger.error('Install wizard failed for %s', appimage_path)
                from .utils import notify

                notify('App Dir Launcher', f'Failed to install {appimage_path.name}')
            else:
                logger.error(
                    'Install wizard exited with unknown code %d for %s', returncode, appimage_path
                )
            return True
        except Exception as e:
            logger.error('Failed to spawn install wizard for %s: %s', appimage_path, e)
            return False

    async def _spawn_uninstall_wizard(
        self, desktop_path: Path, original_symlink: Path | None = None
    ) -> None:
        """Spawn the uninstall wizard as a subprocess and handle exit codes."""
        if not self._has_display():
            logger.error(
                'No DISPLAY or WAYLAND_DISPLAY in the service environment; cannot show the '
                'uninstall wizard for %s. Run: systemctl --user import-environment DISPLAY '
                'WAYLAND_DISPLAY XAUTHORITY',
                desktop_path,
            )
            return
        cmd = [
            sys.executable,
            '-m',
            'app_dir_launcher',
            '--wizard-uninstall',
            str(desktop_path),
        ]
        if original_symlink:
            cmd.extend(['--original-symlink', str(original_symlink)])
        try:
            proc = await asyncio.create_subprocess_exec(*cmd)
            returncode = await proc.wait()
            if returncode == 0:
                logger.info('Uninstall wizard completed successfully for %s', desktop_path)
            elif returncode == 1:
                logger.info('Uninstall wizard cancelled for %s', desktop_path)
                if original_symlink:
                    self._recreate_uninstall_symlink(original_symlink, desktop_path)
            elif returncode == 2:
                logger.error('Uninstall wizard failed for %s', desktop_path)
                from .utils import notify

                notify('App Dir Launcher', f'Failed to uninstall {desktop_path.stem}')
            else:
                logger.error(
                    'Uninstall wizard exited with unknown code %d for %s', returncode, desktop_path
                )
        except Exception as e:
            logger.error('Failed to spawn uninstall wizard for %s: %s', desktop_path, e)

    def _recreate_uninstall_symlink(self, original_symlink: Path, desktop_path: Path) -> None:
        """Put back the exact link the user removed, when the uninstall was cancelled."""
        try:
            if original_symlink.exists() or original_symlink.is_symlink():
                return
            original_symlink.symlink_to(desktop_path)
            logger.info('Recreated link: %s -> %s', original_symlink, desktop_path)
        except OSError as e:
            logger.error('Failed to recreate link %s: %s', original_symlink, e)

    def run_once(self) -> None:
        self.config.ensure_dirs()
        cleanup_extract_dirs(self.config.install_dir)
        self.watcher = FileWatcher(
            self.config.watch_dir,
            self.config.poll_interval,
            self.config.debounce_seconds,
            self.config.should_ignore,
            is_app_symlink=lambda name: (
                self.uninstaller.find_manifest_by_link_name(name) is not None
            ),
            is_locked=update_lock.is_locked,
        )
        asyncio.run(self.watcher.scan_once(self._handle_event))
