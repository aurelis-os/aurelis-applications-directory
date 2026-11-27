# App Dir Launcher

A small Python daemon that watches `~/Applications` for AppImage files. When one appears, a PyQt6 wizard offers to install it: the AppImage is extracted, a launcher is added to the application menu, and a link is created in `~/Applications`. Deleting that link starts an uninstall wizard.

## Features

- **Install wizard** — drop an `.AppImage` into `~/Applications` and a wizard shows its name, version and size, then installs it after you confirm
- **Safe inspection** — with `unsquashfs` (package `squashfs-tools`) installed, an AppImage is inspected without being run; the file is executed only after you click Install
- **Desktop integration** — the `.desktop` file gets an absolute `Exec` (arguments and field codes such as `%U` are kept) and an absolute `Icon`
- **Uninstall by deleting the link** — delete the link in `~/Applications` and the uninstall wizard opens; Cancel puts the link back
- **Manifest tracking** — a JSON manifest lists every installed path; only paths inside the managed directories are ever removed
- **Several versions** — installing a newer version of an installed app lets you remove or keep the old one
- **Rollback** — any failed install rolls back everything it created and keeps the AppImage
- **Launch wizard** — `appimage-launch` (for double-click in a file manager) offers *Install* or *Run*
- **Ignore patterns** — glob patterns to skip files
- **Notifications** — `notify-send`, if available
- **User service** — a systemd user service starts with the graphical session; no root required

## Installation

Per-user, no root needed. Requires Python 3.11+. `squashfs-tools` is recommended.

### From source

```bash
git clone https://github.com/aurelis-os/aurelis-applications-directory
cd aurelis-applications-directory
make install
```

`make install`:

- creates a private virtual environment in `~/.local/share/app-dir-launcher/venv`,
- links the commands `app-dir-launcher` and `appimage-launch` into `~/.local/bin`,
- installs and starts the user service with `app-dir-launcher --install-service`.

The unit starts with your graphical session. Make sure `~/.local/bin` is in your `PATH`.

### One-liner

```bash
curl -fsSL https://raw.githubusercontent.com/aurelis-os/aurelis-applications-directory/main/install.sh | bash
```

This clones the repository to `~/.local/share/aurelis-applications-directory` and runs `make install`. Set `APP_DIR_LAUNCHER_REF` to a tag or commit to pin a version.

### Uninstall the launcher

```bash
make uninstall
# or
curl -fsSL https://raw.githubusercontent.com/aurelis-os/aurelis-applications-directory/main/uninstall.sh | bash
```

This removes the service, the command links and the private venv. Applications you installed with it are **not** touched.

### Start without logging out

```bash
systemctl --user start app-dir-launcher.service
```

### Manual run (for testing)

```bash
make run
```

Runs the daemon in test mode with `test/home` as `$HOME` (needs a `.venv` in the project). Never test against your real home directory.

## Usage

See [doc/usage.md](doc/usage.md). In short:

1. Copy an `.AppImage` into `~/Applications`.
2. The install wizard opens. Choose what happens to the original file and click Install.
3. The app appears in your application menu and as a link in `~/Applications`.
4. To uninstall, delete that link. The uninstall wizard opens.

## Configuration

Config directory: `~/.config/applications-directory-launcher/`

| File | Purpose |
| --- | --- |
| `config.toml` | settings (all optional) |
| `ignore` | glob patterns of files to ignore |
| `lock.json` | temporary update locks, expire after 15 minutes |
| `appimage-launch-prefs.json` | answers saved by `appimage-launch` |

State directory: `~/.local/state/applications-directory-launcher/` contains `seen.json`, the AppImages that were already offered. A changed file is offered again; delete `seen.json` to be asked again about everything.

```toml
watch_dir = "~/Applications"
install_dir = "~/.local/share/appimages"
desktop_dir = "~/.local/share/applications"
poll_interval = 30
debounce_seconds = 2
```

Ignore file: one glob per line, `#` starts a comment. Details in [doc/config.md](doc/config.md).

## What an install creates

```
~/.local/share/appimages/
├── Foo-1.0/                 # extracted AppImage (contains AppRun)
│   └── Foo-1.0.desktop      # rewritten launcher
└── Foo-1.0.manifest         # JSON list of everything created

~/.local/share/applications/
└── Foo-1.0.desktop          # symlink to the launcher above

~/Applications/
├── Foo                      # symlink to the launcher (no .desktop extension)
└── Pool/                    # only if you chose "Move to Applications/Pool"
```

If `Foo` already exists in `~/Applications`, the new link is called `Foo - 1.0`. When you keep an old version while installing a newer one, the old link becomes `Foo v1.0`.

The version comes from `X-AppImage-Version` in the `.desktop` file, otherwise from the file name (for example `-1.2.3-`), otherwise from the file's modification date.

More: [doc/architecture.md](doc/architecture.md), [doc/troubleshooting.md](doc/troubleshooting.md).

## Development

```bash
make test     # pytest
make lint     # ruff check
make format   # ruff format
```

Tests use temporary home directories and never touch your real `$HOME`.

## License

GPLv3+ — see [LICENSE](LICENSE).
