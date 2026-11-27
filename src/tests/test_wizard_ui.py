"""Tests for wizard UI components applying config defaults."""

import sys
import tempfile
from pathlib import Path

import pytest
from PyQt6.QtWidgets import QApplication

from app_dir_launcher.config import Config
from app_dir_launcher.wizard import InfoPage, UpdatePage


@pytest.fixture(scope='module')
def qapp():
    """Create QApplication instance for all tests in this module."""
    # QApplication can only be created once per process
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    yield app


def test_info_page_applies_keep_appimage_default(qapp):
    """Test that InfoPage applies config.wizard_keep_appimage to keep_cb checkbox."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        # Config with keep_appimage=True
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
wizard_keep_appimage = true
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            info_page = InfoPage(mode='install', config=config)
            assert info_page.keep_cb.isChecked() is True
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_info_page_applies_keep_appimage_false(qapp):
    """Test that InfoPage defaults to unchecked when wizard_keep_appimage=False."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        # Config with keep_appimage=False
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
wizard_keep_appimage = false
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            info_page = InfoPage(mode='install', config=config)
            assert info_page.keep_cb.isChecked() is False
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_info_page_applies_disposition_pool(qapp):
    """Test that InfoPage applies wizard_appimage_disposition='pool' to pool_rb."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
wizard_appimage_disposition = "pool"
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            info_page = InfoPage(mode='install', config=config)
            assert info_page.pool_rb.isChecked() is True
            assert info_page.leave_rb.isChecked() is False
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_info_page_applies_disposition_leave(qapp):
    """Test that InfoPage applies wizard_appimage_disposition='leave' to leave_rb."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
wizard_appimage_disposition = "leave"
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            info_page = InfoPage(mode='install', config=config)
            assert info_page.leave_rb.isChecked() is True
            assert info_page.pool_rb.isChecked() is False
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_info_page_without_config_uses_defaults(qapp):
    """Test that InfoPage without config parameter uses hardcoded defaults."""
    info_page = InfoPage(mode='install', config=None)
    assert info_page.keep_cb.isChecked() is False
    assert info_page.pool_rb.isChecked() is True
    assert info_page.leave_rb.isChecked() is False


def test_update_page_applies_old_version_remove(qapp):
    """Test that UpdatePage applies wizard_old_version_action='remove' to remove_cb."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
wizard_old_version_action = "remove"
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            update_page = UpdatePage('TestApp', '1.0.0', config)
            assert update_page.remove_cb.isChecked() is True
            assert update_page.keep_cb.isChecked() is False
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_update_page_applies_old_version_keep(qapp):
    """Test that UpdatePage applies wizard_old_version_action='keep' to keep_cb."""
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp) / 'home'
        home.mkdir()
        config_dir = home / '.config' / 'applications-directory-launcher'
        config_dir.mkdir(parents=True)
        (config_dir / 'config.toml').write_text("""
watch_dir = "~/Applications"
wizard_old_version_action = "keep"
""")
        import os

        old_home = os.environ.get('HOME')
        os.environ['HOME'] = str(home)
        try:
            config = Config.load()
            update_page = UpdatePage('TestApp', '1.0.0', config)
            assert update_page.keep_cb.isChecked() is True
            assert update_page.remove_cb.isChecked() is False
        finally:
            if old_home:
                os.environ['HOME'] = old_home
            else:
                del os.environ['HOME']


def test_update_page_without_config_uses_defaults(qapp):
    """Test that UpdatePage without config parameter uses hardcoded defaults."""
    update_page = UpdatePage('TestApp', '1.0.0', config=None)
    # Default is to remove old version
    assert update_page.remove_cb.isChecked() is True
    assert update_page.keep_cb.isChecked() is False
