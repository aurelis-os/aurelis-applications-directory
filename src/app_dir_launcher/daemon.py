"""Main daemon loop and single-instance management."""

import asyncio
import logging
import signal
import sys
from pathlib import Path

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
            is_app_symlink=lambda name: self.uninstaller._find_manifest(name) is not None,
        )

        self._loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT):
            self._loop.add_signal_handler(sig, lambda: asyncio.create_task(self.stop()))

        self.running = True
        await self.watcher.scan_once(self._handle_event)
        await self.watcher.start(self._handle_event)

    async def stop(self) -> None:
        logger.info('Stopping app-dir-launcher daemon')
        self.running = False
        if self.watcher:
            await self.watcher.stop()
        self._lock.release()

    async def _handle_event(self, path: Path, event_type: str) -> None:
        if event_type == 'created':
            logger.info('Detected new AppImage: %s', path)
            await self._spawn_install_wizard(path)
        elif event_type == 'deleted':
            from . import update_lock

            name = path.stem if path.suffix == '.desktop' else path.name
            if update_lock.is_locked(path.name):
                logger.info('Skipping uninstall for locked file: %s', path.name)
                return
            manifest = self.uninstaller._find_manifest(name)
            if manifest:
                logger.info('Detected removed app: %s', name)
                desktop_name = manifest.get('desktop_name')
                if desktop_name:
                    final_name = desktop_name.replace('.desktop', '')
                    desktop_path = self.config.install_dir / final_name / desktop_name
                    if desktop_path.exists():
                        await self._spawn_uninstall_wizard(desktop_path, path)
                    else:
                        logger.error('Desktop file not found: %s', desktop_path)
                else:
                    await self._spawn_uninstall_wizard(path, path)
            elif path.suffix == '.desktop':
                logger.warning('No manifest found for deleted desktop file: %s', name)

    async def _spawn_install_wizard(self, appimage_path: Path) -> None:
        """Spawn the install wizard as a subprocess and handle exit codes."""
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
        except Exception as e:
            logger.error('Failed to spawn install wizard for %s: %s', appimage_path, e)

    async def _spawn_uninstall_wizard(
        self, desktop_path: Path, original_symlink: Path | None = None
    ) -> None:
        """Spawn the uninstall wizard as a subprocess and handle exit codes."""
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

    def _recreate_appimage_symlink(self, appimage_path: Path) -> None:
        """Recreate the symlink in ~/Applications when install is cancelled."""
        try:
            import tempfile

            from .desktop import DesktopFile
            from .operations import InstallOperations
            from .utils import find_desktop_file, run_cmd

            ops = InstallOperations(self.config)

            with tempfile.TemporaryDirectory(
                dir=self.config.install_dir, prefix='info-extract-'
            ) as tmpdir:
                tmp_path = Path(tmpdir)
                run_cmd([str(appimage_path), '--appimage-extract'], cwd=tmp_path, check=True)

                extract_dir = tmp_path / 'squashfs-root'
                appdir_link = extract_dir / 'AppDir'
                if appdir_link.is_symlink() and appdir_link.resolve().name == 'squashfs-root':
                    appdir_link.unlink()

                desktop_file = find_desktop_file(extract_dir)
                if not desktop_file:
                    logger.warning(
                        'No .desktop file found for symlink recreation: %s', appimage_path
                    )
                    return

                desktop = DesktopFile.parse(desktop_file)
                name = desktop.get_name() or appimage_path.stem
                version = desktop.get_version() or ''

                safe_name = ops._sanitize_name(name)
                safe_version = ops._sanitize_version(version) if version else ''

                if safe_version:
                    symlink_name = f'{safe_name} - {safe_version}'
                else:
                    symlink_name = safe_name

                apps_name_link = self.config.watch_dir / symlink_name
                if apps_name_link.exists():
                    apps_name_link = self.config.watch_dir / f'{safe_name} - {safe_version}'

                apps_name_link.symlink_to(appimage_path)
                logger.info('Recreated symlink: %s -> %s', apps_name_link, appimage_path)
        except Exception as e:
            logger.error('Failed to recreate symlink for %s: %s', appimage_path, e)

    def _recreate_uninstall_symlink(self, original_symlink: Path, desktop_path: Path) -> None:
        """Recreate the symlink in ~/Applications when uninstall is cancelled."""
        try:
            from .desktop import DesktopFile

            desktop = DesktopFile.parse(desktop_path)
            name = desktop.get_name() or desktop_path.stem

            safe_name = ''.join(c if c.isalnum() or c in ' -_' else '_' for c in name).strip()

            apps_name_link = self.config.watch_dir / safe_name
            if apps_name_link.exists():
                apps_name_link = (
                    self.config.watch_dir / f'{safe_name} - {desktop.get_version() or ""}'
                )

            apps_name_link.symlink_to(desktop_path)
            logger.info('Recreated uninstall symlink: %s -> %s', apps_name_link, desktop_path)
        except Exception as e:
            logger.error('Failed to recreate uninstall symlink for %s: %s', original_symlink, e)

    def run_once(self) -> None:
        self.config.ensure_dirs()
        cleanup_extract_dirs(self.config.install_dir)
        self.watcher = FileWatcher(
            self.config.watch_dir,
            self.config.poll_interval,
            self.config.debounce_seconds,
            self.config.should_ignore,
            is_app_symlink=lambda name: self.uninstaller._find_manifest(name) is not None,
        )
        asyncio.run(self.watcher.scan_once(self._handle_event))
