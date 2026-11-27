# Usage

## Install an application

1. Copy or download an `.AppImage` into `~/Applications`. The daemon waits until the file size stops changing, so partial downloads are not offered.
2. The install wizard opens (a separate process started by the daemon). Only one wizard runs at a time; a second AppImage waits for its turn.
3. Choose what happens to the original AppImage after the install:
   - delete it (default),
   - keep it and move it to `~/Applications/Pool`,
   - keep it and leave it where it is.
4. Click **Install**. When the wizard can't inspect the file without running it (no `unsquashfs`), the file is executed only now, after you clicked Install.
5. The application appears in your menu and as a link `~/Applications/<name>`.

An AppImage that was already offered is not offered again after a daemon restart. A changed file (different size or modification time) is offered again. To be asked again about everything, delete `~/.local/state/applications-directory-launcher/seen.json`.

If the same version is already installed, the wizard says so and exits.

## Install a newer version

If an app with the same name is already installed, the wizard asks what to do with the old version:

- **Remove the old version** — the new version is installed first; the old one is removed only after that succeeded.
- **Keep the old version** — its link in `~/Applications` is renamed to `<name> v<version>` and both stay installed.

## Uninstall

Delete the link `~/Applications/<name>` (move it to the trash or `rm` it). The daemon finds the manifest that created that link and opens the uninstall wizard.

- **Uninstall** removes everything listed in the manifest. Only paths inside `~/Applications`, `~/.local/share/appimages` and `~/.local/share/applications` are removed.
- **Cancel** puts the link back exactly where it was.

With two versions installed, deleting `<name> v<version>` uninstalls only that version.

## Open an AppImage from a file manager

`appimage-launch` is the entry point for double-click:

```bash
appimage-launch /path/to/MyApp.AppImage
```

A small wizard offers **Install application** or **Run application**. For *Run* you can tick "Don't ask again for this application"; the answer is stored in `~/.config/applications-directory-launcher/appimage-launch-prefs.json`, keyed by the file's content (name, size and a hash of its first and last MiB), not just its name. The file is made executable only when you choose Run.

Try it without installing the package:

```bash
make launch-test APPIMAGE=/path/to/MyApp.AppImage
```

## Wizard exit codes

The daemon reads the exit code of the wizard process: `0` done, `1` cancelled, `2` error. On `2` a notification is sent.

## Command line

```
app-dir-launcher                    run the daemon
app-dir-launcher --once             scan once and exit
app-dir-launcher --install-service  install and start the user service
app-dir-launcher --test-mode        use <project>/test/home as $HOME
```

`--wizard-install` and `--wizard-uninstall` are used internally by the daemon.
