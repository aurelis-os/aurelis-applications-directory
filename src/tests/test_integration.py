"""Integration tests for full install/uninstall cycle."""

import asyncio
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.installer import AppImageInstaller
from app_dir_launcher.uninstaller import AppImageUninstaller


@pytest.fixture
def tmp_home(tmp_path: Path) -> Path:
    home = tmp_path / 'home'
    home.mkdir()
    (home / 'Applications').mkdir()
    (home / '.local' / 'share' / 'applications').mkdir(parents=True)
    (home / '.local' / 'share' / 'appimages').mkdir(parents=True)
    (home / '.config' / 'applications-directory-launcher').mkdir(parents=True)
    (home / '.local' / 'state' / 'applications-directory-launcher').mkdir(parents=True)
    return home


@pytest.fixture
def mock_config(tmp_home: Path) -> Config:
    import os

    old_home = os.environ.get('HOME')
    os.environ['HOME'] = str(tmp_home)
    config = Config.load()
    if old_home:
        os.environ['HOME'] = old_home
    else:
        del os.environ['HOME']
    return config


def create_extracted_structure(target: Path, name: str, version: str):
    """Create the extracted AppImage structure directly in target."""
    target.mkdir(parents=True, exist_ok=True)
    (target / 'AppRun').write_text('#!/bin/sh\nexec ./testapp\n')
    (target / 'AppRun').chmod(0o755)
    desktop_file = target / f'{name.lower()}.desktop'
    desktop_file.write_text(f"""[Desktop Entry]
Type=Application
Name={name}
Version={version}
Exec=AppRun
Icon={name.lower()}
""")


async def test_full_install_uninstall_cycle(mock_config: Config, tmp_home: Path):
    appimage = mock_config.watch_dir / 'TestApp-1.0.0.AppImage'
    appimage.write_text('fake appimage content')
    appimage.chmod(0o755)

    installer = AppImageInstaller(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):
                with patch('app_dir_launcher.installer.notify'):

                    def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                        target = Path(dest_parent) / 'squashfs-root'
                        if target.exists():
                            shutil.rmtree(target)
                        create_extracted_structure(target, 'TestApp', '1.0.0')
                        return target

                    mock_extract.side_effect = extract_side_effect
                    mock_find.side_effect = lambda p: p / 'testapp.desktop'

                    result = await installer.install(appimage)
                    assert result is True

    installed_dir = mock_config.install_dir / 'TestApp-1.0.0'
    assert installed_dir.exists()
    assert (installed_dir / 'TestApp-1.0.0.desktop').exists()
    assert (mock_config.desktop_dir / 'TestApp-1.0.0.desktop').exists()
    assert (mock_config.watch_dir / 'TestApp').exists()
    assert (mock_config.install_dir / 'TestApp-1.0.0.manifest').exists()

    desktop_to_remove = mock_config.watch_dir / 'TestApp'
    uninstaller = AppImageUninstaller(mock_config)

    with patch('app_dir_launcher.uninstaller.notify'):
        result = await uninstaller.uninstall(desktop_to_remove)
        assert result is True

    assert not installed_dir.exists()
    assert not (mock_config.install_dir / 'TestApp-1.0.0.manifest').exists()
    assert not (mock_config.desktop_dir / 'TestApp-1.0.0.desktop').exists()
    assert not (mock_config.watch_dir / 'TestApp').exists()


async def test_concurrent_downloads(mock_config: Config, tmp_home: Path):
    appimage1 = mock_config.watch_dir / 'App1-1.0.0.AppImage'
    appimage1.write_text('fake appimage 1')
    appimage1.chmod(0o755)

    appimage2 = mock_config.watch_dir / 'App2-2.0.0.AppImage'
    appimage2.write_text('fake appimage 2')
    appimage2.chmod(0o755)

    installer = AppImageInstaller(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):
                with patch('app_dir_launcher.installer.notify'):

                    def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                        target = Path(dest_parent) / 'squashfs-root'
                        if target.exists():
                            shutil.rmtree(target)
                        if 'App1' in str(appimage_path):
                            create_extracted_structure(target, 'App1', '1.0.0')
                        else:
                            create_extracted_structure(target, 'App2', '2.0.0')
                        return target

                    mock_extract.side_effect = extract_side_effect

                    def find_side_effect(path):
                        path_str = str(path)
                        if 'App1' in path_str:
                            return path / 'app1.desktop'
                        elif 'App2' in path_str:
                            return path / 'app2.desktop'
                        target = path / 'squashfs-root'
                        if target.exists():
                            if (target / 'app1.desktop').exists():
                                return target / 'app1.desktop'
                            return target / 'app2.desktop'
                        if (path / 'app1.desktop').exists():
                            return path / 'app1.desktop'
                        return path / 'app2.desktop'

                    mock_find.side_effect = find_side_effect

                    results = await asyncio.gather(
                        installer.install(appimage1),
                        installer.install(appimage2),
                    )

                    assert all(results)
