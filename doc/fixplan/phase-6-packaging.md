# PHASE 6 — Packaging, systemd service, install scripts

Problems: the unit file points at `~/.local/bin/app-dir-launcher` but `make install` installs with `sudo pip` into `/usr/local`; `--install-service` reads a file from the source tree that is not packaged; `ReadWritePaths=` of missing directories makes the service fail to start; the sandbox flags break a GUI service; scripts run `sudo` and `curl | bash` on an unpinned branch.

Design decisions (already made):
- Per-user install, no sudo: a private venv at `~/.local/share/app-dir-launcher/venv`, scripts linked into `~/.local/bin`.
- The unit file ships INSIDE the Python package (`src/app_dir_launcher/data/`), and `app-dir-launcher --install-service` installs it to `~/.config/systemd/user/`.
- The unit keeps only `NoNewPrivileges=true`. `PrivateTmp`/`ProtectHome`/`ProtectSystem` are removed because the service starts GUI wizards (X11 sockets live in `/tmp`, Qt writes caches into `$HOME`) and runs the AppImages themselves.

---
## TASK 6.1 — service unit as package data

**Allowed files:** `src/app_dir_launcher/data/app-dir-launcher.service` (moved), `systemd/` (removed), `pyproject.toml`, `src/app_dir_launcher/__main__.py`, `src/tests/test_service.py` (NEW).

Steps:
1. `mkdir -p src/app_dir_launcher/data && git mv systemd/app-dir-launcher.service src/app_dir_launcher/data/app-dir-launcher.service`. If `systemd/` is now empty, remove it with `rmdir systemd`.
2. Replace the ENTIRE content of `src/app_dir_launcher/data/app-dir-launcher.service` with exactly:
```
[Unit]
Description=App Dir Launcher - installs AppImages dropped into ~/Applications
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=exec
ExecStart=%h/.local/bin/app-dir-launcher
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1
NoNewPrivileges=true

[Install]
WantedBy=graphical-session.target
```
3. In `pyproject.toml`, append at the END of the file:
```
[tool.setuptools.package-data]
app_dir_launcher = ["data/*.service"]
```
4. In `__main__.py`, replace the first statement of `install_service` (the `service_content = (...)` expression spanning 3 lines) with:
```python
    from importlib.resources import files

    service_content = (
        files('app_dir_launcher')
        .joinpath('data/app-dir-launcher.service')
        .read_text(encoding='utf-8')
    )
```
   Keep `import subprocess` and everything after it unchanged. Remove the now-unused `from pathlib import Path`-based expression only; `Path` is still used elsewhere in the file, keep that import.
5. Create `src/tests/test_service.py`:
```python
"""Tests for the packaged systemd unit."""

from importlib.resources import files


def test_unit_is_packaged_and_sane():
    text = files('app_dir_launcher').joinpath('data/app-dir-launcher.service').read_text()
    assert 'ExecStart=%h/.local/bin/app-dir-launcher' in text
    assert 'Restart=on-failure' in text
    assert 'ProtectHome' not in text
    assert 'PrivateTmp' not in text
    assert 'WantedBy=graphical-session.target' in text
```
6. Reinstall in the venv so package data is picked up: `.venv/bin/pip install -e .` (allowed: no new packages).
Verify: suite and ruff green; `test ! -e systemd/app-dir-launcher.service` succeeds.
Commit: `fix: ship the systemd unit inside the package and drop sandbox flags that break the GUI`

---
## TASK 6.2 — Makefile, install.sh, uninstall.sh

**Allowed files:** `Makefile`, `install.sh`, `uninstall.sh`.

IMPORTANT: Makefile recipe lines MUST start with a TAB character, not spaces.

1. Replace the `.PHONY` line of the Makefile with `.PHONY: test lint format run launch-test install uninstall`.
2. Replace the `install:` and `uninstall:` targets (and only those) with exactly (recipe lines start with a TAB):
```make
VENV := $(HOME)/.local/share/app-dir-launcher/venv
BIN := $(HOME)/.local/bin

install:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install .
	mkdir -p $(BIN)
	ln -sf $(VENV)/bin/app-dir-launcher $(BIN)/app-dir-launcher
	ln -sf $(VENV)/bin/appimage-launch $(BIN)/appimage-launch
	$(BIN)/app-dir-launcher --install-service

uninstall:
	systemctl --user disable --now app-dir-launcher.service 2>/dev/null || true
	rm -f $(HOME)/.config/systemd/user/app-dir-launcher.service
	systemctl --user daemon-reload 2>/dev/null || true
	rm -f $(BIN)/app-dir-launcher $(BIN)/appimage-launch
	rm -rf $(HOME)/.local/share/app-dir-launcher/venv
```
   Keep `test`, `lint`, `format`, `run`, `launch-test` and `.DEFAULT_GOAL := test` unchanged.
