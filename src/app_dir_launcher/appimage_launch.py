"""AppImage launch wizard — shown when opening an AppImage from Dolphin/KDE."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from .config import Config
from .desktop import DesktopFile
from .utils import atomic_write, find_desktop_file
from .wizard import BaseWizard, InstallWizard, TwoPanel, _find_icon

PREFS_PATH = Path(
    '~/.config/applications-directory-launcher/appimage-launch-prefs.json'
).expanduser()


# ---------------------------------------------------------------------------
# Prefs helpers
# ---------------------------------------------------------------------------


def _load_prefs() -> dict[str, Any]:
    try:
        return json.loads(PREFS_PATH.read_text())
    except Exception:
        return {}


def _save_prefs(prefs: dict[str, Any]) -> None:
    atomic_write(PREFS_PATH, json.dumps(prefs, indent=2))


def _get_entry(prefs: dict, filename: str) -> dict | None:
    return prefs.get(filename)


def _set_run_entry(prefs: dict, filename: str, dont_ask: bool) -> None:
    prefs[filename] = {'action': 'run', 'dont_ask': dont_ask}


def _remove_entry(prefs: dict, filename: str) -> None:
    prefs.pop(filename, None)


def _file_key(path: Path) -> str:
    """Identify an AppImage by name, size and the first/last MiB, not by name alone."""
    size = path.stat().st_size
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        digest.update(f.read(1024 * 1024))
        if size > 2 * 1024 * 1024:
            f.seek(-1024 * 1024, os.SEEK_END)
            digest.update(f.read(1024 * 1024))
    return f'{path.name}:{size}:{digest.hexdigest()[:16]}'


# ---------------------------------------------------------------------------
# Info extraction (no install, just read metadata)
# ---------------------------------------------------------------------------


def _extract_info(appimage_path: Path) -> tuple[dict[str, Any], Path | None]:
    """Return (info_dict, icon_tmp_path). icon_tmp_path lives in a temp dir — caller must keep tmpdir alive."""
    info: dict[str, Any] = {
        'name': appimage_path.stem,
        'version': '',
        'generic_name': '',
        'comment': '',
    }
    icon_path: Path | None = None

    try:
        with tempfile.TemporaryDirectory(prefix='launch-extract-') as tmpdir:
            tmp = Path(tmpdir)
            subprocess.run(
                [str(appimage_path), '--appimage-extract'], cwd=tmp, capture_output=True, check=True
            )
            extract_dir = tmp / 'squashfs-root'
            desktop_file = find_desktop_file(extract_dir)
            if desktop_file:
                d = DesktopFile.parse(desktop_file)
                info.update(
                    {
                        'name': d.get_name() or appimage_path.stem,
                        'version': d.get_version() or '',
                        'generic_name': d._get('GenericName') or '',
                        'comment': d._get('Comment') or '',
                    }
                )
                icon_hint = d.get_icon()
            else:
                icon_hint = None

            found = _find_icon(extract_dir, icon_hint)
            if found:
                # Copy icon out before tmpdir is deleted
                fd, icon_name = tempfile.mkstemp(suffix=found.suffix, prefix='launch-icon-')
                os.close(fd)
                icon_tmp = Path(icon_name)
                shutil.copyfile(found, icon_tmp)
                icon_path = icon_tmp
    except Exception:
        pass

    return info, icon_path


# ---------------------------------------------------------------------------
# Launch wizard (page 1 only)
# ---------------------------------------------------------------------------


class LaunchWizard(BaseWizard):
    def __init__(self, appimage_path: Path, parent=None):
        super().__init__('AppImage Launcher')
        self.appimage_path = appimage_path
        self.filename = _file_key(appimage_path)
        self._prefs = _load_prefs()
        self._icon_tmp: Path | None = None

        # Extract info
        info, icon_path = _extract_info(appimage_path)
        self._icon_tmp = icon_path

        # Build page
        page = QWidget()
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        self._panels = TwoPanel()
        vbox.addWidget(self._panels, 1)

        if icon_path and icon_path.exists():
            px = QPixmap(str(icon_path))
            if not px.isNull():
                px = px.scaled(
                    64,
                    64,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._panels.icon_label.setPixmap(px)

        rl = self._panels.right_layout

        name_lbl = QLabel(f'Application: <b>{info["name"]}</b>')
        rl.addWidget(name_lbl)

        if info['version']:
            rl.addWidget(QLabel(f'Version: {info["version"]}'))

        desc = ' — '.join(filter(None, [info['generic_name'], info['comment']]))
        if desc:
            desc_lbl = QLabel(desc)
            desc_lbl.setWordWrap(True)
            rl.addWidget(desc_lbl)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setObjectName('separator')
        rl.addWidget(sep)

        self._radio_install = QRadioButton('Install application')
        self._radio_run = QRadioButton('Run application')
        self._radio_install.setChecked(True)
        rl.addWidget(self._radio_install)
        rl.addWidget(self._radio_run)

        self._chk_dont_ask = QCheckBox("Don't ask again for this application")
        self._chk_dont_ask.setEnabled(False)
        rl.addWidget(self._chk_dont_ask)
        rl.addStretch()

        self.add_page(page)

        # Buttons
        self._cancel_btn = QPushButton('Cancel')
        self._action_btn = QPushButton('Proceed')
        self._action_btn.setDefault(True)
        self._cancel_btn.clicked.connect(self._on_cancel)
        self._action_btn.clicked.connect(self._on_action)
        self.set_buttons([self._cancel_btn, self._action_btn])

        # Wire radio changes
        self._radio_install.toggled.connect(self._on_radio_changed)
        self._radio_run.toggled.connect(self._on_radio_changed)

        # Apply existing prefs
        entry = _get_entry(self._prefs, self.filename)
        if entry and entry.get('action') == 'run':
            self._radio_run.setChecked(True)
            self._chk_dont_ask.setEnabled(True)
            self._chk_dont_ask.setChecked(bool(entry.get('dont_ask', False)))

    def _on_radio_changed(self):
        if self._radio_install.isChecked():
            self._action_btn.setText('Proceed')
            self._chk_dont_ask.setEnabled(False)
            self._chk_dont_ask.setChecked(False)
        else:
            self._action_btn.setText('Run')
            self._chk_dont_ask.setEnabled(True)

    def _on_cancel(self):
        self._cleanup()
        sys.exit(1)

    def _on_action(self):
        self._cleanup()
        if self._radio_install.isChecked():
            _remove_entry(self._prefs, self.filename)
            _save_prefs(self._prefs)
            config = Config.load()
            self._install_wizard = InstallWizard(self.appimage_path, config)
            self._install_wizard.show()
            self.hide()
        else:
            _set_run_entry(self._prefs, self.filename, self._chk_dont_ask.isChecked())
            _save_prefs(self._prefs)
            mode = self.appimage_path.stat().st_mode
            if not os.access(self.appimage_path, os.X_OK):
                self.appimage_path.chmod(mode | 0o111)  # the user explicitly chose Run
            subprocess.Popen([str(self.appimage_path)])
            sys.exit(0)

    def _cleanup(self):
        if self._icon_tmp and self._icon_tmp.exists():
            self._icon_tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main():
    if len(sys.argv) < 2:
        print('Usage: appimage-launch <appimageFilePath>', file=sys.stderr)
        sys.exit(1)

    appimage_path = Path(sys.argv[1]).resolve()
    if not appimage_path.exists():
        print(f'File not found: {appimage_path}', file=sys.stderr)
        sys.exit(1)

    filename = _file_key(appimage_path)
    prefs = _load_prefs()
    entry = _get_entry(prefs, filename)

    if entry and entry.get('action') == 'run' and entry.get('dont_ask'):
        if not os.access(appimage_path, os.X_OK):
            appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
        subprocess.Popen([str(appimage_path)])
        sys.exit(0)

    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    wizard = LaunchWizard(appimage_path)
    wizard.show()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
