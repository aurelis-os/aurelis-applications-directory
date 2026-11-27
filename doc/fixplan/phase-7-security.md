# PHASE 7 — Security hardening

Problems: the wizards RUN the dropped file (`--appimage-extract` executes it) just to show a preview, before the user clicks anything; "don't ask again" is keyed by file name only; `tempfile.mktemp`; radio buttons write preferences before the user confirms.

Design: read AppImages WITHOUT running them using `unsquashfs` at the squashfs offset (found by parsing the ELF header). Running the file is allowed only after the user clicked Install (or Run).

You may skip tasks 7.3 and 7.4 if `which unsquashfs` finds nothing on this machine; do 7.1 and 7.2 regardless.

---
## TASK 7.1 — launch preferences keyed by file content, saved only on confirm

**Read first / Allowed files:** `src/app_dir_launcher/appimage_launch.py`, `src/tests/test_appimage_launch.py` (NEW).

Steps (exact edits in `appimage_launch.py`):
1. Add imports at the top (alphabetical in the stdlib block): `import hashlib`, `import os`.
2. Add `from .utils import atomic_write, find_desktop_file` (replace the existing `from .utils import find_desktop_file`).
3. Add this function in the "Prefs helpers" section:
```python
def _file_key(path: Path) -> str:
    """Identify an AppImage by name, size and the first/last MiB, not by name alone."""
    size = path.stat().st_size
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        digest.update(f.read(1024 * 1024))
        if size > 2 * 1024 * 1024:
            f.seek(-1024 * 1024, os.SEEK_END)
            digest.update(f.read(1024 * 1024))
    return f'{path.name}:{size}:{digest.hexdigest()[:16]}'
```
4. Replace `_save_prefs` body with:
```python
    atomic_write(PREFS_PATH, json.dumps(prefs, indent=2))
```
   (`atomic_write` creates the parent directory itself.)
5. In `LaunchWizard.__init__` replace `self.filename = appimage_path.name` with `self.filename = _file_key(appimage_path)`.
6. In `main()` replace `filename = appimage_path.name` with `filename = _file_key(appimage_path)`.
7. Replace the methods `_on_radio_changed`, `_on_dont_ask_changed`, `_on_action` with exactly (and delete the line `self._chk_dont_ask.toggled.connect(self._on_dont_ask_changed)` in `__init__`):
```python
    def _on_radio_changed(self):
        if self._radio_install.isChecked():
            self._action_btn.setText('Proceed')
            self._chk_dont_ask.setEnabled(False)
            self._chk_dont_ask.setChecked(False)
        else:
            self._action_btn.setText('Run')
            self._chk_dont_ask.setEnabled(True)

    def _on_action(self):
        self._cleanup()
        if self._radio_install.isChecked():
            _remove_entry(self._prefs, self.filename)
            _save_prefs(self._prefs)
            config = Config.load()
            self._install_wizard = InstallWizard(self.appimage_path, config)
            self._install_wizard.show()
            self.hide()
        else:
            _set_run_entry(self._prefs, self.filename, self._chk_dont_ask.isChecked())
            _save_prefs(self._prefs)
            mode = self.appimage_path.stat().st_mode
            if not os.access(self.appimage_path, os.X_OK):
                self.appimage_path.chmod(mode | 0o111)  # the user explicitly chose Run
            subprocess.Popen([str(self.appimage_path)])
            sys.exit(0)
```
   In `main()`, the early "dont_ask" branch also needs the chmod: before `subprocess.Popen([str(appimage_path)])` in `main()` add
```python
        if not os.access(appimage_path, os.X_OK):
            appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
```
8. Test file `src/tests/test_appimage_launch.py`:
```python
"""Tests for launch preference keys."""

import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from app_dir_launcher.appimage_launch import _file_key  # noqa: E402


def test_key_changes_with_content_and_name(tmp_path: Path):
    a = tmp_path / 'a.AppImage'
    a.write_bytes(b'x' * 100)
    b = tmp_path / 'b.AppImage'
    b.write_bytes(b'x' * 100)
    key_a = _file_key(a)
    assert key_a == _file_key(a)
    assert key_a != _file_key(b)  # different name
    a.write_bytes(b'y' * 100)
    assert _file_key(a) != key_a  # different content


def test_key_depends_on_tail_of_large_files(tmp_path: Path):
    a = tmp_path / 'a.AppImage'
    a.write_bytes(b'x' * (3 * 1024 * 1024))
    key = _file_key(a)
    data = bytearray(a.read_bytes())
    data[-1] = ord('y')
    a.write_bytes(bytes(data))
    assert _file_key(a) != key
```
   (The `# noqa: E402` here is the ONE allowed `noqa`, needed because of the env var set before import.)
Verify: suite and ruff green.
Commit: `fix: key launch preferences on file content and save them only on confirm`

---
## TASK 7.2 — no `tempfile.mktemp`

**Allowed files:** `src/app_dir_launcher/appimage_launch.py`.

