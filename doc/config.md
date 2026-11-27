# Configuration

## Config File

Location: `~/.config/applications-directory-launcher/config.toml`

All options are optional. Defaults shown below.

```toml
# Directory to watch for AppImage files
# Default: ~/Applications
watch_dir = "~/Applications"

# Directory where AppImages are extracted
# Default: ~/.local/share/appimages
install_dir = "~/.local/share/appimages"

# Directory for .desktop files (system application menu)
# Default: ~/.local/share/applications
desktop_dir = "~/.local/share/applications"

# Polling interval in seconds when inotify is unavailable
# Default: 30
poll_interval = 30

# Debounce time in seconds for file size stability
# Default: 2
debounce_seconds = 2
```

### Example

```toml
watch_dir = "~/MyApps"
install_dir = "~/MyAppImages"
poll_interval = 60
debounce_seconds = 5
```

## Ignore File

Location: `~/.config/applications-directory-launcher/ignore`

One glob pattern per line. Lines starting with `#` are comments. Empty lines are ignored.

Patterns are matched against the filename only (not full path) using `fnmatch` (shell-style glob).

### Syntax

- `*` — matches any characters except `/`
- `?` — matches any single character except `/`
- `[seq]` — matches any character in seq
- `[!seq]` — matches any character not in seq

### Example

```ignore
# Ignore test files
*test*.AppImage
*Test*.AppImage

# Ignore specific app
MyApp-*.AppImage

# Ignore beta versions
*beta*.AppImage
*Beta*.AppImage

# Ignore specific file
OldApp-1.0.0.AppImage
```

## Environment Variables

- `HOME` — Used to expand `~` in paths. Can be overridden for testing.

## XDG Compliance

All paths follow XDG Base Directory Specification:
- Config: `$XDG_CONFIG_HOME/applications-directory-launcher/` (default `~/.config/applications-directory-launcher/`)
- Data: `$XDG_DATA_HOME/appimages/` (default `~/.local/share/appimages/`)
- Applications: `$XDG_DATA_HOME/applications/` (default `~/.local/share/applications/`)
- State: `$XDG_STATE_HOME/applications-directory-launcher/` (default `~/.local/state/applications-directory-launcher/`)

## Systemd Service Configuration

The systemd user service is installed to `~/.config/systemd/user/app-dir-launcher.service`.

To customize the service, copy it and modify:

```bash
cp systemd/app-dir-launcher.service ~/.config/systemd/user/
# Edit the file
systemctl --user daemon-reload
systemctl --user restart app-dir-launcher.service
```

### Service Options

Key settings in the service file:

- `ExecStart` — Path to the launcher executable
- `Restart=on-failure` — Auto-restart on crash
- `RestartSec=5` — Wait 5s before restart
- `Environment=PYTHONUNBUFFERED=1` — Unbuffered Python output for logging
- Security hardening:
  - `NoNewPrivileges=true`
  - `PrivateTmp=true`
  - `ProtectSystem=strict`
  - `ProtectHome=read-only`
  - `ReadWritePaths` — Only necessary directories

## Testing Configuration

For testing, use `--test-mode` flag which sets `HOME` to `test/home` directory:

```bash
HOME=/path/to/test/home python -m app_dir_launcher --test-mode
```

The test home directory should have:
```
test/home/
├── Applications/
├── .local/
│   └── share/
│       ├── applications/
│       └── appimages/
├── .config/
│   └── applications-directory-launcher/
└── .local/
    └── state/
        └── applications-directory-launcher/
```