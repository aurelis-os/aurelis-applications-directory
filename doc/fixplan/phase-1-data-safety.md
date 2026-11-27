# PHASE 1 — Stop the data loss (highest priority)

Bug being fixed: uninstalling an app without a manifest deletes OTHER apps' directories and files in `~/Applications` (glob over-matching), and manifests can make the uninstaller delete any path.

---
## TASK 1.1 — move the sanitize helpers to utils

**Read first / Allowed files:** `src/app_dir_launcher/utils.py`, `src/app_dir_launcher/operations.py`, `src/tests/test_utils.py`.

Why: `UninstallOperations` needs the same name cleanup as `InstallOperations`, but the helpers live as methods of `InstallOperations`.

Steps:
1. In `utils.py`, add these two functions at the end of the file (exact code):
```python
def sanitize_name(name: str) -> str:
    """Make an application name safe to use as a file name."""
    return ''.join(c if c.isalnum() or c in ' -_' else '_' for c in name).strip()


def sanitize_version(version: str) -> str:
    """Make a version string safe to use as a file name."""
    return ''.join(c if c.isalnum() or c in '.-_' else '_' for c in version).strip()
```
2. In `operations.py`, add `sanitize_name` and `sanitize_version` to the `from .utils import (...)` list (keep alphabetical order: after `run_cmd`, `safe_rmtree`... ruff will tell you if the order is wrong; run `ruff check --fix src/app_dir_launcher/operations.py` only for import sorting).
3. In `operations.py`, change the bodies of `InstallOperations._sanitize_name` and `_sanitize_version` to delegate:
```python
    def _sanitize_name(self, name: str) -> str:
        return sanitize_name(name)

    def _sanitize_version(self, version: str) -> str:
        return sanitize_version(version)
```
   (Keep the methods: `daemon.py` and tests still call them.)
4. In `test_utils.py` add (import the two functions at the top):
```python
def test_sanitize_name():
    assert sanitize_name('Foo (Beta).x') == 'Foo _Beta__x'
    assert sanitize_name('  Foo  ') == 'Foo'


def test_sanitize_version():
    assert sanitize_version('1.2.3-rc1') == '1.2.3-rc1'
    assert sanitize_version('1.2/3') == '1.2_3'
```
Verify: pytest (whole suite) same as baseline plus 2 new passing; ruff clean.
Commit: `refactor: share sanitize helpers via utils`

---
## TASK 1.2 — path guard for deletions

**Read first / Allowed files:** `src/app_dir_launcher/utils.py`, `src/app_dir_launcher/operations.py`, `src/tests/test_utils.py`, `src/tests/test_uninstaller.py`.

Why: `_uninstall_from_manifest` deletes whatever paths a manifest file lists. A corrupt or tampered manifest could delete anything.

Steps:
1. In `utils.py` add (exact code):
```python
def is_within(path: Path, roots: list[Path]) -> bool:
    """True if `path` lies strictly inside one of `roots`.

    The last path component is NOT resolved, so a symlink is judged by where the link
    itself lives, not by where it points.
    """
    try:
        candidate = path.parent.resolve() / path.name
    except OSError:
        return False
    for root in roots:
        try:
            resolved_root = root.resolve()
        except OSError:
            continue
        if candidate != resolved_root and resolved_root in candidate.parents:
            return True
    return False
```
2. In `operations.py` add to the utils import: `is_within`.
3. In `UninstallOperations` add this method (exact code), above `_find_manifest`:
```python
    def _allowed_roots(self) -> list[Path]:
        return [self.config.install_dir, self.config.desktop_dir, self.config.watch_dir]
```
4. In `_uninstall_from_manifest`, change the loop over `manifest.get('entries', [])` to:
```python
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
   (Remove the old loop lines it replaces; do not leave both.)
5. Tests. In `test_utils.py` add:
```python
def test_is_within(tmp_path: Path):
    root = tmp_path / 'root'
    root.mkdir()
    inside = root / 'a'
    inside.write_text('x')
    outside = tmp_path / 'b'
    outside.write_text('x')
    assert is_within(inside, [root]) is True
    assert is_within(outside, [root]) is False
    assert is_within(root, [root]) is False  # the root itself is never removable
    link = root / 'link'
    link.symlink_to(outside)
    assert is_within(link, [root]) is True  # the link lives inside root
```
   In `test_uninstaller.py` add a test (use the fixtures already used by `test_uninstall_from_manifest`; look at that test first and copy its setup) named `test_manifest_path_outside_roots_is_not_removed`: create a file `victim = tmp_path / 'victim.txt'` outside every managed directory, write a manifest in `mock_config.install_dir` with name `Evil`, version `1.0`, desktop_name `Evil-1.0.desktop` and ONE entry `{'path': str(victim), 'type': 'file', 'size': 0}`; create a desktop file in `mock_config.watch_dir` with `Name=Evil`; call `await uninstaller.uninstall(desktop_path)` (patch `app_dir_launcher.uninstaller.notify` like the other tests); assert `victim.exists()`.
Verify: whole suite green; ruff clean.
Commit: `fix: never remove paths outside managed directories`

---
## TASK 1.3 — safe manual uninstall (the data-loss bug)

**Read first / Allowed files:** `src/app_dir_launcher/operations.py`, `src/tests/test_uninstaller.py`.

Rule for this task: when no manifest exists we may delete ONLY paths that can be computed EXACTLY. We never use `glob` for deletion.

Steps:
1. In `operations.py`, replace the ENTIRE body of `UninstallOperations._manual_uninstall` (keep the signature) with exactly:
```python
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
```
2. Make sure `sanitize_name`, `sanitize_version` are imported in `operations.py` (done in task 1.1).
3. Add this regression test to `test_uninstaller.py` (copy the fixture usage of `test_uninstall_missing_manual_cleanup`):
```python
async def test_manual_uninstall_does_not_touch_other_apps(mock_config: Config):
    uninstaller = AppImageUninstaller(mock_config)

    other_dir = mock_config.install_dir / 'Foo-Bar-2.0'
    other_dir.mkdir()
    (other_dir / 'data').write_text('keep me')
    pending = mock_config.watch_dir / 'Foo-2.0.AppImage'
    pending.write_text('pending download')
    sibling = mock_config.watch_dir / 'Foo Studio'
    sibling.write_text('other app launcher')

    desktop_path = mock_config.watch_dir / 'Foo.desktop'
    desktop_path.write_text('[Desktop Entry]\nType=Application\nName=Foo\nX-AppImage-Version=1.0\n')

    with patch('app_dir_launcher.uninstaller.notify'):
        assert await uninstaller.uninstall(desktop_path) is True

    assert (other_dir / 'data').exists()
    assert pending.exists()
    assert sibling.exists()
    assert not desktop_path.exists()
```
4. The existing test `test_uninstall_missing_manual_cleanup` must still pass unchanged.
Verify: suite green; ruff clean. Also run: `grep -n "glob(" src/app_dir_launcher/operations.py` — the only remaining `glob(` calls must be `iterdir`-style reads: `install_dir.glob('*.manifest')` inside `_find_manifest`. If you still see `glob(f'{safe_name}` anywhere, you did not finish.
Commit: `fix: manual uninstall only removes exactly-derived paths`