1. Add `import shutil` to the module imports (stdlib block) and delete the inline `import shutil` inside `_extract_info`.
2. Replace
```python
                icon_tmp = Path(tempfile.mktemp(suffix=found.suffix, prefix='launch-icon-'))
                shutil.copy2(found, icon_tmp)
                icon_path = icon_tmp
```
with
```python
                fd, icon_name = tempfile.mkstemp(suffix=found.suffix, prefix='launch-icon-')
                os.close(fd)
                icon_tmp = Path(icon_name)
                shutil.copyfile(found, icon_tmp)
                icon_path = icon_tmp
```
3. `grep -n "mktemp" src/app_dir_launcher/appimage_launch.py` must print only the `mkstemp` line.
Verify: suite and ruff green.
Commit: `fix: use mkstemp for the icon temp file`

---
## TASK 7.3 — extract without running the AppImage (new module)

**Allowed files:** `src/app_dir_launcher/extract.py` (NEW), `src/tests/test_extract.py` (NEW).

Create `src/app_dir_launcher/extract.py` with exactly:
```python
"""Extract an AppImage, preferably without executing it."""

import logging
import os
import shutil
import struct
import subprocess
from pathlib import Path

from .utils import run_cmd

logger = logging.getLogger(__name__)

SQUASHFS_MAGICS = (b'hsqs', b'sqsh')


class ExtractError(Exception):
    """The AppImage could not be extracted."""


def squashfs_offset(path: Path) -> int | None:
    """Offset of the squashfs image inside a type-2 AppImage, or None if it can't be found.

    The image starts right after the ELF runtime, i.e. at e_shoff + e_shentsize * e_shnum.
    """
    try:
        with open(path, 'rb') as f:
            header = f.read(64)
            if len(header) < 64 or header[:4] != b'\x7fELF' or header[5] != 1:
                return None  # not ELF, or not little-endian
            if header[4] == 2:  # 64-bit
                (shoff,) = struct.unpack_from('<Q', header, 0x28)
                (shentsize, shnum) = struct.unpack_from('<HH', header, 0x3A)
            elif header[4] == 1:  # 32-bit
                (shoff,) = struct.unpack_from('<I', header, 0x20)
                (shentsize, shnum) = struct.unpack_from('<HH', header, 0x2E)
            else:
                return None
            offset = shoff + shentsize * shnum
            f.seek(offset)
            if f.read(4) in SQUASHFS_MAGICS:
                return offset
    except (OSError, struct.error):
        return None
    return None


def extract_appimage(appimage_path: Path, dest_parent: Path, allow_execute: bool = False) -> Path:
    """Extract `appimage_path` into `dest_parent/squashfs-root` and return that path.

    Uses `unsquashfs` (does not run the file). Only if that is impossible AND
    `allow_execute` is True does it fall back to `<appimage> --appimage-extract`.
    """
    target = dest_parent / 'squashfs-root'
    offset = squashfs_offset(appimage_path)
    unsquashfs = shutil.which('unsquashfs')

    if offset is not None and unsquashfs:
        result = run_cmd(
            [unsquashfs, '-n', '-f', '-d', str(target), '-o', str(offset), str(appimage_path)],
            check=False,
        )
        if result.returncode == 0 and target.is_dir():
            return target
        logger.warning('unsquashfs failed for %s: %s', appimage_path, result.stderr)
        shutil.rmtree(target, ignore_errors=True)

    if not allow_execute:
        raise ExtractError(f'Cannot inspect {appimage_path.name} without running it')

    try:
        if not os.access(appimage_path, os.X_OK):
            appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
        run_cmd([str(appimage_path), '--appimage-extract'], cwd=dest_parent, check=True)
    except (subprocess.CalledProcessError, OSError) as e:
        raise ExtractError(f'Extraction failed for {appimage_path.name}: {e}') from e
    return target
```
Create `src/tests/test_extract.py`:
```python
"""Tests for extract module."""

import struct
from pathlib import Path

import pytest

from app_dir_launcher import extract
from app_dir_launcher.extract import ExtractError, extract_appimage, squashfs_offset


def _fake_appimage(path: Path, shoff: int = 128, shentsize: int = 64, shnum: int = 2) -> int:
    header = bytearray(64)
    header[0:4] = b'\x7fELF'
    header[4] = 2  # 64-bit
    header[5] = 1  # little endian
    struct.pack_into('<Q', header, 0x28, shoff)
    struct.pack_into('<HH', header, 0x3A, shentsize, shnum)
    offset = shoff + shentsize * shnum
    data = bytearray(offset + 16)
    data[: len(header)] = header
    data[offset : offset + 4] = b'hsqs'
    path.write_bytes(bytes(data))
    return offset


def test_squashfs_offset_found(tmp_path: Path):
    f = tmp_path / 'a.AppImage'
    expected = _fake_appimage(f)
    assert squashfs_offset(f) == expected


def test_squashfs_offset_rejects_non_elf_and_missing_magic(tmp_path: Path):
    text = tmp_path / 't'
    text.write_text('hello')
    assert squashfs_offset(text) is None
    bad = tmp_path / 'b'
    _fake_appimage(bad)
    data = bytearray(bad.read_bytes())
    data[-16:-12] = b'XXXX'
    bad.write_bytes(bytes(data))
    assert squashfs_offset(bad) is None
    assert squashfs_offset(tmp_path / 'missing') is None


def test_no_unsquashfs_and_no_permission_to_execute_raises(tmp_path: Path, monkeypatch):
    f = tmp_path / 'a.AppImage'
    _fake_appimage(f)
    monkeypatch.setattr(extract.shutil, 'which', lambda name: None)
    with pytest.raises(ExtractError):
        extract_appimage(f, tmp_path, allow_execute=False)
    assert not f.stat().st_mode & 0o111  # the file was not made executable
```
Verify: suite and ruff green. (Do NOT run the fake AppImage.)
Commit: `feat: extract AppImages without executing them when unsquashfs is available`

