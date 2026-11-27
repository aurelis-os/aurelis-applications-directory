# Configuration

All paths are relative to `$HOME`. The launcher does not read the `XDG_*` environment variables.

## Files

| Path | Purpose |
| --- | --- |
| `~/.config/applications-directory-launcher/config.toml` | settings (optional) |
| `~/.config/applications-directory-launcher/ignore` | ignore patterns (optional) |
| `~/.config/applications-directory-launcher/lock.json` | temporary update locks, expire after 15 minutes; written by the wizard, safe to delete |
| `~/.config/applications-directory-launcher/appimage-launch-prefs.json` | answers saved by `appimage-launch` ("Run, don't ask again") |
| `~/.local/state/applications-directory-launcher/seen.json` | AppImages already offered; a changed file is offered again; delete the file to be asked again |

## config.toml

Every key is optional. Defaults:

```toml
# Directory to watch for AppImage files
watch_dir = "~/Applications"

# Directory where applications are installed
install_dir = "~/.local/share/appimages"

# Directory for the .desktop links (application menu)
desktop_dir = "~/.local/share/applications"

# Polling interval in seconds, used only when inotify is unavailable
poll_interval = 30

# Seconds a file's size must stay unchanged before it is processed
debounce_seconds = 2
```

`~` is expanded. Example:

```toml
watch_dir = "~/MyApps"
poll_interval = 60
debounce_seconds = 5
```

Restart the service after changing the file: `systemctl --user restart app-dir-launcher.service`.

Uninstall only removes paths inside `watch_dir`, `install_dir` and `desktop_dir`, so keep these three directories separate from other data.

## Wizard Preferences

The installation wizard saves your choices as defaults for the next time it runs. These preferences are automatically written to `config.toml` when you change them in the wizard UI.

```toml
# Keep the AppImage file after installation (default: false)
wizard_keep_appimage = false

# Where to move kept AppImage: "leave" (in place) or "pool" (move to Applications/Pool)
# This setting only applies when wizard_keep_appimage is true (default: "pool")
wizard_appimage_disposition = "pool"

# When updating an existing app: "remove" the old version or "keep" both versions (default: "remove")
wizard_old_version_action = "remove"
```

**How it works:**
- When you check "Keep AppImage file", that choice becomes the default for future installations
- When you choose "Leave it alone" or "Move to Applications/Pool", that becomes the default
- When you choose "Remove the old version" or "Keep the old version" during an update, that becomes the default for future updates

These defaults are restored the next time you open the installation wizard with any AppImage file.

**Note:** The wizard saves preferences by rewriting `config.toml`. Any manual comments or formatting in the file will be lost. If you've hand-edited your config and want to preserve it, back it up before running the wizard.


## ignore

One glob pattern per line. Lines starting with `#` are comments; empty lines are skipped. Patterns are matched against the file **name** only, with shell-style `fnmatch` rules (`*`, `?`, `[seq]`, `[!seq]`). Matching is case-sensitive.

```
# Ignore test builds
*test*.AppImage
# Ignore one app
MyApp-*.AppImage
OldApp-1.0.0.AppImage
```

## systemd service

`app-dir-launcher --install-service` (run by `make install`) writes the unit to `~/.config/systemd/user/app-dir-launcher.service`. The unit text comes from the package (`app_dir_launcher/data/app-dir-launcher.service`).

To customize it, edit the installed copy and reload:

```bash
systemctl --user edit --full app-dir-launcher.service
systemctl --user restart app-dir-launcher.service
```

Re-running `--install-service` overwrites your changes. Key settings: `ExecStart=%h/.local/bin/app-dir-launcher`, `Restart=on-failure`, `RestartSec=5`, `NoNewPrivileges=true`, started by `graphical-session.target`.

## Test mode

`--test-mode` (or `APP_DIR_LAUNCHER_TEST_MODE=1`) forces `$HOME` to `<project>/test/home` and uses a separate single-instance lock, so it can run next to the real service:

```bash
make run
```

Manual runs with a different throwaway home (for example `/tmp/h`) must start the module **without** `--test-mode` and with `HOME=/tmp/h` set. Never run the daemon or the wizards against your real home while testing.
