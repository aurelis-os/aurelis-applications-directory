"""PyQt6 Wizard UI for AppImage install/uninstall."""

import logging
import sys
import tempfile
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QMovie, QPalette, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .config import Config
from .desktop import DesktopFile
from .extract import ExtractError, extract_appimage
from .operations import InstallOperations, UninstallOperations
from .utils import (
    find_desktop_file,
    get_appimage_version_from_filename,
    get_file_mtime_iso,
    sanitize_name,
    sanitize_version,
)

logger = logging.getLogger(__name__)

SPINNER_PATH = '/usr/share/icons/aurelis-spinner.svg'
CHECK_ICON = '✓'
PENDING_ICON = '○'


def _format_size(nbytes: int) -> str:
    for unit in ('B', 'KB', 'MB', 'GB'):
        if nbytes < 1024:
            return f'{nbytes:.0f} {unit}'
        nbytes //= 1024
    return f'{nbytes:.0f} TB'


def _find_existing_installation(config: Config, name: str) -> dict | None:
    """Return the manifest of an installed app with the same name (the first, if several)."""
    found = UninstallOperations(config).find_manifests_by_name(name)
    return found[0] if found else None


def _dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob('*') if f.is_file())


def _palette_color(role: QPalette.ColorRole) -> str:
    """Return the current application palette color as a hex string."""
    app = QApplication.instance()
    if app:
        return app.palette().color(role).name()
    return '#000000'


def _is_dark_theme() -> bool:
    """Check if the system theme is dark."""
    app = QApplication.instance()
    if app:
        style_hints = app.styleHints()
        if style_hints:
            return style_hints.colorScheme() == Qt.ColorScheme.Dark
    return False


# ---------------------------------------------------------------------------
# Icon extraction worker
# ---------------------------------------------------------------------------


def _find_icon(extract_dir: Path, icon_hint: str | None) -> Path | None:
    if icon_hint:
        for ext in ('.png', '.svg', '.xpm', '.ico'):
            for found in extract_dir.rglob(f'{icon_hint}{ext}'):
                return found
        for found in extract_dir.rglob(icon_hint):
            if found.is_file():
                return found
    for ext in ('.png', '.svg', '.xpm', '.ico'):
        icons = list(extract_dir.rglob(f'*{ext}'))
        if icons:
            return max(icons, key=lambda p: p.stat().st_size)
    return None


# ---------------------------------------------------------------------------
# Spinner label (animated SVG or unicode fallback)
# ---------------------------------------------------------------------------


