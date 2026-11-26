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

        if config_file.exists():
            with config_file.open('rb') as f:
                data = tomllib.load(f)

            watch_dir = Path(data.get('watch_dir', str(watch_dir))).expanduser()
            install_dir = Path(data.get('install_dir', str(install_dir))).expanduser()
            desktop_dir = Path(data.get('desktop_dir', str(desktop_dir))).expanduser()
            poll_interval = int(data.get('poll_interval', poll_interval))
            debounce_seconds = int(data.get('debounce_seconds', debounce_seconds))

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
        )

    def should_ignore(self, path: Path) -> bool:
        name = path.name
        for pattern in self.ignore_patterns:
            if fnmatch.fnmatch(name, pattern):
                return True
        return False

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
