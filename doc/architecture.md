# Architecture

## Overview

App Dir Launcher is a Python daemon that watches `~/Applications` (configurable). When an AppImage appears it starts a PyQt6 install wizard in a separate process; when the link of an installed app is deleted it starts an uninstall wizard. All file operations live in `operations.py`.

## Modules

| Module | Role |
| --- | --- |
| `daemon.py` | main loop, single-instance lock, signal handling, spawns the wizards, one wizard at a time |
| `watcher.py` | inotify watcher (package `inotify`) with polling fallback; debounce by file-size stability |
| `operations.py` | **all** install and uninstall logic (`InstallOperations`, `UninstallOperations`) |
| `installer.py`, `uninstaller.py` | thin async wrappers around `operations.py` that add notifications |
| `wizard.py` | Qt UI: install wizard, uninstall wizard, shared widgets |
| `appimage_launch.py` | the `appimage-launch` entry point (double-click: Install or Run) |
| `extract.py` | extraction, with `unsquashfs` when possible, without running the AppImage |
| `desktop.py` | `.desktop` parsing and rewriting (`configparser`, `strict=False`, UTF-8) |
| `config.py` | loads `config.toml` and the ignore file |
| `update_lock.py` | temporary locks (`lock.json`) so an update is not mistaken for an uninstall |
| `seen.py` | `seen.json`, the AppImages already offered |
| `single_instance.py` | single-instance lock |
| `notifier.py`, `utils.py` | notifications and shared helpers |

```
        ┌───────────────────────── daemon.py ──────────────────────────┐
        │  watcher.py ──events──► serialized handler (one wizard)      │
        └──────────────┬───────────────────────────┬───────────────────┘
                       │ spawns                    │ spawns
                       ▼                           ▼
        python -m app_dir_launcher        python -m app_dir_launcher
          --wizard-install <file>           --wizard-uninstall <desktop>
                       │                           │
                       └────────► wizard.py ◄──────┘
                                      │
                                      ▼
                    operations.py (InstallOperations / UninstallOperations)
                       │            │             │
                  extract.py    desktop.py      utils.py
```

## Single-instance lock

`single_instance.py` binds an abstract Unix socket (`\0app-dir-launcher-lock`; test mode uses a different name). The abstract namespace has no file on disk, and the kernel frees the name when the process exits, even after a crash. A second daemon fails to bind and exits with an error.

## Event handling

- The watcher is started before the startup scan, so a file arriving during the scan is not missed.
- Events are handled one at a time (`_wizard_lock`), and the same path is never handled twice at once.
- Install: a new AppImage that is not in `seen.json` → install wizard. The file is marked as seen once the wizard has run (installed, cancelled or failed), so it is not offered again after a restart.
- Uninstall: a deleted entry in the watch directory is looked up **by link path** in the manifests (`find_manifest_by_link_name`). Entries that no manifest owns are ignored. Links locked in `lock.json` (during an update) are skipped by both the watcher and the daemon event handler.
- Wizard exit codes: `0` done, `1` cancelled, `2` error (notification). On cancel of an uninstall the daemon recreates the exact link the user removed.
- If no `DISPLAY`/`WAYLAND_DISPLAY` is available, the daemon logs a clear error and does not mark the file as handled.
- If the watcher stops unexpectedly, the daemon exits with status 1 so systemd restarts it.

### Update Lock Mechanism

During an update, when the user chooses to keep the old version, the system must rename the old symlink (e.g., `AppName` → `AppName v1.0`) to make room for the new version. This rename generates a deletion event for the old link name, which could incorrectly trigger the uninstall wizard.

To prevent this race condition, the update lock mechanism uses a two-layer defense:

1. **Lock refresh before rename** (`operations.py`): immediately before renaming the old symlink, the lock on the old name is refreshed to extend its TTL by 15 minutes from that moment.

2. **Selective unlock** (`wizard.py`): when keeping the old version, the wizard only unlocks the new versioned name immediately. The old plain-name lock is left to expire naturally via TTL, ensuring it remains active when the daemon processes the deletion event.

This ensures that by the time the daemon receives the filesystem deletion event (typically milliseconds later), the lock is still active and the uninstall wizard is correctly skipped. Normal uninstalls (user manually deletes a link) are unaffected because those links are never locked.

## Install steps

`InstallOperations.install()` does, in this order:

