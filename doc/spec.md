# Applications Directory Launcher for Aurelis OS

This is the ~/Applications folder handler for Aurelis OS.

## The Applications Directory Observer

This utility observes ~/Applications directory. It has strong single instance protection. It will install system-wide systemd service running on any user login.

1. If an appimage file is arrived and completed(in case of download) , and the file name is not included in `~/.local/share/applications-directory-launcher/.ignore-files` call Appimage Installer utility.
2. If a .desktop file is removed (in case of move or delete), and the file name is not included in `~/.local/share/applications-directory-launcher/.ignore-files` call Appimage Uninstaller utility
3. Make the working directories if not exist (`~/Applications`,`~/.local/share/applications` etc)

(More actions will be added for flatpaks in the future)

### The Appimage Installer

This utility handles installation.

1. Extract appimage in `~/.local/share/appimages`
2. Some appimages extract in `AppDir` and then make a `squashfs-root` link to `AppDir`. In this case delete link and rename the `AppDir` to `squashfs-root`.
3. Find the `*.desktop` file
4. get the application `NAME` from `.desktop` file value of `Name=`
5. get the `VERSION` from `.desktop` file value of `X-AppImage-Version=`
6. on missing version field add a `X-AppImage-Version=<APPIMAGE_FILE_CREATION_DATE>` like 2026-03-21 and use this as `VERSION`
7. rename the desktop file to `NAME-VERSION.desktop`
8. Rename the `squashfs-root` to `NAME-VERSION`.
9. Update `Exec=` and `Icon=` to the real full file paths
10. Link desktop file to `~/.local/share/applications`
11. Link desktop file to `~/Applications` named as `NAME`. If already exist name as `NAME - VERSION`
12. remove appimage file
13. make a `~/.local/share/appimages/NAME-VERSION.manifest` to include all the files, links and folders for the uninstaller.
14. Notify that `NAME VERSION` is installed and action button to launch the .desktop

### The Appimage Uninstaller

1. Get the `NAME` from the file
2. Find the `VESRION` from the desktop file.
3. Read the `NAME*.manifest`entries and remove all the files.
4. Notify that the `NAME VERSION` is uninstalled.

### Tests

1. uses projects `test/home` instead of $HOME
2. uses the appimage file in `test/appimages-to-test/

### Make file

1. `make test`
2. `make lint`
3. `make format`
4. `make run`: to run in test mode (using `test/home`)

### Project structure

Standard project structure (sources in `src`)

### Documentation

- Include detailed documentation inline and `doc/`
- Include Read.me
- License GPLv3 or later
