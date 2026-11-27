"""Tests for AppImage installer."""

import json
import shutil
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.installer import AppImageInstaller
from app_dir_launcher.operations import InstallOperations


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
def mock_appimage(tmp_path: Path, mock_config: Config) -> Path:
    appimage = mock_config.watch_dir / 'TestApp-1.0.0.AppImage'
    appimage.write_text('fake appimage')
    appimage.chmod(0o755)
    return appimage


def create_extracted_structure(target: Path):
    """Create the extracted AppImage structure directly in target."""
    target.mkdir(parents=True, exist_ok=True)
    (target / 'AppRun').write_text('#!/bin/sh\nexec ./testapp\n')
    (target / 'AppRun').chmod(0o755)
    (target / 'testapp').write_text("#!/bin/sh\necho 'running'\n")
    (target / 'testapp').chmod(0o755)
    desktop = target / 'testapp.desktop'
    desktop.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Version=1.0.0
Exec=AppRun
Icon=testapp
Comment=A test application
""")


def create_extracted_structure_v(target: Path, version: str):
    """Create the extracted AppImage structure with a specific version."""
    target.mkdir(parents=True, exist_ok=True)
    (target / 'AppRun').write_text('#!/bin/sh\nexec ./testapp\n')
    (target / 'AppRun').chmod(0o755)
    (target / 'testapp').write_text("#!/bin/sh\necho 'running'\n")
    (target / 'testapp').chmod(0o755)
    desktop = target / 'testapp.desktop'
    desktop.write_text(f"""[Desktop Entry]
