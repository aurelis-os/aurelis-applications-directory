# PHASE 3 — Identify installs reliably, and make "update" non-destructive

Problems being fixed:
- Uninstall looks up the manifest by app *Name* only. Two versions of one app are ambiguous, and links named `Name - 1.0` or `Name v1.0` are never recognised.
- "Update" removes the old version BEFORE the new one is installed; cancelling or failing loses the old app, and the update lock can leak forever.

Design decisions (already made, do not change):
- A manifest is identified by its `id` = `final_name` (e.g. `Foo-1.0`). Old manifests without `id` use `desktop_name` minus `.desktop`.
- A link in `~/Applications` is matched to its manifest by looking for that link's path in the manifest's `entries` (type `symlink`, parent = `watch_dir`). Names are never compared.
- The installed launcher is always `install_dir/<id>/<id>.desktop`.
- Update = install new first, remove old inside the install, right before the new links are created.

---
## TASK 3.1 — manifest gets an `id`

**Allowed files:** `src/app_dir_launcher/operations.py`, `src/tests/test_installer.py`.

Steps:
1. In `operations.py`, add this module-level function above `class InstallOperations` (exact):
```python
def manifest_id(manifest: dict[str, Any]) -> str:
    """Stable identifier of an installation, e.g. 'Foo-1.0'."""
    return manifest.get('id') or str(manifest.get('desktop_name', '')).removesuffix('.desktop')
```
2. In `InstallOperations._create_manifest`, change the returned dict to:
```python
        return {
            'id': final_name,
            'name': name,
            'version': version,
            'desktop_name': f'{final_name}.desktop',
            'watch_link': str(apps_name_link),
            'entries': entries,
        }
```
3. Add a test in `test_installer.py` that copies the setup of `test_install_success` (look at it first), then after `install` succeeds reads `mock_config.install_dir / 'TestApp-1.0.0.manifest'` with `json.loads` and asserts `data['id'] == 'TestApp-1.0.0'` and `data['watch_link']` ends with `'TestApp'`. (Use the same version string the existing test's AppImage structure produces: `1.0.0`.)
Verify: suite and ruff green.
Commit: `feat: manifests carry an id and the watch link path`

---
## TASK 3.2 — manifest lookup by link and by desktop path

**Allowed files:** `src/app_dir_launcher/operations.py`, `src/app_dir_launcher/uninstaller.py`, `src/tests/test_uninstaller.py`.

Steps:
1. In `operations.py`, in class `UninstallOperations`, REPLACE the existing `_find_manifest` method with the following block of methods (exact code). Add `read_json` to the module's top-level `from .utils import (...)` list and delete the two inline `from .utils import read_json` lines elsewhere in `operations.py` (inside `_find_manifest` and `_manual_uninstall`, if still present) and the inline `from .utils import write_json` in `rename_watch_dir_link`.
```python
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
```
2. In `UninstallOperations.uninstall`, replace the two lines
```python
            manifest = self._find_manifest(name)
            if not manifest:
```
with
```python
            manifest = self.find_manifest_for_desktop(desktop_path) or self._find_manifest(name)
            if not manifest:
```
3. In `uninstaller.py`, class `AppImageUninstaller`, add after `_find_manifest` (exact):
```python
    def find_manifest_by_link_name(self, link_name: str):
        return self._operations.find_manifest_by_link_name(link_name)

    def desktop_path_for(self, manifest):
        return self._operations.desktop_path_for(manifest)
```
4. Tests in `test_uninstaller.py` (use the `mock_config` fixture of that file; write manifests with `json.dumps` into `mock_config.install_dir`; `import json` if needed):
```python
def _write_manifest(config, ident, name, version, link_name):
    link = config.watch_dir / link_name
    manifest = {
        'id': ident,
        'name': name,
        'version': version,
        'desktop_name': f'{ident}.desktop',
        'entries': [{'path': str(link), 'type': 'symlink', 'size': 0}],
    }
    (config.install_dir / f'{ident}.manifest').write_text(json.dumps(manifest))
    return manifest


def test_find_manifest_by_link_name_distinguishes_versions(mock_config: Config):
    _write_manifest(mock_config, 'Foo-1.0', 'Foo', '1.0', 'Foo v1.0')
    _write_manifest(mock_config, 'Foo-2.0', 'Foo', '2.0', 'Foo')
    ops = UninstallOperations(mock_config)
    assert ops.find_manifest_by_link_name('Foo v1.0')['version'] == '1.0'
    assert ops.find_manifest_by_link_name('Foo')['version'] == '2.0'
    assert ops.find_manifest_by_link_name('Nope') is None
    assert ops._find_manifest('Foo') is None  # ambiguous name is refused


def test_find_manifest_for_desktop(mock_config: Config):
    _write_manifest(mock_config, 'Foo-1.0', 'Foo', '1.0', 'Foo')
    ops = UninstallOperations(mock_config)
    desktop = mock_config.install_dir / 'Foo-1.0' / 'Foo-1.0.desktop'
    assert ops.find_manifest_for_desktop(desktop)['id'] == 'Foo-1.0'
    assert ops.find_manifest_for_desktop(mock_config.watch_dir / 'x.desktop') is None
```
   (Import `UninstallOperations` from `app_dir_launcher.operations` at the top of the test file.)
Verify: suite and ruff green.
Commit: `feat: look up manifests by link path and launcher path`

---
## TASK 3.3 — daemon uses link lookup; cancel restores the exact link

**Allowed files:** `src/app_dir_launcher/daemon.py`, `src/tests/test_daemon.py` (NEW).

Steps:
1. In `Daemon.start` AND `Daemon.run_once`, replace
`is_app_symlink=lambda name: self.uninstaller._find_manifest(name) is not None,`
with
`is_app_symlink=lambda name: self.uninstaller.find_manifest_by_link_name(name) is not None,`
2. Replace the whole `elif event_type == 'deleted':` branch of `_handle_event` with exactly:
```python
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
```
3. Replace `_recreate_uninstall_symlink` with exactly:
```python
    def _recreate_uninstall_symlink(self, original_symlink: Path, desktop_path: Path) -> None:
        """Put back the exact link the user removed, when the uninstall was cancelled."""
        try:
            if original_symlink.exists() or original_symlink.is_symlink():
                return
            original_symlink.symlink_to(desktop_path)
            logger.info('Recreated link: %s -> %s', original_symlink, desktop_path)
        except OSError as e:
            logger.error('Failed to recreate link %s: %s', original_symlink, e)
```
4. Delete the unused method `_recreate_appimage_symlink` entirely (first run `grep -rn "_recreate_appimage_symlink" src/` — only its definition may appear).
5. Create `src/tests/test_daemon.py`:
```python
"""Tests for daemon event handling."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.daemon import Daemon


@pytest.fixture
def config(tmp_path: Path, monkeypatch) -> Config:
    home = tmp_path / 'home'
    for d in ('Applications', '.local/share/applications', '.local/share/appimages'):
        (home / d).mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    return Config.load()


def _install_fake(config: Config, ident: str, link_name: str) -> Path:
    app_dir = config.install_dir / ident
    app_dir.mkdir()
    desktop = app_dir / f'{ident}.desktop'
    desktop.write_text('[Desktop Entry]\nName=Foo\n')
    manifest = {
        'id': ident,
        'name': 'Foo',
        'version': ident.split('-')[1],
        'desktop_name': f'{ident}.desktop',
        'entries': [{'path': str(config.watch_dir / link_name), 'type': 'symlink', 'size': 0}],
    }
    (config.install_dir / f'{ident}.manifest').write_text(json.dumps(manifest))
    return desktop


async def test_deleted_link_spawns_uninstall_for_right_version(config: Config):
    _install_fake(config, 'Foo-1.0', 'Foo v1.0')
    desktop2 = _install_fake(config, 'Foo-2.0', 'Foo')
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_uninstall_wizard = AsyncMock()

    await daemon._handle_event(config.watch_dir / 'Foo', 'deleted')

    daemon._spawn_uninstall_wizard.assert_awaited_once_with(desktop2, config.watch_dir / 'Foo')


async def test_deleted_unknown_entry_is_ignored(config: Config):
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_uninstall_wizard = AsyncMock()
    await daemon._handle_event(config.watch_dir / 'Whatever.AppImage', 'deleted')
    daemon._spawn_uninstall_wizard.assert_not_awaited()


def test_cancel_recreates_exact_link(config: Config):
    desktop = _install_fake(config, 'Foo-1.0', 'Foo v1.0')
    daemon = Daemon(config, test_mode=True)
    link = config.watch_dir / 'Foo v1.0'
    daemon._recreate_uninstall_symlink(link, desktop)
    assert link.is_symlink() and link.resolve() == desktop.resolve()
```
Note: `update_lock.is_locked` reads `Path.home()`-based file at call time only after task 3.4; before 3.4 it reads a path computed at import time (real home, read-only). That is acceptable for these tests (the name will not be locked).
Verify: suite and ruff green (the new file's 3 tests pass).
Commit: `fix: uninstall detection uses recorded links; cancel restores exact link`

---
## TASK 3.4 — update_lock gets an expiry

**Allowed files:** `src/app_dir_launcher/update_lock.py`, `src/tests/test_update_lock.py` (NEW).

Bug: a crashed/cancelled wizard leaves names locked forever, and uninstalls of those names are then silently skipped. Also the lock path was computed at import time.

Steps:
1. Replace the ENTIRE content of `update_lock.py` with exactly:
```python
"""Lock mechanism to prevent uninstaller from triggering during updates.

A lock is a link name plus the time it was taken. Locks expire after LOCK_TTL_SECONDS so a
crashed wizard can never block uninstalls forever.
"""

import json
import logging
import time
from pathlib import Path

from .utils import atomic_write

logger = logging.getLogger(__name__)

LOCK_TTL_SECONDS = 900


def _lock_file() -> Path:
    return Path.home() / '.config' / 'applications-directory-launcher' / 'lock.json'


def _read() -> dict[str, float]:
    try:
        data = json.loads(_lock_file().read_text())
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}  # old list format or garbage: treat as no locks
    result: dict[str, float] = {}
    for name, stamp in data.items():
        try:
            result[str(name)] = float(stamp)
        except (TypeError, ValueError):
            continue
    return result


def _write(locks: dict[str, float]) -> None:
    if locks:
        atomic_write(_lock_file(), json.dumps(locks))
    else:
        _lock_file().unlink(missing_ok=True)


def lock(name: str) -> None:
    locks = _read()
    locks[name] = time.time()
    _write(locks)
    logger.debug('Locked %s', name)


def unlock(name: str) -> None:
    locks = _read()
    if name in locks:
        del locks[name]
        _write(locks)
    logger.debug('Unlocked %s', name)


def is_locked(name: str) -> bool:
    stamp = _read().get(name)
    return stamp is not None and (time.time() - stamp) < LOCK_TTL_SECONDS
```
2. Create `src/tests/test_update_lock.py`:
```python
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
```
Verify: suite and ruff green.
Commit: `fix: update locks expire and use the current HOME`

---
## TASK 3.5 — update flow: install first, remove old after

**Read first / Allowed files:** `src/app_dir_launcher/operations.py`, `src/app_dir_launcher/wizard.py`, `src/tests/test_installer.py`.

Wizard code is hard to unit test (Qt). So put the logic in `operations.py` and test that. Make the wizard changes minimal and mechanical.

### Part A — operations.py
1. In `UninstallOperations`, add this method (exact) and make `_uninstall_from_manifest` use it:
```python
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
```
   In `_uninstall_from_manifest`, replace the `roots = ...` line and the whole `for entry in ...:` loop (from task 1.2) with the single line `self.remove_entries(manifest)`.
2. Replace `InstallOperations.rename_watch_dir_link` entirely with (exact):
```python
    def rename_watch_dir_link(self, manifest: dict[str, Any]) -> None:
        """Rename the ~/Applications link of an existing install to '<NAME> v<VERSION>'."""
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
        old_path.rename(new_path)
        link_entry['path'] = str(new_path)
        if 'watch_link' in manifest:
            manifest['watch_link'] = str(new_path)
        manifest_path = self.config.install_dir / f'{manifest_id(manifest)}.manifest'
        if manifest_path.exists():
            write_json(manifest_path, manifest)
        logger.info('Renamed watch dir link %s -> %s', old_path, new_path)
```
3. Change the signatures (add two parameters at the END, with defaults) of `InstallOperations.install` and `_install_to_temp`:
```python
        existing: dict[str, Any] | None = None,
        existing_action: str | None = None,
```
   and pass them through from `install` to `_install_to_temp` (the call currently passes `appimage_path, tmp_path, progress_callback, disposition`; add `existing, existing_action`).
4. In `_install_to_temp`, find the line `apps_link = self.config.desktop_dir / f'{final_name}.desktop'` and insert immediately BEFORE it:
```python
        if existing is not None:
            if existing_action == 'replace':
                UninstallOperations(self.config).remove_entries(existing)
            elif existing_action == 'keep':
                self.rename_watch_dir_link(existing)
```
5. Tests in `test_installer.py`: copy the setup of `test_install_success`. Write `test_update_replace_removes_old_after_new_installed`: first install version 1.0.0 (the structure helper writes version `1.0.0`; see how the helper is parameterised — if it is not, change the test by writing a second structure whose desktop file says `Version=2.0.0`; copy the helper function locally in the test file as `create_extracted_structure_v(target, version)`). Then read old manifest from disk with `json.loads`, install 2.0.0 passing `existing=old_manifest, existing_action='replace'` using `InstallOperations(mock_config).install(...)` directly (it is synchronous; no `await`). Assert: `TestApp-2.0.0` dir exists, `TestApp-1.0.0` dir does NOT exist, `TestApp-1.0.0.manifest` does NOT exist, `watch_dir/'TestApp'` link exists and points inside `TestApp-2.0.0`.
   Also write `test_update_keep_renames_old_link`: same but `existing_action='keep'`; assert `TestApp-1.0.0` dir still exists, `watch_dir/'TestApp v1.0.0'` exists, `watch_dir/'TestApp'` points inside `TestApp-2.0.0`, and the old manifest on disk now lists the renamed link path.
   Also `test_failed_new_install_keeps_old`: install 1.0.0, then call install of a NEW AppImage whose mocked `run_cmd` creates a structure WITHOUT a `.desktop` file, with `existing=old_manifest, existing_action='replace'`; assert result `(False, None)` and the old directory, old manifest and old link all still exist.

### Part B — wizard.py (mechanical edits)
Use `grep -n` to find each place. Make exactly these edits:
1. Add to the import `from .utils import (...)`: `sanitize_name`, `sanitize_version`.
2. In `InstallWizard.__init__`, next to `self._update_page: UpdatePage | None = None` add:
```python
        self._existing_action: str | None = None
        self._locked_names: list[str] = []
```
3. REPLACE the entire method `_on_update_proceed` with exactly:
```python
    def _on_update_proceed(self):
        # Nothing is changed on disk here. The old version is replaced or kept by the install.
        self._existing_action = 'replace' if self._update_page.get_action() == 'update' else 'keep'
        self.set_page(self.stack.currentIndex() + 1)
        self._proceed_btn.setText('Install')
        self._proceed_btn.clicked.disconnect()
        self._proceed_btn.clicked.connect(self._on_install)
```
4. In `_on_install`, immediately before the line `self._start_install()`, add `self._lock_existing_links()`.
5. REPLACE the methods `_release_update_lock` with the two methods below (exact):
```python
    def _lock_existing_links(self):
        """Tell the daemon to ignore removals of this app's links while we change them."""
        manifest = self._existing_manifest
        if not manifest:
            return
        from . import update_lock

        names = [
            Path(e['path']).name
            for e in manifest.get('entries', [])
            if e.get('type') == 'symlink' and Path(e['path']).parent == self.config.watch_dir
        ]
        names.append(
            f'{sanitize_name(manifest.get("name", ""))} '
            f'v{sanitize_version(str(manifest.get("version", "")))}'
        )
        self._locked_names = names
        for name in names:
            update_lock.lock(name)

    def _release_update_lock(self):
        from . import update_lock

        for name in self._locked_names:
            update_lock.unlock(name)
        self._locked_names = []
```
6. In `_start_install`, change the worker creation to
`self._worker = InstallWorker(self.operations, self.appimage_path, self._disposition, self._existing_manifest, self._existing_action)`
   (wrap the line to fit 100 columns).
7. In class `InstallWorker`: change `__init__` to accept and store two more parameters `existing: dict | None = None, existing_action: str | None = None` as `self.existing`, `self.existing_action`, and change `run` to
```python
        success, info = self.operations.install(
            self.appimage_path,
            self.progress.emit,
            self.disposition,
            self.existing,
            self.existing_action,
        )
```
8. Search `wizard.py` for `_locked_app_name`: it must no longer appear anywhere (`grep -n "_locked_app_name" src/app_dir_launcher/wizard.py` prints nothing). Remove leftovers.
9. The Cancel buttons are handled in task 4.2; do not touch them here.
Verify: `.venv/bin/python -c "import app_dir_launcher.wizard"` (with `QT_QPA_PLATFORM=offscreen`) prints nothing and exits 0; suite and ruff green.
Commit: `fix: update installs new version first and replaces the old one atomically`

---
## TASK 3.6 — wizard uses the new lookups

**Allowed files:** `src/app_dir_launcher/wizard.py`.

1. Replace the function `_find_existing_installation` with exactly:
```python
def _find_existing_installation(config: Config, name: str) -> dict | None:
    """Return the manifest of an installed app with the same name (the first, if several)."""
    found = UninstallOperations(config).find_manifests_by_name(name)
    return found[0] if found else None
```
   If `read_json` is now unused in `wizard.py`, remove it from the import (ruff will tell you).
2. In `InfoPage.load_desktop`, replace the block from `# Compute disk size from manifest` through the end of the `for manifest_path in ...:` loop (the `except Exception: pass` included) with exactly:
```python
        # Compute disk size from the manifest belonging to THIS launcher
        config = Config.load()
        size_bytes = 0
        manifest = UninstallOperations(config).find_manifest_for_desktop(desktop_path)
        if manifest:
            for entry in manifest.get('entries', []):
                p = Path(entry['path'])
                if p.is_dir() and not p.is_symlink():
                    size_bytes += _dir_size(p)
```
   Keep the lines that follow (`self._info['size_bytes'] = size_bytes` etc.) unchanged.
Verify: `QT_QPA_PLATFORM=offscreen .venv/bin/python -c "import app_dir_launcher.wizard"` exits 0; suite and ruff green.
Commit: `refactor: wizard finds manifests through UninstallOperations`
