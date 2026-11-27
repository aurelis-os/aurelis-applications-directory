# App Dir Launcher

A Python daemon that monitors `~/Applications` for AppImage files, automatically installs them to `~/.local/share/appimages`, creates `.desktop` entries in `~/.local/share/applications` and `~/Applications`, and handles uninstallation when `.desktop` files are removed.

## Features

- **Automatic AppImage installation** — Drop an `.AppImage` file into `~/Applications` and it's automatically extracted, integrated, and made launchable
- **Desktop integration** — Creates proper `.desktop` files with `Exec` and `Icon` pointing to absolute paths
- **Clean uninstallation** — Removing the `.desktop` file from `~/Applications` triggers complete removal of all installed files
- **Manifest tracking** — JSON manifest tracks every file created for reliable uninstallation
- **Version handling** — Extracts version from `.desktop` file, falls back to AppImage modification time
- **Ignore patterns** — Configurable glob patterns to ignore specific files
- **Desktop notifications** — Uses `notify-send` for install/uninstall notifications with launch actions
- **Systemd user service** — Runs automatically on login, no root required

## Installation

### One-liner Install (Recommended)

```bash
curl -fsSL https://raw.githubusercontent.com/aurelis-os/aurelis-applications-directory/main/install.sh | bash
```

This downloads and runs the install script which clones the repository and runs `make install`.

### One-liner Uninstall

```bash
curl -fsSL https://raw.githubusercontent.com/aurelis-os/aurelis-applications-directory/main/uninstall.sh | bash
```

### From Source

```bash
git clone https://github.com/aurelis-os/aurelis-applications-directory
cd aurelis-applications-directory
make install
```

This installs the Python package, installs and enables the systemd user service. The daemon will start automatically on your next login.

To start it immediately without logging out:

```bash
systemctl --user start app-dir-launcher.service
```

### Manual Run (for testing)

```bash
make run
```

This runs the daemon in test mode using `test/home` as `$HOME`.

## Usage

1. Place any `.AppImage` file in `~/Applications`
2. The daemon detects it, extracts it, and creates desktop entries
3. The application appears in your application menu
4. To uninstall, delete the `.desktop` file from `~/Applications`

## Configuration

### Config File: `~/.config/applications-directory-launcher/config.toml`

```toml
# Directory to watch for AppImage files (default: ~/Applications)
watch_dir = "~/Applications"

# Directory where AppImages are extracted (default: ~/.local/share/appimages)
install_dir = "~/.local/share/appimages"

# Directory for .desktop files (default: ~/.local/share/applications)
desktop_dir = "~/.local/share/applications"

# Polling interval in seconds when inotify is unavailable (default: 30)
poll_interval = 30

# Debounce time in seconds for file size stability (default: 2)
debounce_seconds = 2
```

### Ignore File: `~/.config/applications-directory-launcher/ignore`

One glob pattern per line. Lines starting with `#` are comments.

```
# Ignore test files
*test*.AppImage
# Ignore specific app
MyApp-*.AppImage
```

## Directory Structure

After installation, the following structure is created:

```
~/.local/share/appimages/
├── AppName-1.0.0/              # Extracted AppImage contents
│   ├── AppRun
│   ├── usr/
│   └── ...
├── AppName-1.0.0.desktop       # Desktop file (symlinked to ~/.local/share/applications/)
├── AppName-1.0.0.manifest      # JSON manifest tracking all files
└── ...

~/.local/share/applications/
├── AppName-1.0.0.desktop       # Symlink to above

~/Applications/
├── AppName.desktop             # Symlink to above (or AppName - 1.0.0.desktop if name exists)
```

## Manifest Format

Each installation creates a JSON manifest at `~/.local/share/appimages/NAME-VERSION.manifest`:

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

## Development

### Running Tests

```bash
make test
```

### Linting

```bash
make lint
```

### Formatting

```bash
make format
```

## Troubleshooting

### Daemon not starting

Check the systemd service status:

```bash
systemctl --user status app-dir-launcher.service
journalctl --user -u app-dir-launcher.service -f
```

### AppImage not installing

1. Check if the file matches ignore patterns in `~/.config/applications-directory-launcher/ignore`
2. Ensure the file has `.AppImage` extension
3. Check logs: `journalctl --user -u app-dir-launcher.service -f`

### Desktop entry not appearing

Run `desktop-file-validate` on the generated `.desktop` file:

```bash
desktop-file-validate ~/.local/share/applications/AppName-1.0.0.desktop
```

### Manual cleanup

If something goes wrong, you can manually remove an installation:

```bash
rm -rf ~/.local/share/appimages/AppName-1.0.0*
rm ~/.local/share/applications/AppName-1.0.0.desktop
rm ~/Applications/AppName.desktop
```

## License

GPLv3+ — see [LICENSE](LICENSE) for details.