1. Check free disk space (3× the AppImage size) in the install directory.
2. Extract to a temporary directory inside the install directory (`extract-*`; leftovers are cleaned at daemon start). `extract.py` uses `unsquashfs` with the squashfs offset read from the ELF header when `unsquashfs` is installed. Only if that is impossible does it run `<appimage> --appimage-extract`, and only the install step is allowed to do that (the wizard preview never executes the file).
3. Handle the `AppDir` / `squashfs-root` symlink case, find the `.desktop` file (top level first), read `Name` and the version.
4. Move the extracted tree to `~/.local/share/appimages/<n>-<VERSION>/`.
5. Rename the `.desktop` to `<n>-<VERSION>.desktop` and rewrite it: `Exec` (the program is replaced by the absolute `AppRun`; arguments and `%U`-style field codes are kept), `Icon` (absolute path), remove `TryExec`.
6. For an update, remove the old version (*Remove the old version*, only now, after the new one is in place) or rename its link to `<n> v<VERSION>` (*Keep the old version*). When keeping the old version, the lock on the old link name is refreshed immediately before the rename to prevent the daemon from incorrectly triggering uninstall.
7. Create the symlink `~/.local/share/applications/<n>-<VERSION>.desktop` and the symlink `~/Applications/<n>` (no `.desktop` extension; `<n> - <VERSION>` if the name is taken).
8. Write `<n>-<VERSION>.manifest`.
9. Dispose of the original AppImage: delete (default), move to `~/Applications/Pool`, or leave in place.

`<n>` and `<VERSION>` are sanitized for use in file names. Any failure rolls back everything created so far (newest first, only inside the managed directories) and keeps the AppImage.

The version comes from `X-AppImage-Version`, else from the file name (for example `-1.2.3-`), else from the file's modification date.

## Uninstall steps

1. The user deletes `~/Applications/<n>`; the daemon finds the manifest by that path and opens the wizard.
2. `UninstallOperations` removes every path in the manifest, but only if it lies inside `~/Applications`, `~/.local/share/appimages` or `~/.local/share/applications`; anything else is refused and logged.
3. Without a manifest, only paths computed exactly from `Name` + `X-AppImage-Version` are removed (never by glob); with several installed versions of the same name and no way to tell them apart, nothing is guessed.

## Manifest format

`~/.local/share/appimages/<n>-<VERSION>.manifest`:

```json
{
  "id": "AppName-1.0.0",
  "name": "AppName",
  "version": "1.0.0",
  "desktop_name": "AppName-1.0.0.desktop",
  "watch_link": "/home/user/Applications/AppName",
  "entries": [
    {"path": "/home/user/.local/share/appimages/AppName-1.0.0", "type": "directory", "size": 123456},
    {"path": "/home/user/.local/share/appimages/AppName-1.0.0/AppName-1.0.0.desktop", "type": "file", "size": 1024},
    {"path": "/home/user/.local/share/appimages/AppName-1.0.0.manifest", "type": "file", "size": 512},
    {"path": "/home/user/.local/share/applications/AppName-1.0.0.desktop", "type": "symlink", "size": 0},
    {"path": "/home/user/Applications/AppName", "type": "symlink", "size": 0}
  ]
}
```

Manifests written by older versions have no `id`; it is derived from `desktop_name`.

## Files outside the install directories

| Path | Content |
| --- | --- |
| `~/.config/applications-directory-launcher/config.toml`, `ignore` | configuration |
| `~/.config/applications-directory-launcher/lock.json` | update locks to prevent uninstall triggers during rename operations (expire after 15 minutes) |
| `~/.config/applications-directory-launcher/appimage-launch-prefs.json` | `appimage-launch` answers |
| `~/.local/state/applications-directory-launcher/seen.json` | AppImages already offered |

## systemd

`app-dir-launcher --install-service` copies the unit shipped inside the package (`app_dir_launcher/data/app-dir-launcher.service`) to `~/.config/systemd/user/`, reloads systemd and runs `enable --now`. The unit:

- starts with the graphical session (`WantedBy=graphical-session.target`),
- runs `~/.local/bin/app-dir-launcher`, `Restart=on-failure`, `RestartSec=5`,
- sets `NoNewPrivileges=true`. Stronger sandbox options (`ProtectSystem`, `PrivateTmp`) are deliberately not used because they break the GUI wizard.

The service needs `DISPLAY` or `WAYLAND_DISPLAY` to show wizards; see [troubleshooting](troubleshooting.md).

## Error handling summary

- Failed install → full rollback, the AppImage is kept, a notification is sent.
- Missing `notify-send` or `desktop-file-validate` → logged and skipped.
- A failing event handler is logged and does not stop the watcher.
- A watcher failure ends the daemon with a non-zero exit code.
