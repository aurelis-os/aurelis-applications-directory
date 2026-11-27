# PHASE 8 — Docs match the code; close test gaps

---
## TASK 8.1 — documentation matches the code

**Allowed files:** `README.md`, `doc/architecture.md`, `doc/config.md`, `doc/usage.md`, `doc/troubleshooting.md`. (Do NOT edit `doc/spec.md` and do NOT edit `doc/fixplan/`.)

Do not invent features. Use ONLY the facts below (they are verified against the code after phases 1–7). For each doc: read it fully, then `grep -n` for each wrong statement listed and fix it.

FACTS:
1. Config directory is `~/.config/applications-directory-launcher/` (NOT `app-dir-launcher`). Files: `config.toml`, `ignore`, `lock.json` (temporary update locks, expire after 15 minutes), `appimage-launch-prefs.json`.
2. State directory is `~/.local/state/applications-directory-launcher/` with `seen.json` (AppImages already offered; a changed file is offered again; delete the file to be asked again).
3. Single-instance lock is an abstract Unix socket (no file). NOT a file lock.
4. Install is done through a PyQt6 wizard (separate process spawned by the daemon). Exit codes: 0 done, 1 cancelled, 2 error. Only one wizard runs at a time.
5. The code lives in: `operations.py` (all install/uninstall logic), `installer.py`/`uninstaller.py` (thin async wrappers that add notifications), `wizard.py` (Qt UI), `appimage_launch.py` (the `appimage-launch` entry point for double-click), `extract.py` (extraction), `watcher.py`, `daemon.py`, `desktop.py`, `config.py`, `update_lock.py`, `seen.py`, `single_instance.py`, `utils.py`.
6. AppImages are inspected without running them when `unsquashfs` (package `squashfs-tools`) is installed; otherwise the preview is limited and the file is executed only after the user clicks Install.
7. Install steps: extract to a temp dir inside the install dir, move to `~/.local/share/appimages/<NAME>-<VERSION>/`, rename the `.desktop` to `<NAME>-<VERSION>.desktop`, rewrite `Exec` (program replaced by the absolute `AppRun`, arguments and `%U`-style field codes kept), `Icon` (absolute path), remove `TryExec`, create a symlink in `~/.local/share/applications/<NAME>-<VERSION>.desktop` and a symlink in `~/Applications/<NAME>` (no `.desktop` extension; `<NAME> - <VERSION>` if the name is taken), write `<NAME>-<VERSION>.manifest`, then dispose of the original AppImage: delete (default), move to `~/Applications/Pool`, or leave in place. Any failure rolls everything created back and keeps the AppImage.
8. Uninstall: delete the symlink in `~/Applications` → the daemon finds the manifest by that link's path and opens the uninstall wizard; Cancel puts the link back. The manifest lists every path; only paths inside `~/Applications`, `~/.local/share/appimages`, `~/.local/share/applications` are removed.
9. Same app, newer version: the wizard offers "Remove the old version" (the old one is removed only after the new one installed) or "Keep the old version" (its link becomes `<NAME> v<VERSION>`).
10. Version comes from `X-AppImage-Version` in the `.desktop`, else from the file name (e.g. `-1.2.3-`), else the file's modification date.
11. Installation: `make install` is per-user (no sudo): private venv in `~/.local/share/app-dir-launcher/venv`, commands linked in `~/.local/bin`, user service installed with `app-dir-launcher --install-service`. The unit starts with the graphical session. `make uninstall` removes these; installed apps are not touched.
12. If the wizard does not appear: the service needs `DISPLAY`/`WAYLAND_DISPLAY`; run `systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XAUTHORITY` and restart the service.
13. `make run` uses `test/home` as `$HOME` (needs `.venv`).
14. Config keys: `watch_dir`, `install_dir`, `desktop_dir`, `poll_interval`, `debounce_seconds`. Ignore file: one glob per line, `#` comments.

Checks (must all print nothing): 
- `grep -rn "config/app-dir-launcher" README.md doc/*.md`
- `grep -rn "file lock\|fcntl\|flock" README.md doc/*.md`
- `grep -rn "sudo" README.md doc/*.md`
- `grep -rn "Atomic operations" README.md doc/*.md` (replace with the true statement from fact 7)
Verify: suite and ruff still green (docs only).
Commit: `docs: align documentation with the implementation`

---
## TASK 8.2 — test gaps and the stray `MagicMock` directories

**Allowed files:** `src/tests/*.py`.

