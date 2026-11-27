"""Configuration loading for app-dir-launcher."""

import fnmatch
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    watch_dir: Path
    install_dir: Path
    desktop_dir: Path
    poll_interval: int
    debounce_seconds: int
    ignore_patterns: list[str] = field(default_factory=list)
    wizard_keep_appimage: bool = False
    wizard_appimage_disposition: str = 'pool'
    wizard_old_version_action: str = 'remove'

    @classmethod
    def load(cls) -> 'Config':
        config_dir = Path.home() / '.config' / 'applications-directory-launcher'
        config_file = config_dir / 'config.toml'
        ignore_file = config_dir / 'ignore'

        watch_dir = Path.home() / 'Applications'
        install_dir = Path.home() / '.local' / 'share' / 'appimages'
        desktop_dir = Path.home() / '.local' / 'share' / 'applications'
        poll_interval = 30
        debounce_seconds = 2
        ignore_patterns = []
        wizard_keep_appimage = False
        wizard_appimage_disposition = 'pool'
        wizard_old_version_action = 'remove'

        if config_file.exists():
            with config_file.open('rb') as f:
                data = tomllib.load(f)

            watch_dir = Path(data.get('watch_dir', str(watch_dir))).expanduser()
            install_dir = Path(data.get('install_dir', str(install_dir))).expanduser()
            desktop_dir = Path(data.get('desktop_dir', str(desktop_dir))).expanduser()
            poll_interval = int(data.get('poll_interval', poll_interval))
            debounce_seconds = int(data.get('debounce_seconds', debounce_seconds))
            wizard_keep_appimage = bool(data.get('wizard_keep_appimage', wizard_keep_appimage))
            wizard_appimage_disposition = str(
                data.get('wizard_appimage_disposition', wizard_appimage_disposition)
            )
            wizard_old_version_action = str(
                data.get('wizard_old_version_action', wizard_old_version_action)
            )

        if ignore_file.exists():
            with ignore_file.open('r') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        ignore_patterns.append(line)

        return cls(
            watch_dir=watch_dir,
            install_dir=install_dir,
            desktop_dir=desktop_dir,
            poll_interval=poll_interval,
            debounce_seconds=debounce_seconds,
            ignore_patterns=ignore_patterns,
            wizard_keep_appimage=wizard_keep_appimage,
            wizard_appimage_disposition=wizard_appimage_disposition,
            wizard_old_version_action=wizard_old_version_action,
        )

    def should_ignore(self, path: Path) -> bool:
        name = path.name
        for pattern in self.ignore_patterns:
            if fnmatch.fnmatch(name, pattern):
                return True
        return False

    def save(self) -> None:
        """Save the current configuration to config.toml."""
        config_dir = Path.home() / '.config' / 'applications-directory-launcher'
        config_file = config_dir / 'config.toml'

        # Create parent directories if needed
        config_dir.mkdir(parents=True, exist_ok=True)

        # Helper to format paths with ~ prefix when inside home
        def format_path(p: Path) -> str:
            try:
                rel = p.relative_to(Path.home())
                return f'~/{rel}'
            except ValueError:
                return str(p)

        # Manually construct TOML content
        lines = [
            '# Configuration for applications-directory-launcher',
            '',
            '# Directory to watch for AppImage files',
            f'watch_dir = "{format_path(self.watch_dir)}"',
            '',
            '# Directory where applications are installed',
            f'install_dir = "{format_path(self.install_dir)}"',
            '',
            '# Directory for the .desktop links (application menu)',
            f'desktop_dir = "{format_path(self.desktop_dir)}"',
            '',
            '# Polling interval in seconds',
            f'poll_interval = {self.poll_interval}',
            '',
            '# Seconds a file\'s size must stay unchanged before it is processed',
            f'debounce_seconds = {self.debounce_seconds}',
            '',
            '# Wizard default: keep the AppImage file after install',
            f'wizard_keep_appimage = {str(self.wizard_keep_appimage).lower()}',
            '',
            '# Wizard default: where to move kept AppImage ("leave" or "pool")',
            f'wizard_appimage_disposition = "{self.wizard_appimage_disposition}"',
            '',
            '# Wizard default: action for old version ("remove" or "keep")',
            f'wizard_old_version_action = "{self.wizard_old_version_action}"',
            '',
        ]

        config_file.write_text('\n'.join(lines))

    def ensure_dirs(self) -> None:
        self.watch_dir.mkdir(parents=True, exist_ok=True)
        self.install_dir.mkdir(parents=True, exist_ok=True)
        self.desktop_dir.mkdir(parents=True, exist_ok=True)
        (Path.home() / '.local' / 'state' / 'applications-directory-launcher').mkdir(
            parents=True, exist_ok=True
        )
        (Path.home() / '.config' / 'applications-directory-launcher').mkdir(
            parents=True, exist_ok=True
        )
