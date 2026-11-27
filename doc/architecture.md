# Architecture

## Overview

App Dir Launcher is a Python daemon that monitors a directory (`~/Applications` by default) for AppImage files and automatically installs them into the system application menu.

## Component Diagram

```
┌────────────────────────────────────────────────────────────────┐
│                        Daemon (daemon.py)                      │
│  ┌─────────────┐  ┌──────────────┐  ┌────────────────┐         │
│  │  FileWatcher│  │ Installer    │  │ Uninstaller    │         │
│  │ (watcher.py)│  │(installer.py)│  │(uninstaller.py)│         │
│  └──────┬──────┘  └──────┬───────┘  └──────┬─────────┘         │
│         │                │                │                    │
│         ▼                ▼                ▼                    │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │                    Config (config.py)                   │   │
│  └─────────────────────────────────────────────────────────┘   │
│         │                │                │                    │
│         ▼                ▼                ▼                    │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐             │
│  │   Desktop   │  │  Notifier   │  │   Utils     │             │
│  │ (desktop.py)│  │(notifier.py)│  │ (utils.py)  │             │
│  └─────────────┘  └─────────────┘  └─────────────┘             │
└────────────────────────────────────────────────────────────────┘
```

## Data Flow

### Installation Flow

1. **File Watcher** detects new `.AppImage` file in `~/Applications`
2. **Debounce** waits for file size stability (2s default)
3. **Installer** extracts AppImage to temp directory using `--appimage-extract`
4. **Desktop Parser** finds and parses `.desktop` file from extracted contents
5. **Name/Version** extracted from desktop file (version falls back to file mtime)
6. **Extracted contents** moved to `~/.local/share/appimages/NAME-VERSION/`
7. **Desktop file** renamed to `NAME-VERSION.desktop`, `Exec` and `Icon` updated to absolute paths
8. **Symlinks** created:
   - `~/.local/share/applications/NAME-VERSION.desktop` → extracted desktop
   - `~/Applications/NAME.desktop` → extracted desktop (or `NAME - VERSION.desktop` if conflict)
9. **Original AppImage** removed from `~/Applications`
10. **Manifest** written as JSON tracking all created files
11. **Notification** sent via `notify-send` with launch action

### Uninstallation Flow

1. **File Watcher** detects removed `.desktop` file from `~/Applications`
2. **Uninstaller** parses desktop file to get `Name`
3. **Manifest** located in `~/.local/share/appimages/` matching name
4. **All entries** from manifest removed (directories, files, symlinks)
5. **Desktop symlinks** removed from `~/.local/share/applications/` and `~/Applications/`
6. **Notification** sent via `notify-send`

## Key Classes

### Daemon (`daemon.py`)
- Main entry point, single-instance lock via abstract Unix socket
- Signal handling (SIGTERM, SIGINT) for clean shutdown
- Coordinates watcher, installer, uninstaller

### FileWatcher (`watcher.py`)
- Primary: Linux inotify via `asyncio` + raw `os.read()` on fd
- Fallback: Polling scan every 30s (configurable)
- Debouncing: 2s size stability check before processing events
- Ignore patterns from config

### AppImageInstaller (`installer.py`)
- Extracts AppImage using `--appimage-extract`
- Handles `AppDir` → `squashfs-root` symlink case
- Finds desktop file recursively
- Updates `Exec` and `Icon` to absolute paths
- Creates symlinks and manifest

### AppImageUninstaller (`uninstaller.py`)
- Reads manifest for complete cleanup
- Falls back to manual cleanup if manifest missing
- Removes all tracked files and symlinks

### DesktopFile (`desktop.py`)
- Uses `configparser` for robust parsing
- Preserves formatting with `space_around_delimiters=False`
- Validates with `desktop-file-validate` if available

### Config (`config.py`)
- TOML config at `~/.config/applications-directory-launcher/config.toml`
- Ignore patterns at `~/.config/applications-directory-launcher/ignore` (glob, `#` comments)
- XDG-compliant paths

## Single-Instance Lock

Single-instance enforcement via abstract Unix socket. The socket name is derived from the config directory path.

## Manifest Format

JSON file at `~/.local/share/appimages/NAME-VERSION.manifest`:

```json
{
  "name": "AppName",
  "version": "1.0.0",
  "desktop_name": "AppName-1.0.0.desktop",
  "entries": [
    {"path": "/home/user/.local/share/appimages/AppName-1.0.0", "type": "directory", "size": 123456},
    {"path": "/home/user/.local/share/appimages/AppName-1.0.0.desktop", "type": "file", "size": 1024},
    {"path": "/home/user/.local/share/appimages/AppName-1.0.0.manifest", "type": "file", "size": 512},
    {"path": "/home/user/.local/share/applications/AppName-1.0.0.desktop", "type": "symlink", "size": 0},
    {"path": "/home/user/Applications/AppName.desktop", "type": "symlink", "size": 0}
  ]
}
```

## Systemd Integration

User service at `~/.config/systemd/user/app-dir-launcher.service`:
- Starts on graphical session
- Restarts on failure
- Security hardening: `NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=strict`
- Read/write paths limited to necessary directories

## Error Handling

- Extract to a temp dir inside the install dir, move to `~/.local/share/appimages/<NAME>-<VERSION>/`, rename the `.desktop` to `<NAME>-<VERSION>.desktop`, rewrite `Exec` (program replaced by the absolute `AppRun`, arguments and `%U`-style field codes kept), `Icon` (absolute path), remove `TryExec`, create a symlink in `~/.local/share/applications/<NAME>-<VERSION>.desktop` and a symlink in `~/Applications/<NAME>` (no `.desktop` extension; `<NAME> - <VERSION>` if the name is taken), write `<NAME>-<VERSION>.manifest`, then dispose of the original AppImage: delete (default), move to `~/Applications/Pool`, or leave in place. Any failure rolls everything created back and keeps the AppImage.
- Disk space check before extraction
- Graceful fallback for missing `notify-send` and `desktop-file-validate`
- Debouncing prevents race conditions on file creation/deletion
- Single-instance lock released on crash