Type=Application
Name=TestApp
Version={version}
Exec=AppRun
Icon=testapp
Comment=A test application
""")


async def test_install_success(mock_config: Config, mock_appimage: Path):
    installer = AppImageInstaller(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):
                with patch('app_dir_launcher.installer.notify') as mock_notify:

                    def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                        target = Path(dest_parent) / 'squashfs-root'
                        if target.exists():
                            shutil.rmtree(target)
                        create_extracted_structure(target)
                        return target

                    mock_extract.side_effect = extract_side_effect
                    mock_find.side_effect = lambda p: p / 'testapp.desktop'

                    result = await installer.install(mock_appimage)

                    assert result is True
                    mock_notify.assert_called()


async def test_install_no_desktop_file(mock_config: Config, mock_appimage: Path):
    installer = AppImageInstaller(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file', return_value=None):
            with patch('app_dir_launcher.installer.notify') as mock_notify:
                mock_extract.return_value = MagicMock()

                result = await installer.install(mock_appimage)

                assert result is False
                mock_notify.assert_called()


async def test_install_already_exists(mock_config: Config, mock_appimage: Path):
    installer = AppImageInstaller(mock_config)

    final_dir = mock_config.install_dir / 'TestApp-1.0.0'
    final_dir.mkdir(parents=True)
    (final_dir / 'TestApp-1.0.0.desktop').write_text('[Desktop Entry]\nName=TestApp\n')

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):
                with patch('app_dir_launcher.installer.notify') as mock_notify:

                    def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                        target = Path(dest_parent) / 'squashfs-root'
                        if target.exists():
                            shutil.rmtree(target)
                        target.mkdir()
                        (target / 'testapp.desktop').write_text(
                            '[Desktop Entry]\nName=TestApp\nVersion=1.0.0\nExec=AppRun\n'
                        )
                        return target

                    mock_extract.side_effect = extract_side_effect
                    mock_find.side_effect = lambda p: p / 'testapp.desktop'

                    result = await installer.install(mock_appimage)
                    assert result is True
                    mock_notify.assert_called()


async def test_install_disk_space_check(mock_config: Config, mock_appimage: Path):
    installer = AppImageInstaller(mock_config)

    with patch('app_dir_launcher.operations.check_disk_space', return_value=False):
        with patch('app_dir_launcher.installer.notify') as mock_notify:
            result = await installer.install(mock_appimage)
            assert result is False
            mock_notify.assert_called()


async def test_manifest_has_id_and_watch_link(mock_config: Config, mock_appimage: Path):
    installer = AppImageInstaller(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):
                with patch('app_dir_launcher.installer.notify') as mock_notify:

                    def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                        target = Path(dest_parent) / 'squashfs-root'
                        if target.exists():
                            shutil.rmtree(target)
                        create_extracted_structure(target)
                        return target

                    mock_extract.side_effect = extract_side_effect
                    mock_find.side_effect = lambda p: p / 'testapp.desktop'

                    result = await installer.install(mock_appimage)

                    assert result is True
                    mock_notify.assert_called()

    manifest_path = mock_config.install_dir / 'TestApp-1.0.0.manifest'
    data = json.loads(manifest_path.read_text())
    assert data['id'] == 'TestApp-1.0.0'
    assert data['watch_link'].endswith('TestApp')


async def test_update_replace_removes_old_after_new_installed(
    mock_config: Config, mock_appimage: Path
):
    # Install version 1.0.0 first
    ops = InstallOperations(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):

                def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                    target = Path(dest_parent) / 'squashfs-root'
                    if target.exists():
                        shutil.rmtree(target)
                    create_extracted_structure(target)
                    return target

                mock_extract.side_effect = extract_side_effect
                mock_find.side_effect = lambda p: p / 'testapp.desktop'

                result = ops.install(mock_appimage)
                assert result[0] is True

    # Read the old manifest
    old_manifest_path = mock_config.install_dir / 'TestApp-1.0.0.manifest'
    old_manifest = json.loads(old_manifest_path.read_text())

    # Create a new AppImage for version 2.0.0
    appimage_v2 = mock_config.watch_dir / 'TestApp-2.0.0.AppImage'
    appimage_v2.write_text('fake appimage v2')
    appimage_v2.chmod(0o755)

    # Install version 2.0.0 with replace action
    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):

                def extract_side_effect_v2(appimage_path, dest_parent, allow_execute=False):
                    target = Path(dest_parent) / 'squashfs-root'
                    if target.exists():
                        shutil.rmtree(target)
                    create_extracted_structure_v(target, '2.0.0')
                    return target

                mock_extract.side_effect = extract_side_effect_v2
                mock_find.side_effect = lambda p: p / 'testapp.desktop'

                result = ops.install(appimage_v2, existing=old_manifest, existing_action='replace')
                assert result[0] is True

    # Assert: TestApp-2.0.0 dir exists
    assert (mock_config.install_dir / 'TestApp-2.0.0').exists()
    # Assert: TestApp-1.0.0 dir does NOT exist
    assert not (mock_config.install_dir / 'TestApp-1.0.0').exists()
    # Assert: TestApp-1.0.0.manifest does NOT exist
    assert not old_manifest_path.exists()
    # Assert: watch_dir/'TestApp' link exists and points inside TestApp-2.0.0
    watch_link = mock_config.watch_dir / 'TestApp'
    assert watch_link.is_symlink()
    assert watch_link.resolve().parent == mock_config.install_dir / 'TestApp-2.0.0'


async def test_update_keep_renames_old_link(mock_config: Config, mock_appimage: Path):
    # Install version 1.0.0 first
    ops = InstallOperations(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):

                def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                    target = Path(dest_parent) / 'squashfs-root'
                    if target.exists():
                        shutil.rmtree(target)
                    create_extracted_structure(target)
                    return target

                mock_extract.side_effect = extract_side_effect
                mock_find.side_effect = lambda p: p / 'testapp.desktop'

                result = ops.install(mock_appimage)
                assert result[0] is True

    # Read the old manifest
    old_manifest_path = mock_config.install_dir / 'TestApp-1.0.0.manifest'
    old_manifest = json.loads(old_manifest_path.read_text())

    # Create a new AppImage for version 2.0.0
    appimage_v2 = mock_config.watch_dir / 'TestApp-2.0.0.AppImage'
    appimage_v2.write_text('fake appimage v2')
    appimage_v2.chmod(0o755)

    # Install version 2.0.0 with keep action
    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):

                def extract_side_effect_v2(appimage_path, dest_parent, allow_execute=False):
                    target = Path(dest_parent) / 'squashfs-root'
                    if target.exists():
                        shutil.rmtree(target)
                    create_extracted_structure_v(target, '2.0.0')
                    return target

                mock_extract.side_effect = extract_side_effect_v2
                mock_find.side_effect = lambda p: p / 'testapp.desktop'

                result = ops.install(appimage_v2, existing=old_manifest, existing_action='keep')
                assert result[0] is True

    # Assert: TestApp-1.0.0 dir still exists
    assert (mock_config.install_dir / 'TestApp-1.0.0').exists()
    # Assert: watch_dir/'TestApp v1.0.0' exists
    assert (mock_config.watch_dir / 'TestApp v1.0.0').exists()
    # Assert: watch_dir/'TestApp' points inside TestApp-2.0.0
    watch_link = mock_config.watch_dir / 'TestApp'
    assert watch_link.is_symlink()
    assert watch_link.resolve().parent == mock_config.install_dir / 'TestApp-2.0.0'
    # Assert: the old manifest on disk now lists the renamed link path
    updated_manifest = json.loads(old_manifest_path.read_text())
    watch_link_entry = next(
        e
        for e in updated_manifest['entries']
        if e['type'] == 'symlink' and Path(e['path']).parent == mock_config.watch_dir
    )
    assert watch_link_entry['path'] == str(mock_config.watch_dir / 'TestApp v1.0.0')


async def test_failed_new_install_keeps_old(mock_config: Config, mock_appimage: Path):
    # Install version 1.0.0 first
    ops = InstallOperations(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):

                def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                    target = Path(dest_parent) / 'squashfs-root'
                    if target.exists():
                        shutil.rmtree(target)
                    create_extracted_structure(target)
                    return target

                mock_extract.side_effect = extract_side_effect
                mock_find.side_effect = lambda p: p / 'testapp.desktop'

                result = ops.install(mock_appimage)
                assert result[0] is True

    # Read the old manifest
    old_manifest_path = mock_config.install_dir / 'TestApp-1.0.0.manifest'
    old_manifest = json.loads(old_manifest_path.read_text())
    old_dir = mock_config.install_dir / 'TestApp-1.0.0'
    old_link = mock_config.watch_dir / 'TestApp'

    # Create a new AppImage that will fail (no .desktop file in extracted structure)
    appimage_bad = mock_config.watch_dir / 'TestApp-bad.AppImage'
    appimage_bad.write_text('fake bad appimage')
    appimage_bad.chmod(0o755)

    # Try to install with replace action, but the new AppImage has no .desktop
    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file', return_value=None):
            with patch(
                'app_dir_launcher.operations.get_file_mtime_iso', return_value='2024-01-01T00:00:00'
            ):
                mock_extract.return_value = MagicMock()

                result = ops.install(appimage_bad, existing=old_manifest, existing_action='replace')
                assert result == (False, None)

    # Assert: old directory still exists
    assert old_dir.exists()
    # Assert: old manifest still exists
    assert old_manifest_path.exists()
    # Assert: old link still exists
    assert old_link.exists()
    # Assert: new version was not created
    assert not (mock_config.install_dir / 'TestApp-bad').exists()


async def test_failed_install_rolls_back(mock_config: Config, mock_appimage: Path):
    ops = InstallOperations(mock_config)

    with patch('app_dir_launcher.operations.extract_appimage') as mock_extract:
        with patch('app_dir_launcher.operations.find_desktop_file') as mock_find:
            with patch('app_dir_launcher.operations.write_json', side_effect=OSError('disk full')):

                def extract_side_effect(appimage_path, dest_parent, allow_execute=False):
                    target = Path(dest_parent) / 'squashfs-root'
                    if target.exists():
                        shutil.rmtree(target)
                    create_extracted_structure(target)
                    return target

                mock_extract.side_effect = extract_side_effect
                mock_find.side_effect = lambda p: p / 'testapp.desktop'

                result = ops.install(mock_appimage)

                assert result == (False, None)

    # Assert: the directory was rolled back
    assert not (mock_config.install_dir / 'TestApp-1.0.0').exists()
    # Assert: the desktop link was rolled back
    assert not (mock_config.desktop_dir / 'TestApp-1.0.0.desktop').exists()
    # Assert: the watch_dir link was rolled back
    assert not (mock_config.watch_dir / 'TestApp').exists()
    # Assert: the user's AppImage survives
    assert mock_appimage.exists()
