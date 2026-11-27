"""Shared install/uninstall operations for AppImage handling."""

import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .config import Config
from .desktop import DesktopFile
from .extract import extract_appimage
from .utils import (
    check_disk_space,
    find_desktop_file,
    get_appimage_version_from_filename,
    get_file_mtime_iso,
    is_within,
    read_json,
    safe_rmtree,
    sanitize_name,
    sanitize_version,
    write_json,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[str, float], None]


class InstallError(Exception):
    """Raised for an install problem that must roll back everything created so far."""


def manifest_id(manifest: dict[str, Any]) -> str:
    """Stable identifier of an installation, e.g. 'Foo-1.0'."""
    return manifest.get('id') or str(manifest.get('desktop_name', '')).removesuffix('.desktop')


def cleanup_extract_dirs(install_dir: Path) -> int:
    """Remove leftover extract-* temporary directories.

    Returns the number of directories removed.
    """
    count = 0
    for entry in install_dir.iterdir():
        if entry.is_dir() and entry.name.startswith('extract-'):
            try:
                shutil.rmtree(entry)
                logger.info('Cleaned up leftover extract directory: %s', entry)
                count += 1
            except OSError as e:
                logger.warning('Failed to remove extract directory %s: %s', entry, e)
    return count


class InstallOperations:
    def __init__(self, config: Config):
        self.config = config
        self._created: list[Path] = []

    def install(
        self,
        appimage_path: Path,
        progress_callback: ProgressCallback | None = None,
        disposition: str = 'delete',
        existing: dict[str, Any] | None = None,
        existing_action: str | None = None,
    ) -> tuple[bool, dict[str, Any] | None]:
        """Install an AppImage.

        Returns (success, manifest_info) where manifest_info contains name, version, final_name, etc.
        """
        if not appimage_path.exists():
            logger.warning('AppImage no longer exists: %s', appimage_path)
            return False, None

        if not check_disk_space(self.config.install_dir, appimage_path.stat().st_size * 3):
            logger.error('Insufficient disk space for extraction')
            return False, None

        self._created = []
        with tempfile.TemporaryDirectory(dir=self.config.install_dir, prefix='extract-') as tmpdir:
            tmp_path = Path(tmpdir)
            try:
                return self._install_to_temp(
                    appimage_path,
                    tmp_path,
                    progress_callback,
                    disposition,
                    existing,
                    existing_action,
                )
            except Exception as e:
                logger.error('Installation failed for %s: %s', appimage_path, e)
                self._rollback()
                return False, None

    def _rollback(self) -> None:
        """Remove everything created by the failed install, newest first."""
        roots = [self.config.install_dir, self.config.desktop_dir, self.config.watch_dir]
        for path in reversed(self._created):
            if not (path.exists() or path.is_symlink()):
                continue
            if not is_within(path, roots):
                continue
            try:
                safe_rmtree(path)
                logger.info('Rolled back %s', path)
            except Exception as e:
                logger.warning('Rollback could not remove %s: %s', path, e)
        self._created = []

    def _install_to_temp(
        self,
        appimage_path: Path,
        tmp_path: Path,
        progress_callback: ProgressCallback | None = None,
        disposition: str = 'delete',
        existing: dict[str, Any] | None = None,
        existing_action: str | None = None,
    ) -> tuple[bool, dict[str, Any] | None]:
        if progress_callback:
            progress_callback('Extract', 0.0)

        extract_appimage(appimage_path, tmp_path, allow_execute=True)

        if progress_callback:
            progress_callback('Extract', 0.25)

        # Some AppImages extract to a real AppDir with squashfs-root as a symlink to it
        squashfs = tmp_path / 'squashfs-root'
        if squashfs.is_symlink():
            extract_dir = squashfs.resolve()
            squashfs.unlink()
            logger.debug('squashfs-root was a symlink; using real dir %s', extract_dir)
        else:
            extract_dir = squashfs

        desktop_file = find_desktop_file(extract_dir)
        if not desktop_file:
            logger.error('No .desktop file found in extracted AppImage: %s', appimage_path)
            return False, None

        desktop = DesktopFile.parse(desktop_file)
        name = desktop.get_name() or appimage_path.stem
        version = desktop.get_version()
        if not version:
            version = (
                get_appimage_version_from_filename(appimage_path)
                or get_file_mtime_iso(appimage_path).split('T')[0]
            )
            desktop.set_version(version)

        safe_name = self._sanitize_name(name)
        safe_version = self._sanitize_version(version)

        final_name = f'{safe_name}-{safe_version}'
        final_dir = self.config.install_dir / final_name

        if final_dir.exists():
            logger.info('Already installed: %s', final_name)
            return True, {
                'name': name,
                'version': version,
                'final_name': final_name,
                'final_dir': str(final_dir),
            }

        if progress_callback:
            progress_callback('Extract', 0.5)

        shutil.move(str(extract_dir), str(final_dir))
        logger.info('Extracted to %s', final_dir)
        self._created.append(final_dir)

        if progress_callback:
            progress_callback('Add launcher', 0.5)

        moved_desktop = find_desktop_file(final_dir)
        if not moved_desktop:
            raise InstallError(f'No .desktop file found after move: {final_dir}')
        moved_desktop.rename(final_dir / f'{final_name}.desktop')
        desktop = DesktopFile.parse(final_dir / f'{final_name}.desktop')
        desktop.set_version(version)

        app_run = final_dir / 'AppRun'
        if not app_run.exists():
            for candidate in final_dir.rglob('AppRun'):
                if candidate.is_file():
                    app_run = candidate
                    break

        icon_path = self._find_icon(final_dir, desktop.get_icon())

        if progress_callback:
            progress_callback('Add application icon', 0.75)

        desktop.update_exec_icon(str(app_run), str(icon_path) if icon_path else '')
        desktop.write()

        if not desktop.validate():
            logger.warning('Desktop file validation failed for %s', final_name)

        if existing is not None:
            if existing_action == 'replace':
                UninstallOperations(self.config).remove_entries(existing)
            elif existing_action == 'keep':
                self.rename_watch_dir_link(existing)

        apps_link = self.config.desktop_dir / f'{final_name}.desktop'
        apps_link.symlink_to(final_dir / f'{final_name}.desktop')
        self._created.append(apps_link)

        apps_name_link = self.config.watch_dir / safe_name
        if apps_name_link.exists() or apps_name_link.is_symlink():
            apps_name_link = self.config.watch_dir / f'{safe_name} - {safe_version}'
        apps_name_link.symlink_to(final_dir / f'{final_name}.desktop')
        self._created.append(apps_name_link)

        if progress_callback:
            progress_callback('Test', 0.9)

        manifest = self._create_manifest(
            final_name, name, version, final_dir, apps_link, apps_name_link
        )
        manifest_path = self.config.install_dir / f'{final_name}.manifest'
        write_json(manifest_path, manifest)
        self._created.append(manifest_path)

        if disposition == 'delete':
            appimage_path.unlink()
            logger.info('Removed original AppImage: %s', appimage_path)
        elif disposition == 'pool':
            pool_dir = self.config.watch_dir / 'Pool'
            pool_dir.mkdir(exist_ok=True)
            dest = pool_dir / appimage_path.name
            shutil.move(str(appimage_path), str(dest))
            logger.info('Moved AppImage to pool: %s', dest)
        else:
            logger.info('Keeping AppImage in place: %s', appimage_path)

        if progress_callback:
            progress_callback('Test', 1.0)

        logger.info('Successfully installed %s', final_name)
        return True, {
            'name': name,
            'version': version,
            'final_dir': str(final_dir),
            'manifest_path': str(manifest_path),
            'desktop_path': str(apps_link),
            'apps_name_link': str(apps_name_link),
        }

    def _create_manifest(
        self,
        final_name: str,
        name: str,
        version: str,
        final_dir: Path,
        apps_link: Path,
        apps_name_link: Path,
    ) -> dict[str, Any]:
        entries: list[dict[str, Any]] = []

        def add_entry(path: Path, type_: str):
            try:
                size = path.stat().st_size if path.exists() else 0
            except OSError:
                size = 0
            entries.append({'path': str(path), 'type': type_, 'size': size})

        add_entry(final_dir, 'directory')
        add_entry(final_dir / f'{final_name}.desktop', 'file')
        add_entry(self.config.install_dir / f'{final_name}.manifest', 'file')
        add_entry(apps_link, 'symlink')
        add_entry(apps_name_link, 'symlink')

        return {
            'id': final_name,
            'name': name,
            'version': version,
            'desktop_name': f'{final_name}.desktop',
            'watch_link': str(apps_name_link),
            'entries': entries,
        }

    def rename_watch_dir_link(self, manifest: dict[str, Any]) -> None:
        """Rename the ~/Applications link of an existing install to '<NAME> v<VERSION>'."""
        from . import update_lock

        entries = manifest.get('entries', [])
        link_entry = next(
            (
                e
                for e in entries
                if e.get('type') == 'symlink' and Path(e['path']).parent == self.config.watch_dir
            ),
            None,
        )
        if not link_entry:
            return
        old_path = Path(link_entry['path'])
        new_name = (
            f'{sanitize_name(manifest.get("name", ""))} '
            f'v{sanitize_version(str(manifest.get("version", "")))}'
        )
        new_path = old_path.parent / new_name
        if new_path == old_path or not (old_path.exists() or old_path.is_symlink()):
            return
        if new_path.exists() or new_path.is_symlink():
            logger.warning('Cannot rename %s: %s already exists', old_path, new_path)
            return
        # Refresh the lock on the old name to extend TTL across the rename event processing
        update_lock.lock(old_path.name)
        logger.debug('Refreshed update lock for %s before rename', old_path.name)
        old_path.rename(new_path)
        link_entry['path'] = str(new_path)
        if 'watch_link' in manifest:
            manifest['watch_link'] = str(new_path)
        manifest_path = self.config.install_dir / f'{manifest_id(manifest)}.manifest'
        if manifest_path.exists():
            write_json(manifest_path, manifest)
        logger.info('Renamed watch dir link %s -> %s', old_path, new_path)

    def _sanitize_name(self, name: str) -> str:
        return sanitize_name(name)

    def _sanitize_version(self, version: str) -> str:
        return sanitize_version(version)

    def _find_icon(self, extract_dir: Path, icon_hint: str | None) -> Path | None:
        if icon_hint:
            for ext in ['.png', '.svg', '.xpm', '.ico']:
                icon_path = extract_dir / f'{icon_hint}{ext}'
                if icon_path.exists():
                    return icon_path
                for found in extract_dir.rglob(f'{icon_hint}{ext}'):
                    return found
            for found in extract_dir.rglob(icon_hint):
                if found.is_file():
                    return found

        for ext in ['.png', '.svg', '.xpm', '.ico']:
            icons = list(extract_dir.rglob(f'*{ext}'))
            if icons:
                return max(icons, key=lambda p: p.stat().st_size)
        return None


