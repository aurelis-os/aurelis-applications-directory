"""Tests for config module."""

import tempfile
from pathlib import Path

from app_dir_launcher.config import Config


def test_config_defaults(tmp_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            assert config.watch_dir == home / 'Applications'
            assert config.install_dir == home / '.local' / 'share' / 'appimages'
            assert config.desktop_dir == home / '.local' / 'share' / 'applications'
            assert config.poll_interval == 30
            assert config.debounce_seconds == 2
            assert config.ignore_patterns == []
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_config_toml_override(tmp_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/CustomApps"
install_dir = "~/CustomInstall"
desktop_dir = "~/CustomDesktop"
poll_interval = 60
debounce_seconds = 5
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            assert config.watch_dir == home / 'CustomApps'
            assert config.install_dir == home / 'CustomInstall'
            assert config.desktop_dir == home / 'CustomDesktop'
            assert config.poll_interval == 60
            assert config.debounce_seconds == 5
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_config_ignore_patterns(tmp_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'ignore').write_text("""
# Comment line
*test*.AppImage
MyApp-*.AppImage
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            assert '*test*.AppImage' in config.ignore_patterns
            assert 'MyApp-*.AppImage' in config.ignore_patterns
            assert len(config.ignore_patterns) == 2
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_should_ignore(tmp_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'ignore').write_text('*test*.AppImage\n')
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            assert config.should_ignore(Path('test.AppImage'))
            assert config.should_ignore(Path('my-test.AppImage'))
            assert not config.should_ignore(Path('MyApp.AppImage'))
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_ensure_dirs(tmp_path: Path):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            config.ensure_dirs()
            assert config.watch_dir.exists()
            assert config.install_dir.exists()
            assert config.desktop_dir.exists()
            assert (home / '.local' / 'state' / 'applications-directory-launcher').exists()
            assert (home / '.config' / 'applications-directory-launcher').exists()
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']
