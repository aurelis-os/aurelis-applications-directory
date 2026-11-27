# Troubleshooting

## The wizard does not appear

The service needs `DISPLAY` or `WAYLAND_DISPLAY`. The log then says: `No DISPLAY or WAYLAND_DISPLAY in the service environment`. Fix:

```bash
systemctl --user import-environment DISPLAY WAYLAND_DISPLAY XAUTHORITY
systemctl --user restart app-dir-launcher.service
```

The file is not marked as handled in this case, so it is offered again once the display is available.

## The daemon does not start

```bash
systemctl --user status app-dir-launcher.service
journalctl --user -u app-dir-launcher.service -f
```

- **Service not enabled:** `app-dir-launcher --install-service`, or `systemctl --user enable --now app-dir-launcher.service`.
- **Command not found:** the unit runs `~/.local/bin/app-dir-launcher`; run `make install` again.
- **Python:** 3.11 or newer is required.
- **Another instance is already running:** the daemon holds an abstract Unix socket (no file on disk). Stop the other instance (`systemctl --user stop app-dir-launcher.service`, or a `make run` process). A crashed instance releases it automatically.
- **Exits with "File watcher stopped unexpectedly":** systemd restarts it after 5 seconds; check the journal for the cause.
- The service starts with the graphical session (`graphical-session.target`), not at boot.

## An AppImage is not offered

1. Check the ignore patterns: `cat ~/.config/applications-directory-launcher/ignore`.
2. It was already offered. Offered files are listed in `~/.local/state/applications-directory-launcher/seen.json`; a changed file is offered again. Delete the file to be asked again.
3. The file must have the `.AppImage` extension (any letter case) or be an ELF file with the AppImage marker.
4. Wait for the copy or download to finish; the file must keep the same size for `debounce_seconds`.
5. Watch the log: `journalctl --user -u app-dir-launcher.service -f`.

## Install fails

The wizard shows the failure, a notification is sent, and everything the install created is rolled back; the AppImage is kept. Typical log lines:

- `Insufficient disk space for extraction` — the install directory needs 3× the AppImage size free: `df -h ~/.local/share/appimages`.
- `No .desktop file found` — the AppImage has no launcher.
- `Extraction failed` — the file is damaged, or it could not be run for extraction (see below).

### Extraction and `unsquashfs`

If `unsquashfs` (package `squashfs-tools`) is installed, AppImages are inspected and extracted without being run. Without it, the preview in the wizard is limited ("install squashfs-tools to preview"), and the file is executed (`--appimage-extract`) only after you click Install; it is made executable at that point. AppImages that need FUSE to run may then fail; install FUSE with your distribution's package manager and log in again. Try it by hand in a throwaway directory:

```bash
cd "$(mktemp -d)" && ~/Applications/YourApp.AppImage --appimage-extract
```

### Permission denied

```bash
ls -ld ~/.local/share/appimages ~/.local/share/applications ~/Applications
```

## Desktop entry not appearing

```bash
cat ~/.local/share/applications/YourApp-1.0.0.desktop
desktop-file-validate ~/.local/share/applications/YourApp-1.0.0.desktop
update-desktop-database ~/.local/share/applications
```

`Exec` must point to the absolute `AppRun` (arguments are kept), `Icon` must be an absolute path, and `TryExec` is removed. A validation failure is only logged as a warning.

## Uninstall problems

- **Nothing happens when I delete a link:** only links created by an install (listed in a manifest) trigger the wizard. Deleting other files in `~/Applications` is ignored.
- **I cancelled and the link came back:** that is intended.
- **Two versions installed:** delete the link of the version you want to remove (`<n> v<VERSION>` for the older one); the other version stays.
- **Uninstall skipped during an update:** when updating an app and choosing to keep the old version, the old link is temporarily locked to prevent the daemon from incorrectly triggering uninstall when it's renamed. The lock expires automatically after 15 minutes. If a crashed wizard left a lock behind, delete `~/.config/applications-directory-launcher/lock.json`.
- **No manifest:** only paths computed from `Name` and `X-AppImage-Version` are removed, never by pattern.

## Manual cleanup

Prefer the uninstall wizard. If you must clean up by hand, remove exactly the paths listed in the manifest `~/.local/share/appimages/<n>-<VERSION>.manifest` (name, version and link names are in the file):

```bash
rm -r ~/.local/share/appimages/AppName-1.0.0
rm ~/.local/share/appimages/AppName-1.0.0.manifest
rm ~/.local/share/applications/AppName-1.0.0.desktop
rm ~/Applications/AppName          # or "AppName - 1.0.0" / "AppName v1.0.0"
```

## Notifications

`notify-send` is optional (`libnotify-bin` on Debian/Ubuntu, `libnotify` on Arch/Fedora). Without it the messages go to the log only. A notification daemon (`dunst`, `mako`, your desktop's own) must be running to display them.

## Inotify

The daemon watches with inotify and falls back to polling every `poll_interval` seconds if inotify is unavailable; the log then contains `inotify unavailable, falling back to polling`. If the kernel limit of watches or instances is too low, raise `fs.inotify.max_user_watches` and `fs.inotify.max_user_instances` as the system administrator (for example in `/etc/sysctl.d/`).

## Debugging

Run the daemon in the foreground with debug logging, in test mode with the project's `test/home` as `$HOME`:

```bash
make run
```

For a different throwaway home, start the module without `--test-mode`:

```bash
HOME=/tmp/h python -m app_dir_launcher
```

## Logs

Logs go to stdout, which systemd collects: `journalctl --user -u app-dir-launcher.service`. There is no log file.

## Reporting a problem

Include the distribution, the Python version, whether `unsquashfs` is installed, the AppImage name and the relevant journal lines.
