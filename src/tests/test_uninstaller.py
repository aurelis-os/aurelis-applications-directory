"""Tests for AppImage uninstaller."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.operations import UninstallOperations
from app_dir_launcher.uninstaller import AppImageUninstaller


@pytest.fixture
def mock_config(tmp_path: Path) -> Config:
    config = Config(
        watch_dir=tmp_path / 'Applications',
        install_dir=tmp_path / '.local' / 'share' / 'appimages',
        desktop_dir=tmp_path / '.local' / 'share' / 'applications',
        poll_interval=30,
        debounce_seconds=2,
        ignore_patterns=[],
    )
    config.ensure_dirs()
    return config


@pytest.fixture
def installed_app(mock_config: Config) -> Path:
    app_dir = mock_config.install_dir / 'TestApp-1.0.0'
    app_dir.mkdir(parents=True)
    (app_dir / 'TestApp-1.0.0.desktop').write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Version=1.0.0
Exec=/path/to/AppRun
Icon=/path/to/icon.png
""")
    (app_dir / 'AppRun').write_text('#!/bin/sh\n')
    (app_dir / 'AppRun').chmod(0o755)

    apps_link = mock_config.desktop_dir / 'TestApp-1.0.0.desktop'
    apps_link.symlink_to(app_dir / 'TestApp-1.0.0.desktop')

    apps_name_link = mock_config.watch_dir / 'TestApp.desktop'
    apps_name_link.symlink_to(app_dir / 'TestApp-1.0.0.desktop')

    manifest_path = mock_config.install_dir / 'TestApp-1.0.0.manifest'
    manifest = {
        'name': 'TestApp',
        'version': '1.0.0',
        'desktop_name': 'TestApp-1.0.0.desktop',
        'entries': [
            {'path': str(app_dir), 'type': 'directory', 'size': 100},
            {'path': str(app_dir / 'TestApp-1.0.0.desktop'), 'type': 'file', 'size': 200},
            {'path': str(apps_link), 'type': 'symlink', 'size': 0},
            {'path': str(apps_name_link), 'type': 'symlink', 'size': 0},
            {'path': str(manifest_path), 'type': 'file', 'size': 500},
        ],
    }
    manifest_path.write_text(json.dumps(manifest))

    return app_dir


async def test_uninstall_from_manifest(mock_config: Config, installed_app: Path):
    uninstaller = AppImageUninstaller(mock_config)

    desktop_path = mock_config.watch_dir / 'TestApp.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Version=1.0.0
Exec=/path/to/AppRun
Icon=/path/to/icon.png
""")

    with patch('app_dir_launcher.uninstaller.notify') as mock_notify:
        result = await uninstaller.uninstall(desktop_path)
        assert result is True
        assert not installed_app.exists()
        assert not (mock_config.install_dir / 'TestApp-1.0.0.manifest').exists()
        mock_notify.assert_called()


async def test_uninstall_missing_manual_cleanup(mock_config: Config):
    uninstaller = AppImageUninstaller(mock_config)

    desktop_path = mock_config.watch_dir / 'TestApp.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Version=1.0.0
Exec=/path/to/AppRun
Icon=/path/to/icon.png
""")

    with patch('app_dir_launcher.uninstaller.notify') as mock_notify:
        result = await uninstaller.uninstall(desktop_path)
        assert result is True
        mock_notify.assert_called()


async def test_uninstall_nonexistent_desktop(mock_config: Config):
    uninstaller = AppImageUninstaller(mock_config)

    desktop_path = mock_config.watch_dir / 'NonExistent.desktop'

    result = await uninstaller.uninstall(desktop_path)
    assert result is False


async def test_manifest_path_outside_roots_is_not_removed(mock_config: Config):
    uninstaller = AppImageUninstaller(mock_config)

    victim = mock_config.install_dir.parent / 'victim.txt'
    victim.write_text('do not delete')

    evil_dir = mock_config.install_dir / 'Evil-1.0'
    evil_dir.mkdir(parents=True)
    (evil_dir / 'Evil-1.0.desktop').write_text("""[Desktop Entry]
Type=Application
Name=Evil
Version=1.0
Exec=/path/to/AppRun
Icon=/path/to/icon.png
""")

    manifest_path = mock_config.install_dir / 'Evil-1.0.manifest'
    manifest = {
        'name': 'Evil',
        'version': '1.0',
        'desktop_name': 'Evil-1.0.desktop',
        'entries': [
            {'path': str(victim), 'type': 'file', 'size': 0},
        ],
    }
    manifest_path.write_text(json.dumps(manifest))

    desktop_path = mock_config.watch_dir / 'Evil-1.0.desktop'
    desktop_path.symlink_to(evil_dir / 'Evil-1.0.desktop')

    with patch('app_dir_launcher.uninstaller.notify'):
        result = await uninstaller.uninstall(desktop_path)
        assert result is True

    assert victim.exists()


async def test_manual_uninstall_does_not_touch_other_apps(mock_config: Config):
    uninstaller = AppImageUninstaller(mock_config)

    other_dir = mock_config.install_dir / 'Foo-Bar-2.0'
    other_dir.mkdir()
    (other_dir / 'data').write_text('keep me')
    pending = mock_config.watch_dir / 'Foo-2.0.AppImage'
    pending.write_text('pending download')
    sibling = mock_config.watch_dir / 'Foo Studio'
    sibling.write_text('other app launcher')

    desktop_path = mock_config.watch_dir / 'Foo.desktop'
    desktop_path.write_text('[Desktop Entry]\nType=Application\nName=Foo\nX-AppImage-Version=1.0\n')

    with patch('app_dir_launcher.uninstaller.notify'):
        assert await uninstaller.uninstall(desktop_path) is True

    assert (other_dir / 'data').exists()
    assert pending.exists()
    assert sibling.exists()
    assert not desktop_path.exists()


def _write_manifest(config, ident, name, version, link_name):
    link = config.watch_dir / link_name
    manifest = {
        'id': ident,
        'name': name,
        'version': version,
        'desktop_name': f'{ident}.desktop',
        'entries': [{'path': str(link), 'type': 'symlink', 'size': 0}],
    }
    (config.install_dir / f'{ident}.manifest').write_text(json.dumps(manifest))
    return manifest


def test_find_manifest_by_link_name_distinguishes_versions(mock_config: Config):
    _write_manifest(mock_config, 'Foo-1.0', 'Foo', '1.0', 'Foo v1.0')
    _write_manifest(mock_config, 'Foo-2.0', 'Foo', '2.0', 'Foo')
    ops = UninstallOperations(mock_config)
    assert ops.find_manifest_by_link_name('Foo v1.0')['version'] == '1.0'
    assert ops.find_manifest_by_link_name('Foo')['version'] == '2.0'
    assert ops.find_manifest_by_link_name('Nope') is None
    assert ops._find_manifest('Foo') is None  # ambiguous name is refused


def test_find_manifest_for_desktop(mock_config: Config):
    _write_manifest(mock_config, 'Foo-1.0', 'Foo', '1.0', 'Foo')
    ops = UninstallOperations(mock_config)
    desktop = mock_config.install_dir / 'Foo-1.0' / 'Foo-1.0.desktop'
    assert ops.find_manifest_for_desktop(desktop)['id'] == 'Foo-1.0'
    assert ops.find_manifest_for_desktop(mock_config.watch_dir / 'x.desktop') is None