class SpinnerLabel(QLabel):
    """Shows an animated spinner SVG, or a rotating unicode char as fallback."""

    def __init__(self, size: int = 20, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._movie: QMovie | None = None
        self._angle = 0
        self._timer: QTimer | None = None

        spinner = Path(SPINNER_PATH)
        if spinner.exists():
            self._movie = QMovie(str(spinner))
            self._movie.setScaledSize(QSize(size, size))
            self.setMovie(self._movie)
            self._movie.start()
        else:
            self._chars = ['◐', '◓', '◑', '◒']
            self._idx = 0
            self._timer = QTimer(self)
            self._timer.timeout.connect(self._tick)
            self._timer.start(150)
            self.setText(self._chars[0])

    def _tick(self):
        self._idx = (self._idx + 1) % len(self._chars)
        self.setText(self._chars[self._idx])

    def stop(self):
        if self._movie:
            self._movie.stop()
        if self._timer:
            self._timer.stop()


# ---------------------------------------------------------------------------
# Two-panel base layout
# ---------------------------------------------------------------------------


class TwoPanel(QWidget):
    """Left dark icon panel (30%) + right content panel (70%)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left panel
        self.left_panel = QWidget()
        self.left_panel.setObjectName('leftPanel')
        left_layout = QVBoxLayout(self.left_panel)
        left_layout.setContentsMargins(16, 20, 16, 20)
        left_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(64, 64)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_layout.addWidget(self.icon_label)

        # Right panel
        self.right_panel = QWidget()
        right_layout = QVBoxLayout(self.right_panel)
        right_layout.setContentsMargins(20, 20, 20, 20)
        right_layout.setSpacing(6)
        self.right_layout = right_layout

        root.addWidget(self.left_panel, 30)
        root.addWidget(self.right_panel, 70)

    def set_icon(self, path: Path):
        px = QPixmap(str(path))
        if not px.isNull():
            px = px.scaled(
                64,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self.icon_label.setPixmap(px)


# ---------------------------------------------------------------------------
# Update page (page 0, shown before info page when app already installed)
# ---------------------------------------------------------------------------


class UpdatePage(QWidget):
    proceed_text_changed = pyqtSignal(str)

    def __init__(
        self,
        existing_name: str,
        existing_version: str,
        config: Config | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._existing_name = existing_name
        self._existing_version = existing_version

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        self.panels = TwoPanel()
        vbox.addWidget(self.panels)

        rl = self.panels.right_layout
        rl.addWidget(QLabel(f'Another version of <b>{existing_name}</b> is already installed.'))
        rl.addSpacing(12)

        self.remove_cb = QCheckBox(f'Remove the old version {existing_version}')
        self.keep_cb = QCheckBox('Keep the old version')
        # Load defaults from config if provided
        if config:
            self.remove_cb.setChecked(config.wizard_old_version_action == 'remove')
            self.keep_cb.setChecked(config.wizard_old_version_action == 'keep')
        else:
            self.remove_cb.setChecked(True)
        rl.addWidget(self.remove_cb)
        rl.addWidget(self.keep_cb)
        rl.addStretch()

        self.remove_cb.toggled.connect(self._on_remove_toggled)
        self.keep_cb.toggled.connect(self._on_keep_toggled)

    def _on_remove_toggled(self, checked: bool):
        if checked:
            self.keep_cb.setChecked(False)
            self.proceed_text_changed.emit('Update')

    def _on_keep_toggled(self, checked: bool):
        if checked:
            self.remove_cb.setChecked(False)
            self.proceed_text_changed.emit('Install')
        elif not self.remove_cb.isChecked():
            self.remove_cb.setChecked(True)

    def get_action(self) -> str:
        """Returns 'update' (remove old) or 'keep' (keep old)."""
        return 'keep' if self.keep_cb.isChecked() else 'update'


# ---------------------------------------------------------------------------
# Info page (page 1)
# ---------------------------------------------------------------------------


class InfoPage(QWidget):
    def __init__(self, mode: str = 'install', config: Config | None = None, parent=None):
        """mode: 'install' or 'uninstall'"""
        super().__init__(parent)
        self._mode = mode
        self._info: dict[str, Any] = {}
        self._appimage_path: Path | None = None

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        self.panels = TwoPanel()
        vbox.addWidget(self.panels, 1)

        rl = self.panels.right_layout
        self.name_label = QLabel()
        self.version_label = QLabel()
        self.desc_label = QLabel()
        self.desc_label.setWordWrap(True)
        size_prefix = 'Disk space:' if mode == 'uninstall' else 'Installed size:'
        self.size_label = QLabel(f'{size_prefix} —')

        for lbl in (self.name_label, self.version_label, self.desc_label, self.size_label):
            rl.addWidget(lbl)
        rl.addStretch()

        if mode == 'install':
            self.keep_cb = QCheckBox('Keep AppImage file')
            # Load defaults from config if provided
            if config:
                self.keep_cb.setChecked(config.wizard_keep_appimage)
            else:
                self.keep_cb.setChecked(False)
            rl.addWidget(self.keep_cb)

            self._sub_options = QWidget()
            sub_layout = QVBoxLayout(self._sub_options)
            sub_layout.setContentsMargins(20, 0, 0, 0)
            sub_layout.setSpacing(2)
            self.leave_rb = QCheckBox('Leave it alone')
            self.pool_rb = QCheckBox('Move to Applications/Pool')
            # Load disposition default from config if provided
            if config:
                self.pool_rb.setChecked(config.wizard_appimage_disposition == 'pool')
                self.leave_rb.setChecked(config.wizard_appimage_disposition == 'leave')
            else:
                self.pool_rb.setChecked(True)
            sub_layout.addWidget(self.leave_rb)
            sub_layout.addWidget(self.pool_rb)
            # Show sub-options if keep_cb is checked (from config or default)
            self._sub_options.setVisible(self.keep_cb.isChecked())
            rl.addWidget(self._sub_options)

            self.keep_cb.toggled.connect(self._sub_options.setVisible)
            self.leave_rb.toggled.connect(
                lambda checked: self.pool_rb.setChecked(not checked) if checked else None
            )
            self.pool_rb.toggled.connect(
                lambda checked: self.leave_rb.setChecked(not checked) if checked else None
            )

    def load_appimage(self, appimage_path: Path):
        self._appimage_path = appimage_path

        with tempfile.TemporaryDirectory(prefix='info-extract-') as tmpdir:
            tmp_path = Path(tmpdir)
            try:
                extract_dir = extract_appimage(appimage_path, tmp_path, allow_execute=True)
            except ExtractError as e:
                logger.warning('%s', e)
                self._info = {
                    'name': appimage_path.stem,
                    'version': get_appimage_version_from_filename(appimage_path)
                    or get_file_mtime_iso(appimage_path).split('T')[0],
                    'generic_name': '',
                    'comment': 'Details unavailable: install squashfs-tools to preview '
                    'without running the file.',
                    'icon_hint': None,
                    'size_bytes': appimage_path.stat().st_size,
                }
                self._update_labels()
                return

            appdir_link = extract_dir / 'AppDir'
            if appdir_link.is_symlink() and appdir_link.resolve().name == 'squashfs-root':
                appdir_link.unlink()

            desktop_file = find_desktop_file(extract_dir)
            icon_hint = None
            if desktop_file:
                d = DesktopFile.parse(desktop_file)
                icon_hint = d.get_icon()
                version = (
                    d.get_version()
                    or get_appimage_version_from_filename(appimage_path)
                    or get_file_mtime_iso(appimage_path).split('T')[0]
                )
                self._info = {
                    'name': d.get_name() or appimage_path.stem,
                    'version': version,
                    'generic_name': d._get('GenericName') or '',
                    'comment': d._get('Comment') or '',
                    'icon_hint': icon_hint,
                }
            else:
                self._info = {
                    'name': appimage_path.stem,
                    'version': '',
                    'generic_name': '',
                    'comment': '',
                    'icon_hint': None,
                }

            self._info['size_bytes'] = _dir_size(extract_dir)
            self._update_labels()

            # Find and load icon while the temp dir is still alive
            icon_path = _find_icon(extract_dir, icon_hint)
            if icon_path:
                self.panels.set_icon(icon_path)

    def load_desktop(self, desktop_path: Path):
        d = DesktopFile.parse(desktop_path)
        self._info = {
            'name': d.get_name() or desktop_path.stem,
            'version': d.get_version() or '',
            'generic_name': d._get('GenericName') or '',
            'comment': d._get('Comment') or '',
            'icon_hint': d.get_icon(),
        }
        # Compute disk size from the manifest belonging to THIS launcher
        config = Config.load()
        size_bytes = 0
        manifest = UninstallOperations(config).find_manifest_for_desktop(desktop_path)
        if manifest:
            for entry in manifest.get('entries', []):
                p = Path(entry['path'])
                if p.is_dir() and not p.is_symlink():
                    size_bytes += _dir_size(p)
        self._info['size_bytes'] = size_bytes
        self._update_labels()

        icon_hint = self._info.get('icon_hint')
        if icon_hint:
            # Icon may already be an absolute path (as written by installer)
            hint_path = Path(icon_hint)
            if hint_path.is_absolute() and hint_path.exists():
                self.panels.set_icon(hint_path)
            else:
                for ext in ('.png', '.svg', '.xpm', '.ico'):
                    candidate = config.install_dir / f'{icon_hint}{ext}'
                    if candidate.exists():
                        self.panels.set_icon(candidate)
                        break

    def _update_labels(self):
        name = self._info.get('name', '')
        version = self._info.get('version', '')
        generic = self._info.get('generic_name', '')
        comment = self._info.get('comment', '')
        size_bytes = self._info.get('size_bytes', 0)

        self.name_label.setText(f'Application: <b>{name}</b>')
        self.version_label.setText(f'Version: {version}' if version else 'Version: Unknown')

        if generic and comment:
            self.desc_label.setText(f'{generic} — {comment}')
        elif generic or comment:
            self.desc_label.setText(generic or comment)
        else:
            self.desc_label.setText('')

        prefix = 'Disk space:' if self._mode == 'uninstall' else 'Installed size:'
        self.size_label.setText(
            f'{prefix} {_format_size(size_bytes)}' if size_bytes else f'{prefix} —'
        )

    def get_appimage_disposition(self) -> str:
        """Returns 'delete', 'leave', or 'pool'."""
        if self._mode != 'install' or not self.keep_cb.isChecked():
            return 'delete'
        return 'pool' if self.pool_rb.isChecked() else 'leave'

    def get_info(self) -> dict[str, Any]:
        return self._info


# ---------------------------------------------------------------------------
# Progress step row
# ---------------------------------------------------------------------------


class StepRow(QWidget):
    """A single progress row: [spinner/check] [label ........] [status icon]"""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._done = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        row.setSpacing(8)

        self.spinner = SpinnerLabel(18)
        self.spinner.hide()
        row.addWidget(self.spinner)

        self.pending_dot = QLabel(PENDING_ICON)
        self.pending_dot.setFixedWidth(18)
        self.pending_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.pending_dot)

        self.text_label = QLabel(text)
        self.text_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(self.text_label)

        self.check_label = QLabel()
        self.check_label.setFixedWidth(24)
        self.check_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.check_label)

    def set_active(self):
        self.pending_dot.hide()
        self.spinner.show()
        self.check_label.setText('')

    def set_done(self):
        self._done = True
        self.spinner.stop()
        self.spinner.hide()
        self.pending_dot.hide()
        self.check_label.setText(CHECK_ICON)
        self.check_label.setStyleSheet('color: #2ecc71; font-weight: bold;')


# ---------------------------------------------------------------------------
# Progress page (page 2)
# ---------------------------------------------------------------------------


class ProgressPage(QWidget):
    def __init__(self, steps: list[str], parent=None):
        super().__init__(parent)
        self.step_rows: list[StepRow] = []

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)

        self.panels = TwoPanel()
        vbox.addWidget(self.panels, 1)

        rl = self.panels.right_layout
        for text in steps:
            row = StepRow(text)
            self.step_rows.append(row)
            rl.addWidget(row)
        rl.addStretch()

    def set_icon(self, path: Path):
        self.panels.set_icon(path)

    def start_step(self, index: int):
        if 0 <= index < len(self.step_rows):
            self.step_rows[index].set_active()

    def complete_step(self, index: int):
        if 0 <= index < len(self.step_rows):
            self.step_rows[index].set_done()

    def complete_all(self):
        for row in self.step_rows:
            row.set_done()


# ---------------------------------------------------------------------------
# Base wizard shell
# ---------------------------------------------------------------------------


class BaseWizard(QWidget):
    def __init__(self, title: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Application Wizard')
        self.setMinimumSize(560, 340)
        self.resize(600, 360)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Title bar
        title_bar = QWidget()
        title_bar.setObjectName('titleBar')
        tb_layout = QHBoxLayout(title_bar)
        tb_layout.setContentsMargins(16, 10, 16, 10)
        self.title_label = QLabel(title)
        self.title_label.setObjectName('titleLabel')
        tb_layout.addWidget(self.title_label)
        root.addWidget(title_bar)

        # Separator
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setObjectName('separator')
        root.addWidget(sep)

        # Page stack
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        # Separator
        sep2 = QFrame()
        sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setObjectName('separator')
        root.addWidget(sep2)

        # Button bar
        btn_bar = QWidget()
        btn_bar.setObjectName('buttonBar')
        self._btn_layout = QHBoxLayout(btn_bar)
        self._btn_layout.setContentsMargins(12, 8, 12, 8)
        self._btn_layout.addStretch()
        root.addWidget(btn_bar)

        self._apply_style()
        self._connect_theme_change()

    def _apply_style(self):
        dark = _palette_color(QPalette.ColorRole.Dark)
        mid = _palette_color(QPalette.ColorRole.Mid)
        window = _palette_color(QPalette.ColorRole.Window)
        window_text = _palette_color(QPalette.ColorRole.WindowText)
        _palette_color(QPalette.ColorRole.Base)
        text = _palette_color(QPalette.ColorRole.Text)
        button = _palette_color(QPalette.ColorRole.Button)
        button_text = _palette_color(QPalette.ColorRole.ButtonText)

        is_dark = _is_dark_theme()
        left_bg = QColor(dark).darker(115 if is_dark else 105).name()
        separator_color = QColor(mid).lighter(130 if is_dark else 110).name()

        self.setStyleSheet(f"""
            #titleLabel {{ font-size: 15px; font-weight: bold; color: {window_text}; }}
            #titleBar {{ background: {window}; }}
            #buttonBar {{ background: {window}; }}
            #leftPanel {{
                background: {left_bg};
                border-right: 1px solid {separator_color};
            }}
            #separator {{
                background: {separator_color};
                max-height: 1px;
            }}
            QLabel {{ color: {text}; }}
            QPushButton {{
                background: {button};
                color: {button_text};
                border: 1px solid {mid};
                border-radius: 4px;
                padding: 6px 16px;
                min-height: 24px;
            }}
            QPushButton:hover {{ background: {QColor(button).lighter(110 if is_dark else 105).name()}; }}
            QPushButton:pressed {{ background: {QColor(button).darker(110 if is_dark else 105).name()}; }}
            QPushButton:default {{ border: 2px solid {QColor(mid).lighter(120).name()}; }}
            QWidget {{ background: {window}; color: {window_text}; }}
        """)

    def _connect_theme_change(self):
        app = QApplication.instance()
        if app:
            style_hints = app.styleHints()
            if style_hints:
                style_hints.colorSchemeChanged.connect(self._on_theme_changed)

    def _on_theme_changed(self, scheme: Qt.ColorScheme):
        self._apply_style()

    def add_page(self, page: QWidget):
        self.stack.addWidget(page)

    def set_page(self, index: int):
        self.stack.setCurrentIndex(index)

    def set_buttons(self, buttons: list[QPushButton]):
        while self._btn_layout.count():
            item = self._btn_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._btn_layout.addStretch()
        for btn in buttons:
            btn.setMinimumWidth(90)
            self._btn_layout.addWidget(btn)


# ---------------------------------------------------------------------------
# Install wizard
# ---------------------------------------------------------------------------


class InstallWizard(BaseWizard):
    def __init__(self, appimage_path: Path, config: Config, parent=None):
        super().__init__('AppImage Installation')
        self.appimage_path = appimage_path
        self.config = config
        self.operations = InstallOperations(config)
        self._info: dict[str, Any] = {}
        self._install_thread: QThread | None = None
        self._existing_manifest: dict | None = None
        self._update_page: UpdatePage | None = None
        self._existing_action: str | None = None
        self._locked_names: list[str] = []

        self.info_page = InfoPage(mode='install', config=config)
        self.info_page.load_appimage(appimage_path)

        # Check for existing installation after loading info
        info = self.info_page.get_info()
        existing = _find_existing_installation(config, info.get('name', ''))

        if existing and existing.get('version') == info.get('version'):
            # Same version already installed — show already-installed dialog
            from PyQt6.QtWidgets import QMessageBox

            QMessageBox.information(
                None,
                'Already Installed',
                f'{info.get("name")} {info.get("version")} is already installed.',
            )
            sys.exit(0)

        self.progress_page = ProgressPage(
            ['Extract', 'Add launcher', 'Add application icon', 'Test']
        )

        cancel_btn = QPushButton('Cancel')
        cancel_btn.clicked.connect(lambda: sys.exit(1))
        self._proceed_btn = QPushButton('Install')
        self._proceed_btn.setDefault(True)

        if existing:
            self._existing_manifest = existing
            self._update_page = UpdatePage(existing['name'], existing['version'], config)
            self._update_page.proceed_text_changed.connect(self._proceed_btn.setText)
            self._update_page.proceed_text_changed.emit('Update')  # default
            self._proceed_btn.setText('Update')
            self._proceed_btn.clicked.connect(self._on_update_proceed)
            self.add_page(self._update_page)  # index 0
            self.add_page(self.info_page)  # index 1
            self.add_page(self.progress_page)  # index 2
            # Copy icon to update page once info_page has it
            icon_px = self.info_page.panels.icon_label.pixmap()
            if icon_px and not icon_px.isNull():
                self._update_page.panels.icon_label.setPixmap(icon_px)
        else:
            self._proceed_btn.clicked.connect(self._on_install)
            self.add_page(self.info_page)  # index 0
            self.add_page(self.progress_page)  # index 1

        self.set_buttons([cancel_btn, self._proceed_btn])

    def _on_update_proceed(self):
        # Nothing is changed on disk here. The old version is replaced or kept by the install.
        self._existing_action = 'replace' if self._update_page.get_action() == 'update' else 'keep'
        self.set_page(self.stack.currentIndex() + 1)
        self._proceed_btn.setText('Install')
        self._proceed_btn.clicked.disconnect()
        self._proceed_btn.clicked.connect(self._on_install)

    def _on_install(self):
        # Save user preferences to config before starting install
        try:
            self.config.wizard_keep_appimage = self.info_page.keep_cb.isChecked()
            if self.info_page.pool_rb.isChecked():
                self.config.wizard_appimage_disposition = 'pool'
            else:
                self.config.wizard_appimage_disposition = 'leave'
            # Save old version action if UpdatePage was shown (update scenario)
            if self._update_page:
                self.config.wizard_old_version_action = (
                    'remove' if self._existing_action == 'replace' else 'keep'
                )
            self.config.save()
        except Exception as e:
            # Log but don't block install on save failure
            logger.warning('Failed to save config preferences: %s', e)

        self._info = self.info_page.get_info()
        self._disposition = self.info_page.get_appimage_disposition()
        self.title_label.setText(f'Installing {self._info.get("name", "")}')
        # Pass icon to progress page
        icon_px = self.info_page.panels.icon_label.pixmap()
        if icon_px and not icon_px.isNull():
            self.progress_page.panels.icon_label.setPixmap(icon_px)
        # Progress page is always the last page
        self.set_page(self.stack.count() - 1)

        busy_btn = QPushButton('Working…')
        busy_btn.setEnabled(False)
        self.set_buttons([busy_btn])
        self._lock_existing_links()
        self._start_install()

    def _start_install(self):
        self._install_thread = QThread()
        self._worker = InstallWorker(
            self.operations,
            self.appimage_path,
            self._disposition,
            self._existing_manifest,
            self._existing_action,
        )
        self._worker.moveToThread(self._install_thread)
        self._install_thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_done)
        self._worker.finished.connect(self._install_thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._install_thread.finished.connect(self._install_thread.deleteLater)
        self._install_thread.start()

    _STEP_MAP = {'Extract': 0, 'Add launcher': 1, 'Add application icon': 2, 'Test': 3}

    def _on_progress(self, step: str, progress: float):
        idx = self._STEP_MAP.get(step)
        if idx is None:
            return
        if progress == 0.0:
            self.progress_page.start_step(idx)
        elif progress >= 1.0:
            self.progress_page.complete_step(idx)

    def _on_done(self, success: bool, _info: dict):
        self.progress_page.complete_all()
        close_btn = QPushButton('Close')
        close_btn.setDefault(True)
        close_btn.clicked.connect(lambda: self._exit_wizard(success))
        self.set_buttons([close_btn])

    def _lock_existing_links(self):
        """Tell the daemon to ignore removals of this app's links while we change them."""
        manifest = self._existing_manifest
        if not manifest:
            return
        from . import update_lock

        names = [
            Path(e['path']).name
            for e in manifest.get('entries', [])
            if e.get('type') == 'symlink' and Path(e['path']).parent == self.config.watch_dir
        ]
        names.append(
            f'{sanitize_name(manifest.get("name", ""))} '
            f'v{sanitize_version(str(manifest.get("version", "")))}'
        )
        self._locked_names = names
        for name in names:
            update_lock.lock(name)

    def _release_update_lock(self):
        from . import update_lock

        # Once install completes successfully, release all locks.
        # The lock is only needed during the rename operation to prevent the daemon
        # from seeing the intermediate deletion event. After install, both the
        # versioned-name lock (for the renamed old link) and the plain-name lock
        # (now assigned to the new link) must be released so the daemon can respond
        # to future deletions.
        for name in self._locked_names:
            update_lock.unlock(name)
        self._locked_names = []

    def _exit_wizard(self, success: bool):
        """Release update lock and exit the wizard."""
        self._release_update_lock()
        sys.exit(0 if success else 2)