1. Run the full suite; run `ls -d MagicMock 2>&1`. If a `MagicMock` directory appears in the project root, find the cause: `grep -rn "TemporaryDirectory" src/tests src/app_dir_launcher`. A test must not patch `tempfile.TemporaryDirectory` with a bare `MagicMock` while production code builds paths from it. Fix by removing that patch and using real temporary directories. Delete the stray `MagicMock` directory afterwards (`rm -rf MagicMock`).
2. If any test failing in the Phase 0 baseline still fails: for each, read the test and the code it tests, and fix the CODE if the test is right, or the test's wrong expectation if the code is now intentionally different (task notes in PROGRESS.md list those). If you cannot decide: BLOCKED.
3. Add `src/tests/test_two_versions.py` — an end-to-end test of the main scenario using the real operations (no Qt). Use this skeleton (fill in `create_structure` by copying the helper style from `test_integration.py`; it must write `AppRun` and `<name>.desktop` with `Name=Foo` and `X-AppImage-Version=<version>` under the given directory):
```python
"""Two installed versions of one app can be uninstalled independently."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.operations import InstallOperations, UninstallOperations


def create_structure(target: Path, version: str) -> None:
    target.mkdir(parents=True, exist_ok=True)
    (target / 'AppRun').write_text('#!/bin/sh\n')
    (target / 'AppRun').chmod(0o755)
    (target / 'foo.desktop').write_text(
        f'[Desktop Entry]\nType=Application\nName=Foo\nX-AppImage-Version={version}\n'
        'Exec=foo %U\nIcon=foo\n'
    )


@pytest.fixture
def config(tmp_path: Path, monkeypatch) -> Config:
    home = tmp_path / 'home'
    for d in ('Applications', '.local/share/applications', '.local/share/appimages'):
        (home / d).mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    return Config.load()


def _install(config: Config, version: str, existing=None, action=None):
    appimage = config.watch_dir / f'Foo-{version}.AppImage'
    appimage.write_text('fake')

    def fake_extract(path, dest_parent, allow_execute=False):
        target = Path(dest_parent) / 'squashfs-root'
        create_structure(target, version)
        return target

    with patch('app_dir_launcher.operations.extract_appimage', side_effect=fake_extract):
        return InstallOperations(config).install(
            appimage, None, 'delete', existing, action
        )


def test_keep_old_then_uninstall_each_independently(config: Config):
    ok, _ = _install(config, '1.0')
    assert ok
    old = json.loads((config.install_dir / 'Foo-1.0.manifest').read_text())
    ok, _ = _install(config, '2.0', existing=old, action='keep')
    assert ok

    ops = UninstallOperations(config)
    m1 = ops.find_manifest_by_link_name('Foo v1.0')
    m2 = ops.find_manifest_by_link_name('Foo')
    assert m1['version'] == '1.0' and m2['version'] == '2.0'

    # uninstall version 1.0 only
    ok, _ = ops.uninstall(ops.desktop_path_for(m1))
    assert ok
    assert not (config.install_dir / 'Foo-1.0').exists()
    assert (config.install_dir / 'Foo-2.0').exists()
    assert (config.watch_dir / 'Foo').is_symlink()
    assert not (config.watch_dir / 'Foo v1.0').exists()


def test_exec_arguments_survive_install(config: Config):
    ok, info = _install(config, '1.0')
    assert ok
    text = (config.install_dir / 'Foo-1.0' / 'Foo-1.0.desktop').read_text()
    assert f'Exec={config.install_dir / "Foo-1.0" / "AppRun"} %U' in text
```
   Run it. If it fails, FIRST re-read the failing assertion and the related code; fix only your test setup mistakes. If it reveals a real bug in production code, do NOT fix production code here: write `BLOCKED: real bug found: <assertion> <output>` in PROGRESS.md.
4. Make sure no test writes outside `tmp_path` (every test that touches `Path.home()` must set `HOME` via `monkeypatch.setenv`). `git status --short` after a full test run must show nothing unexpected.
Verify: suite green, ruff clean.
Commit: `test: end-to-end two-version scenario and cleanup of mock directories`

---
## HUMAN CHECKLIST (not for the model) — manual smoke test with a real AppImage
Use a throwaway HOME so nothing real is touched:
```bash
mkdir -p /tmp/h/Applications
HOME=/tmp/h .venv/bin/python -m app_dir_launcher --test-mode     # terminal 1  (test mode forces HOME=test/home; to use /tmp/h run the module without --test-mode but with HOME set)
cp SomeApp-1.0.AppImage /tmp/h/Applications/                       # terminal 2 → wizard appears
```
Check: install works; AppImage disposition respected; app appears under `/tmp/h/.local/share/applications`; double wizard does not appear for two files at once; delete the link `/tmp/h/Applications/<Name>` → uninstall wizard; Cancel restores the link; install 2.0 with "Keep old" → two links; delete `<Name> v1.0` → only 1.0 is removed; restart the daemon → nothing is offered again.