3. Replace the ENTIRE content of `install.sh` with:
```bash
#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/aurelis-os/aurelis-applications-directory"
REF="${APP_DIR_LAUNCHER_REF:-main}"   # set to a tag or commit to pin a version
SRC_DIR="${HOME}/.local/share/aurelis-applications-directory"

echo "Installing app-dir-launcher for user ${USER} (ref: ${REF})..."

if [[ -d "${SRC_DIR}/.git" ]]; then
    git -C "${SRC_DIR}" fetch --tags --quiet origin
else
    git clone --quiet "${REPO_URL}" "${SRC_DIR}"
fi
git -C "${SRC_DIR}" checkout --quiet "${REF}"
if git -C "${SRC_DIR}" symbolic-ref --quiet HEAD >/dev/null; then
    git -C "${SRC_DIR}" pull --quiet --ff-only
fi

make -C "${SRC_DIR}" install

echo "Installed. The service starts with your graphical session."
echo "Start it now with: systemctl --user start app-dir-launcher.service"
```
4. Replace the ENTIRE content of `uninstall.sh` with:
```bash
#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="${HOME}/.local/share/aurelis-applications-directory"

if [[ -f "${SRC_DIR}/Makefile" ]]; then
    make -C "${SRC_DIR}" uninstall
    rm -rf "${SRC_DIR}"
else
    echo "Source directory not found: ${SRC_DIR}; nothing to uninstall."
fi
echo "Uninstalled. Your installed AppImages in ~/.local/share/appimages were NOT touched."
```
5. Verify without installing anything: `make -n install` and `make -n uninstall` print the commands (no errors, no `sudo` in the output); `bash -n install.sh && bash -n uninstall.sh` print nothing; `grep -n sudo Makefile install.sh uninstall.sh` prints nothing.
Do NOT run `make install` or `make uninstall` (they would modify the real home).
Commit: `fix: per-user install without sudo; pin ref for install.sh`

---
## TASK 6.3 — refuse to start a wizard without a display

**Allowed files:** `src/app_dir_launcher/daemon.py`, `src/tests/test_daemon.py`.

Bug: a systemd user service may lack `DISPLAY`/`WAYLAND_DISPLAY`; the wizard then crashes, the daemon logs a vague message, and (because of task 4.3) would mark the file as handled. Fix: check first, log clearly, and mark an AppImage as handled only if a wizard really ran.

Steps:
1. Add at the top of `daemon.py` (imports) `import os`.
2. Add this method to `Daemon` (exact):
```python
    @staticmethod
    def _has_display() -> bool:
        return bool(os.environ.get('WAYLAND_DISPLAY') or os.environ.get('DISPLAY'))
```
3. Change `_spawn_install_wizard` to return `bool`: signature `-> bool`. At its start add
```python
        if not self._has_display():
            logger.error(
                'No DISPLAY or WAYLAND_DISPLAY in the service environment; cannot show the '
                'install wizard for %s. Run: systemctl --user import-environment DISPLAY '
                'WAYLAND_DISPLAY XAUTHORITY',
                appimage_path,
            )
            return False
```
   Make the method `return True` after the `try` block's if/elif chain finished (i.e. the process ran) and `return False` in the `except Exception` handler.
4. In `_handle_event_unlocked`, in the `created` branch change
```python
            await self._spawn_install_wizard(path)
            seen.mark_seen(path)
```
   to
```python
            if await self._spawn_install_wizard(path):
                seen.mark_seen(path)
```
5. Do the same display check at the start of `_spawn_uninstall_wizard` (same message, say "uninstall wizard", `return` with no value).
6. Tests in `test_daemon.py`:
```python
async def test_no_display_does_not_mark_seen(config: Config, monkeypatch):
    from app_dir_launcher import seen

    monkeypatch.delenv('DISPLAY', raising=False)
    monkeypatch.delenv('WAYLAND_DISPLAY', raising=False)
    f = config.watch_dir / 'a.AppImage'
    f.write_text('x')
    daemon = Daemon(config, test_mode=True)
    await daemon._handle_event(f, 'created')
    assert seen.is_seen(f) is False
```
   Existing daemon tests that replace `_spawn_install_wizard` with `AsyncMock()` keep working (its return value is truthy).
Verify: suite and ruff green.
Commit: `fix: clear error and no false "handled" mark when no display is available`