# ---------------------------------------------------------------------------
# Uninstall wizard
# ---------------------------------------------------------------------------


class UninstallWizard(BaseWizard):
    def __init__(
        self, desktop_path: Path, config: Config, original_symlink: Path | None = None, parent=None
    ):
        super().__init__('AppImage Uninstall')
        self.desktop_path = desktop_path
        self.config = config
        self.operations = UninstallOperations(config)
        self._info: dict[str, Any] = {}
        self._uninstall_thread: QThread | None = None

        self.info_page = InfoPage(mode='uninstall')
        self.info_page.load_desktop(desktop_path)

        self.progress_page = ProgressPage(['Cleaning up'])

        self.add_page(self.info_page)
        self.add_page(self.progress_page)

        cancel_btn = QPushButton('Cancel')
        cancel_btn.clicked.connect(lambda: sys.exit(1))
        uninstall_btn = QPushButton('Uninstall')
        uninstall_btn.setDefault(True)
        uninstall_btn.clicked.connect(self._on_uninstall)
        self.set_buttons([cancel_btn, uninstall_btn])

    def _on_uninstall(self):
        self._info = self.info_page.get_info()
        self.title_label.setText(f'Uninstalling {self._info.get("name", "")}')
        icon_px = self.info_page.panels.icon_label.pixmap()
        if icon_px and not icon_px.isNull():
            self.progress_page.panels.icon_label.setPixmap(icon_px)
        self.set_page(1)

        busy_btn = QPushButton('Working…')
        busy_btn.setEnabled(False)
        self.set_buttons([busy_btn])
        self._start_uninstall()

    def _start_uninstall(self):
        self._uninstall_thread = QThread()
        self._worker = UninstallWorker(self.operations, self.desktop_path)
        self._worker.moveToThread(self._uninstall_thread)
        self._uninstall_thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_done)
        self._worker.finished.connect(self._uninstall_thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._uninstall_thread.finished.connect(self._uninstall_thread.deleteLater)
        self._uninstall_thread.start()

    def _on_progress(self, step: str, progress: float):
        if step == 'Cleaning up':
            if progress == 0.0:
                self.progress_page.start_step(0)
            elif progress >= 1.0:
                self.progress_page.complete_step(0)

    def _on_done(self, success: bool, _info: dict):
        self.progress_page.complete_all()
        close_btn = QPushButton('Close')
        close_btn.setDefault(True)
        close_btn.clicked.connect(lambda: sys.exit(0 if success else 2))
        self.set_buttons([close_btn])


# ---------------------------------------------------------------------------
# Workers
# ---------------------------------------------------------------------------


class InstallWorker(QObject):
    progress = pyqtSignal(str, float)
    finished = pyqtSignal(bool, dict)

    def __init__(
        self,
        operations: InstallOperations,
        appimage_path: Path,
        disposition: str = 'delete',
        existing: dict | None = None,
        existing_action: str | None = None,
    ):
        super().__init__()
        self.operations = operations
        self.appimage_path = appimage_path
        self.disposition = disposition
        self.existing = existing
        self.existing_action = existing_action

    def run(self):
        success, info = self.operations.install(
            self.appimage_path,
            self.progress.emit,
            self.disposition,
            self.existing,
            self.existing_action,
        )
        self.finished.emit(success, info or {})


class UninstallWorker(QObject):
    progress = pyqtSignal(str, float)
    finished = pyqtSignal(bool, dict)

    def __init__(self, operations: UninstallOperations, desktop_path: Path):
        super().__init__()
        self.operations = operations
        self.desktop_path = desktop_path

    def run(self):
        success, info = self.operations.uninstall(self.desktop_path, self.progress.emit)
        self.finished.emit(success, info or {})


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def _make_app() -> QApplication:
    if not QApplication.instance():
        app = QApplication(sys.argv)
        app.setStyle('Fusion')
        return app
    return QApplication.instance()


def run_install_wizard(appimage_path: Path) -> int:
    config = Config.load()
    app = _make_app()
    wizard = InstallWizard(appimage_path, config)
    wizard.show()
    return app.exec()


def run_uninstall_wizard(desktop_path: Path, original_symlink: Path | None = None) -> int:
    config = Config.load()
    app = _make_app()
    wizard = UninstallWizard(desktop_path, config, original_symlink)
    wizard.show()
    return app.exec()
