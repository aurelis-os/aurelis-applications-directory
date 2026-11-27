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


def test_wizard_defaults_absent_in_toml():
    """Test that wizard preferences load with defaults when missing from config.toml."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        # Create config.toml without wizard keys
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
poll_interval = 30
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            assert config.wizard_keep_appimage is False
            assert config.wizard_appimage_disposition == 'pool'
            assert config.wizard_old_version_action == 'remove'
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_wizard_defaults_present_in_toml():
    """Test that wizard preferences are loaded when present in config.toml."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
poll_interval = 30
wizard_keep_appimage = true
wizard_appimage_disposition = "leave"
wizard_old_version_action = "keep"
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            assert config.wizard_keep_appimage is True
            assert config.wizard_appimage_disposition == 'leave'
            assert config.wizard_old_version_action == 'keep'
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_config_save_round_trip():
    """Test that config can be saved and reloaded with all fields preserved."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            # Create a config with custom values
            config = Config.load()
            config.watch_dir = home / 'CustomWatch'
            config.install_dir = home / 'CustomInstall'
            config.desktop_dir = home / 'CustomDesktop'
            config.poll_interval = 60
            config.debounce_seconds = 5
            config.wizard_keep_appimage = True
            config.wizard_appimage_disposition = 'leave'
            config.wizard_old_version_action = 'keep'

            # Save the config
            config.save()

            # Reload and verify all fields
            config2 = Config.load()
            assert config2.watch_dir == home / 'CustomWatch'
            assert config2.install_dir == home / 'CustomInstall'
            assert config2.desktop_dir == home / 'CustomDesktop'
            assert config2.poll_interval == 60
            assert config2.debounce_seconds == 5
            assert config2.wizard_keep_appimage is True
            assert config2.wizard_appimage_disposition == 'leave'
            assert config2.wizard_old_version_action == 'keep'
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_config_save_creates_dirs():
    """Test that save() creates config directory if it doesn't exist."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config_dir = home / '.config' / 'applications-directory-launcher'
            assert not config_dir.exists()

            config = Config.load()
            config.save()

            assert config_dir.exists()
            assert (config_dir / 'config.toml').exists()
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']
