"""Pytest configuration and fixtures."""

import os
from pathlib import Path

import pytest


@pytest.fixture
def tmp_home(tmp_path: Path) -> Path:
    """Create a temporary home directory with required structure."""
    home = tmp_path / 'home'
    home.mkdir()

    applications = home / 'Applications'
    applications.mkdir()

    local_share = home / '.local' / 'share'
    local_share.mkdir(parents=True)

    applications_dir = local_share / 'applications'
    applications_dir.mkdir()

    appimages_dir = local_share / 'appimages'
    appimages_dir.mkdir()

    config_dir = home / '.config' / 'applications-directory-launcher'
    config_dir.mkdir(parents=True)

    state_dir = home / '.local' / 'state' / 'applications-directory-launcher'
    state_dir.mkdir(parents=True)

    old_home = os.environ.get('HOME')
    os.environ['HOME'] = str(home)

    yield home

    if old_home:
        os.environ['HOME'] = old_home
    else:
        del os.environ['HOME']


@pytest.fixture
def sample_desktop_content() -> str:
    return """[Desktop Entry]
Type=Application
Name=TestApp
Version=1.0.0
Exec=AppRun
Icon=testapp
Comment=A test application
"""


@pytest.fixture
def sample_appimage_structure(tmp_path: Path) -> Path:
    """Create a mock AppImage extraction structure."""
    appdir = tmp_path / 'squashfs-root'
    appdir.mkdir()

    (appdir / 'AppRun').write_text('#!/bin/sh\nexec ./testapp\n')
    (appdir / 'AppRun').chmod(0o755)

    (appdir / 'testapp').write_text("#!/bin/sh\necho 'running'\n")
    (appdir / 'testapp').chmod(0o755)

    desktop = appdir / 'testapp.desktop'
    desktop.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Version=1.0.0
Exec=AppRun
Icon=testapp
Comment=A test application
""")

    icons_dir = appdir / '.DirIcon'
    icons_dir.write_text('fake icon')

    return appdir
