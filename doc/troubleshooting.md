# Troubleshooting

## Daemon Not Starting

### Check Service Status

```bash
systemctl --user status app-dir-launcher.service
```

### View Logs

```bash
journalctl --user -u app-dir-launcher.service -f
```

### Common Issues

1. **Service not enabled**
   ```bash
   systemctl --user enable --now app-dir-launcher.service
   ```

2. **Python not found or wrong version**
   - Requires Python 3.11+
   - Check with `python --version`

3. **Permission denied on lock file**
   ```bash
   rm ~/.local/state/app-dir-launcher/lock
   ```

4. **Another instance running**
   - The daemon uses a file lock at `~/.local/state/app-dir-launcher/lock`
   - Only one instance can run at a time

## AppImage Not Installing

### Check Ignore Patterns

```bash
cat ~/.config/app-dir-launcher/ignore
```

Patterns matching the filename will cause the file to be ignored.

### Verify File Extension

Only files ending in `.AppImage` (case-sensitive) are processed.

### Check Disk Space

```bash
df -h ~/.local/share/appimages
```

The daemon checks for 3x the AppImage size before extraction.

### Check Logs for Errors

```bash
journalctl --user -u app-dir-launcher.service -f | grep -i error
```

Common errors:
- `No .desktop file found` — AppImage missing desktop file
- `Extraction failed` — AppImage corrupted or not executable
- `Insufficient disk space` — Free up space

### Make AppImage Executable

```bash
chmod +x ~/Applications/YourApp.AppImage
```

## Desktop Entry Not Appearing

### Validate Desktop File

```bash
desktop-file-validate ~/.local/share/applications/YourApp-1.0.0.desktop
```

If validation fails, the daemon logs a warning but continues.

### Check Desktop File Content

```bash
cat ~/.local/share/applications/YourApp-1.0.0.desktop
```

Verify:
- `Exec=` points to absolute path of AppRun
- `Icon=` points to absolute path of icon
- `Type=Application`
- `Name=` is set

### Update Desktop Database

```bash
update-desktop-database ~/.local/share/applications
```

## Notifications Not Showing

### Check notify-send

```bash
which notify-send
notify-send "Test" "Notification works"
```

If `notify-send` is not installed:
- Install `libnotify-bin` (Debian/Ubuntu)
- Install `libnotify` (Arch/Fedora)
- The daemon falls back to logging if not available

### Check Notification Daemon

Ensure a notification daemon is running:
- `dunst`, `mako`, `notification-daemon`, etc.

## Manual Cleanup

If something goes wrong, manually remove an installation:

```bash
# Remove extracted AppImage
rm -rf ~/.local/share/appimages/AppName-1.0.0

# Remove manifest
rm ~/.local/share/appimages/AppName-1.0.0.manifest

# Remove desktop symlinks
rm ~/.local/share/applications/AppName-1.0.0.desktop
rm ~/Applications/AppName.desktop
# or if version in name:
rm ~/Applications/AppName\ -\ 1.0.0.desktop
```

## Debug Mode

Run daemon in foreground with debug logging:

```bash
HOME=/path/to/test/home python -m app_dir_launcher --test-mode
```

Or set log level:

```bash
LOG_LEVEL=DEBUG python -m app_dir_launcher
```

## Inotify Issues

### Inotify Not Available

The daemon falls back to polling (30s interval by default). Check logs for:
```
inotify unavailable, falling back to polling
```

### Increase Inotify Limits

If watching many files, increase kernel limits:

```bash
# Temporary
sysctl fs.inotify.max_user_watches=524288
sysctl fs.inotify.max_user_instances=512

# Permanent
echo "fs.inotify.max_user_watches=524288" | sudo tee /etc/sysctl.d/99-inotify.conf
echo "fs.inotify.max_user_instances=512" | sudo tee -a /etc/sysctl.d/99-inotify.conf
sudo sysctl --system
```

## AppImage Extraction Issues

### AppImage Not Extracting

Some AppImages don't support `--appimage-extract`. Try manually:

```bash
cd /tmp
~/Applications/YourApp.AppImage --appimage-extract
```

### FUSE Issues

AppImages use FUSE. Ensure FUSE is installed and user is in `fuse` group:

```bash
# Debian/Ubuntu
sudo apt install fuse
sudo usermod -a -G fuse $USER

# Arch
sudo pacman -S fuse2
```

Then log out and back in.

### Permission Denied on Extraction

Ensure the install directory is writable:

```bash
ls -ld ~/.local/share/appimages
```

## Symlink Loop Detection

The installer handles `AppDir` → `squashfs-root` symlinks automatically. If you encounter issues:

```bash
# Check for symlinks in extracted directory
ls -la ~/.local/share/appimages/AppName-1.0.0/
```

## Systemd Service Not Starting on Login

### Enable Lingering

For user services to start at boot (not just login):

```bash
loginctl enable-linger $USER
```

### Check Graphical Session Target

The service requires `graphical-session.target`. Ensure you're logging into a graphical session.

## Logs Location

- Systemd journal: `journalctl --user -u app-dir-launcher.service`
- No separate log file by default (logs to stdout/journal)

## Getting Help

1. Check existing issues on GitHub
2. Run with `--test-mode` and debug logging
3. Include relevant logs when reporting issues
4. Specify: distribution, Python version, AppImage being installed