---
## TASK 7.4 — use extract.py; never execute before the user confirms

**Read first / Allowed files:** `src/app_dir_launcher/operations.py`, `src/app_dir_launcher/wizard.py`, `src/app_dir_launcher/appimage_launch.py`, `src/tests/test_installer.py`, `src/tests/test_integration.py`.

### Part A — operations.py (install, user already confirmed → execution allowed as fallback)
1. Add `from .extract import extract_appimage` to the imports.
2. In `_install_to_temp`, replace these lines
```python
        if not os.access(appimage_path, os.X_OK):
            appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
        run_cmd([str(appimage_path), '--appimage-extract'], cwd=tmp_path, check=True)
```
with
```python
        extract_appimage(appimage_path, tmp_path, allow_execute=True)
```
   Leave the following `squashfs = tmp_path / 'squashfs-root'` logic unchanged.
3. Remove `import os` and `run_cmd` from the imports of `operations.py` only if ruff reports them as unused.
4. UPDATE THE TESTS (this is the explicit exception to the "do not change tests" rule). In `test_installer.py` and `test_integration.py` every occurrence of `patch('app_dir_launcher.operations.run_cmd')` becomes `patch('app_dir_launcher.operations.extract_appimage')`. The side-effect functions currently have the signature `run_cmd_side_effect(cmd, cwd, check)` and build the structure under `Path(cwd) / 'squashfs-root'`. Change each to
```python
                    def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                        target = Path(dest_parent) / 'squashfs-root'
                        if target.exists():
                            shutil.rmtree(target)
                        create_extracted_structure(target)   # keep the same helper call/arguments as before
                        return target
```
   and `mock_run_cmd.side_effect = run_cmd_side_effect` becomes `mock_extract.side_effect = extract_side_effect` (rename the mock variable consistently). Keep the helper-call arguments exactly as they were in each test. Do not change any assertion.

### Part B — wizard.py `InfoPage.load_appimage` (BEFORE confirmation → never execute)
1. Add imports: `from .extract import ExtractError, extract_appimage`. Remove the inline `from .utils import run_cmd` inside `load_appimage`.
2. In `load_appimage`, delete the lines
```python
            if not os.access(appimage_path, os.X_OK):
                appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
            run_cmd([str(appimage_path), '--appimage-extract'], cwd=tmp_path, check=True)
            extract_dir = tmp_path / 'squashfs-root'
```
   and put in their place exactly:
```python
            try:
                extract_dir = extract_appimage(appimage_path, tmp_path, allow_execute=False)
            except ExtractError as e:
                logger.warning('%s', e)
                self._info = {
                    'name': appimage_path.stem,
                    'version': get_appimage_version_from_filename(appimage_path)
                    or get_file_mtime_iso(appimage_path).split('T')[0],
                    'generic_name': '',
                    'comment': 'Details unavailable: install squashfs-tools to preview '
                    'without running the file.',
                    'icon_hint': None,
                    'size_bytes': appimage_path.stat().st_size,
                }
                self._update_labels()
                return
```
   Keep everything after (the `appdir_link` handling, desktop parsing, icon) unchanged.
3. `grep -n "chmod" src/app_dir_launcher/wizard.py` must print nothing. Remove `import os` from `wizard.py` only if ruff reports it unused.

### Part C — appimage_launch.py `_extract_info`
1. Add `from .extract import extract_appimage`.
2. Replace
```python
            subprocess.run(
                [str(appimage_path), '--appimage-extract'], cwd=tmp, capture_output=True, check=True
            )
            extract_dir = tmp / 'squashfs-root'
```
   with `extract_dir = extract_appimage(appimage_path, tmp, allow_execute=False)`. (The surrounding broad `except Exception: pass` already handles `ExtractError`; the wizard then shows just the file name.)

Verify: suite and ruff green; `grep -rn "appimage-extract" src/app_dir_launcher` prints ONLY lines inside `extract.py`.
Commit: `fix: inspect AppImages without executing them before the user confirms`