class UninstallOperations:
    def __init__(self, config: Config):
        self.config = config

    def _allowed_roots(self) -> list[Path]:
        return [self.config.install_dir, self.config.desktop_dir, self.config.watch_dir]

    def uninstall(
        self, desktop_path: Path, progress_callback: ProgressCallback | None = None
    ) -> tuple[bool, dict[str, Any] | None]:
        """Uninstall an AppImage based on its desktop file.

        Returns (success, app_info) where app_info contains name, version.
        """
        if not desktop_path.exists():
            logger.warning('Desktop file no longer exists: %s', desktop_path)
            return False, None

        try:
            desktop = DesktopFile.parse(desktop_path)
            name = desktop.get_name()
            if not name:
                logger.error('No Name in desktop file: %s', desktop_path)
                return False, None

            manifest = self.find_manifest_for_desktop(desktop_path) or self._find_manifest(name)
            if not manifest:
                logger.warning('No manifest found for %s, attempting manual cleanup', name)
                return self._manual_uninstall(name, desktop_path, progress_callback)

            return self._uninstall_from_manifest(manifest, desktop_path, progress_callback)
        except Exception as e:
            logger.error('Uninstallation failed for %s: %s', desktop_path, e)
            return False, None

    def _read_manifests(self) -> list[dict[str, Any]]:
        manifests: list[dict[str, Any]] = []
        for manifest_path in sorted(self.config.install_dir.glob('*.manifest')):
            try:
                manifest = read_json(manifest_path)
            except Exception:
                continue
            if isinstance(manifest, dict):
                manifests.append(manifest)
        return manifests

    def find_manifests_by_name(self, name: str) -> list[dict[str, Any]]:
        return [m for m in self._read_manifests() if m.get('name') == name]

    def _find_manifest(self, name: str) -> dict[str, Any] | None:
        """Manifest for an app name, but only if the name is unambiguous."""
        found = self.find_manifests_by_name(name)
        if len(found) > 1:
            logger.warning('Several installed versions are named %s; refusing to guess', name)
            return None
        return found[0] if found else None

    def find_manifest_by_link_name(self, link_name: str) -> dict[str, Any] | None:
        """Manifest that created the entry `link_name` inside the watch directory."""
        for manifest in self._read_manifests():
            for entry in manifest.get('entries', []):
                path = Path(entry.get('path', ''))
                if (
                    entry.get('type') == 'symlink'
                    and path.parent == self.config.watch_dir
                    and path.name == link_name
                ):
                    return manifest
        return None

    def find_manifest_for_desktop(self, desktop_path: Path) -> dict[str, Any] | None:
        """Manifest for a launcher stored at install_dir/<id>/<id>.desktop."""
        if desktop_path.parent.parent != self.config.install_dir:
            return None
        try:
            return read_json(self.config.install_dir / f'{desktop_path.parent.name}.manifest')
        except Exception:
            return None

    def desktop_path_for(self, manifest: dict[str, Any]) -> Path:
        ident = manifest_id(manifest)
        return self.config.install_dir / ident / f'{ident}.desktop'

    def remove_entries(self, manifest: dict[str, Any]) -> None:
        """Remove every path listed in a manifest (only inside managed directories)."""
        roots = self._allowed_roots()
        for entry in manifest.get('entries', []):
            path = Path(entry['path'])
            if not is_within(path, roots):
                logger.warning('Refusing to remove %s: outside managed directories', path)
                continue
            try:
                safe_rmtree(path)
                logger.debug('Removed %s', path)
            except Exception as e:
                logger.warning('Failed to remove %s: %s', path, e)

    def _uninstall_from_manifest(
        self,
        manifest: dict[str, Any],
        desktop_path: Path,
        progress_callback: ProgressCallback | None = None,
    ) -> tuple[bool, dict[str, Any] | None]:
        name = manifest.get('name', 'Unknown')
        version = manifest.get('version', 'Unknown')

        if progress_callback:
            progress_callback('Cleaning up', 0.0)

        self.remove_entries(manifest)

        if progress_callback:
            progress_callback('Cleaning up', 0.5)

        try:
            desktop_path.unlink(missing_ok=True)
        except Exception as e:
            logger.warning('Failed to remove original desktop file %s: %s', desktop_path, e)

        if progress_callback:
            progress_callback('Cleaning up', 1.0)

        logger.info('Successfully uninstalled %s %s', name, version)
        return True, {'name': name, 'version': version}

    def _manual_uninstall(
        self,
        name: str,
        desktop_path: Path,
        progress_callback: ProgressCallback | None = None,
    ) -> tuple[bool, dict[str, Any] | None]:
        """Fallback when no manifest exists.

        Only paths that can be computed exactly from Name + X-AppImage-Version are removed.
        Nothing is found with glob patterns, so other applications are never touched.
        """
        if progress_callback:
            progress_callback('Cleaning up', 0.0)

        version = DesktopFile.parse(desktop_path).get_version() or ''
        if version:
            final_name = f'{sanitize_name(name)}-{sanitize_version(version)}'
            roots = self._allowed_roots()
            candidates = [
                self.config.install_dir / final_name,
                self.config.install_dir / f'{final_name}.manifest',
                self.config.desktop_dir / f'{final_name}.desktop',
            ]
            for candidate in candidates:
                if not (candidate.exists() or candidate.is_symlink()):
                    continue
                if not is_within(candidate, roots):
                    continue
                try:
                    safe_rmtree(candidate)
                except Exception as e:
                    logger.warning('Failed to remove %s: %s', candidate, e)
        else:
            logger.warning('No manifest and no version for %s: removing only its launcher', name)

        if progress_callback:
            progress_callback('Cleaning up', 0.6)

        try:
            desktop_path.unlink(missing_ok=True)
        except Exception as e:
            logger.warning('Failed to remove desktop file %s: %s', desktop_path, e)

        if progress_callback:
            progress_callback('Cleaning up', 1.0)

        logger.info('Manual uninstall completed for %s', name)
        return True, {'name': name, 'version': version or 'Unknown'}
