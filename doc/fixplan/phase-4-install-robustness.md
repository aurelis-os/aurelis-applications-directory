# PHASE 4 — Install robustness

Problems: a half-finished install leaves a directory with no manifest, after which every retry says "already installed" and does nothing; Cancel kills the worker thread mid-move; AppImages that were cancelled / already installed / kept are offered again on EVERY daemon restart.

---
## TASK 4.1 — rollback on failure

**Read first / Allowed files:** `src/app_dir_launcher/operations.py`, `src/tests/test_installer.py`.

Design: the install records everything it creates in `self._created`. Any failure removes those items in reverse order. Failures after the move are raised as `InstallError` instead of `return False, None`.

Steps:
1. Near the top of `operations.py` (after `ProgressCallback = ...`) add:
```python
class InstallError(Exception):
    """Raised for an install problem that must roll back everything created so far."""
```
2. In `InstallOperations.__init__` add `self._created: list[Path] = []`.
3. Replace the `install` method's body from `with tempfile.TemporaryDirectory(...)` to the end of the method with exactly:
```python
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
```
   (`existing` and `existing_action` exist since task 3.5. Keep the `if not appimage_path.exists()` and disk-space checks that come before the `with` unchanged.)
4. In `_install_to_temp`, make these exact edits:
   a. After `shutil.move(str(extract_dir), str(final_dir))` add the line `self._created.append(final_dir)`.
   b. Replace
   ```python
        moved_desktop = find_desktop_file(final_dir)
        if not moved_desktop:
            logger.error('No .desktop file found after move: %s', final_dir)
            return False, None
   ```
   with
   ```python
        moved_desktop = find_desktop_file(final_dir)
        if not moved_desktop:
            raise InstallError(f'No .desktop file found after move: {final_dir}')
   ```
   c. After `apps_link.symlink_to(final_dir / f'{final_name}.desktop')` add `self._created.append(apps_link)`.
   d. After `apps_name_link.symlink_to(final_dir / f'{final_name}.desktop')` add `self._created.append(apps_name_link)`.
   e. After `write_json(manifest_path, manifest)` add `self._created.append(manifest_path)`.
   f. The AppImage disposition block (delete / pool / leave) must stay AFTER the manifest is written. Currently it is BEFORE `manifest = self._create_manifest(...)`. Move the whole `if disposition == 'delete': ... else: logger.info('Keeping AppImage in place...')` block so that it comes right after `self._created.append(manifest_path)` (so a failure in the manifest step can never lose the user's AppImage).
5. Tests in `test_installer.py`:
   - `test_failed_install_rolls_back`: use the `test_install_success` setup, but make `get_file_mtime_iso` irrelevant and force a failure AFTER the move: patch `app_dir_launcher.operations.write_json` with `side_effect=OSError('disk full')`. Call `InstallOperations(mock_config).install(mock_appimage)`; assert result `(False, None)`; assert the directory `mock_config.install_dir / 'TestApp-1.0.0'` does not exist, the link `mock_config.desktop_dir / 'TestApp-1.0.0.desktop'` does not exist, `mock_config.watch_dir / 'TestApp'` does not exist, AND `mock_appimage.exists()` is True (the user's file survives).
Verify: suite and ruff green.
Commit: `fix: roll back partial installs and never lose the AppImage on failure`

---
## TASK 4.2 — never kill the worker thread; no cancel while working

**Allowed files:** `src/app_dir_launcher/wizard.py`.

Bug: `_cancel_install` / `_cancel_uninstall` call `QThread.terminate()`, which can stop the worker in the middle of moving files.

Design: once the work page is shown, the Cancel button is disabled. The window closes only through the final "Close" button.

Steps:
1. In `InstallWizard._on_install`, replace
```python
        cancel_btn = QPushButton('Cancel')
        cancel_btn.clicked.connect(self._cancel_install)
        self.set_buttons([cancel_btn])
```
with
```python
        busy_btn = QPushButton('Working…')
        busy_btn.setEnabled(False)
        self.set_buttons([busy_btn])
```
2. Delete the method `InstallWizard._cancel_install` completely.
3. In `UninstallWizard._on_uninstall`, make the same replacement of the `cancel_btn` lines with the `busy_btn` lines, and delete the method `UninstallWizard._cancel_uninstall` completely.
4. `grep -n "terminate()" src/app_dir_launcher/wizard.py` must print nothing; `grep -n "_cancel_install\|_cancel_uninstall" src/app_dir_launcher/wizard.py` must print nothing.
5. Closing the window with the window's X while working: leave as is (do not change).
Verify: `QT_QPA_PLATFORM=offscreen .venv/bin/python -c "import app_dir_launcher.wizard"` exits 0; suite and ruff green.
Commit: `fix: do not terminate the install/uninstall worker thread`

---
## TASK 4.3 — remember handled AppImages (no re-prompt after restart)

**Allowed files:** `src/app_dir_launcher/seen.py` (NEW), `src/app_dir_launcher/daemon.py`, `src/tests/test_seen.py` (NEW), `src/tests/test_daemon.py`.

Design: after a wizard finishes for an AppImage (any exit code), the daemon records `path|size|mtime_ns` in `~/.local/state/applications-directory-launcher/seen.json`. A file with the same record is not offered again. A changed file (new size or mtime) is offered again.

Steps:
1. Create `src/app_dir_launcher/seen.py` with exactly:
```python
"""Remember which AppImages the user already dealt with, so they are not offered again."""

import json
from pathlib import Path

from .utils import atomic_write


def _state_file() -> Path:
    return Path.home() / '.local' / 'state' / 'applications-directory-launcher' / 'seen.json'


def _key(path: Path) -> str | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return f'{path}|{st.st_size}|{st.st_mtime_ns}'


def _load() -> list[str]:
    try:
        data = json.loads(_state_file().read_text())
    except Exception:
        return []
    return [str(k) for k in data] if isinstance(data, list) else []


def is_seen(path: Path) -> bool:
    key = _key(path)
    return key is not None and key in _load()


def mark_seen(path: Path) -> None:
    key = _key(path)
    if key is None:
        return
    keys = [k for k in _load() if Path(k.rsplit('|', 2)[0]).exists()]
    if key not in keys:
        keys.append(key)
    atomic_write(_state_file(), json.dumps(keys))
```
2. In `daemon.py`: add `from . import seen` to the imports (keep import order for ruff).
3. In `Daemon._handle_event`, replace the `if event_type == 'created':` branch with exactly:
```python
        if event_type == 'created':
            if not path.exists():
                return
            if seen.is_seen(path):
                logger.debug('Already handled, not offering again: %s', path)
                return
            logger.info('Detected new AppImage: %s', path)
            await self._spawn_install_wizard(path)
            seen.mark_seen(path)
```
4. Tests: `src/tests/test_seen.py`:
```python
"""Tests for seen store."""

from pathlib import Path

import pytest

from app_dir_launcher import seen


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv('HOME', str(tmp_path))
    return tmp_path


def test_seen_roundtrip(tmp_path: Path):
    f = tmp_path / 'a.AppImage'
    f.write_text('one')
    assert seen.is_seen(f) is False
    seen.mark_seen(f)
    assert seen.is_seen(f) is True


def test_changed_file_is_not_seen(tmp_path: Path):
    f = tmp_path / 'a.AppImage'
    f.write_text('one')
    seen.mark_seen(f)
    f.write_text('different size now')
    assert seen.is_seen(f) is False


def test_missing_file_is_not_seen(tmp_path: Path):
    assert seen.is_seen(tmp_path / 'nope') is False
    seen.mark_seen(tmp_path / 'nope')  # must not raise
```
   In `test_daemon.py` add (the `config` fixture exists from task 3.3):
```python
async def test_created_event_not_repeated_for_seen_file(config: Config):
    f = config.watch_dir / 'a.AppImage'
    f.write_text('x')
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_install_wizard = AsyncMock()

    await daemon._handle_event(f, 'created')
    await daemon._handle_event(f, 'created')

    assert daemon._spawn_install_wizard.await_count == 1
```
Verify: suite and ruff green.
Commit: `fix: do not offer an already handled AppImage again after restart`
