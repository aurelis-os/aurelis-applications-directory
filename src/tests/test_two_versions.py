"""Two installed versions of one app can be uninstalled independently."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.operations import InstallOperations, UninstallOperations


def create_structure(target: Path, version: str) -> None:
    target.mkdir(parents=True, exist_ok=True)
    (target / 'AppRun').write_text('#!/bin/sh\n')
    (target / 'AppRun').chmod(0o755)
    (target / 'foo.desktop').write_text(
        f'[Desktop Entry]\nType=Application\nName=Foo\nX-AppImage-Version={version}\n'
        'Exec=foo %U\nIcon=foo\n'
    )


@pytest.fixture
def config(tmp_path: Path, monkeypatch) -> Config:
    home = tmp_path / 'home'
    for d in ('Applications', '.local/share/applications', '.local/share/appimages'):
        (home / d).mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    return Config.load()


def _install(config: Config, version: str, existing=None, action=None):
    appimage = config.watch_dir / f'Foo-{version}.AppImage'
    appimage.write_text('fake')

    def fake_extract(path, dest_parent, allow_execute=False):
        target = Path(dest_parent) / 'squashfs-root'
        create_structure(target, version)
        return target

    with patch('app_dir_launcher.operations.extract_appimage', side_effect=fake_extract):
        return InstallOperations(config).install(appimage, None, 'delete', existing, action)


def test_keep_old_then_uninstall_each_independently(config: Config):
    ok, _ = _install(config, '1.0')
    assert ok
    old = json.loads((config.install_dir / 'Foo-1.0.manifest').read_text())
    ok, _ = _install(config, '2.0', existing=old, action='keep')
    assert ok

    ops = UninstallOperations(config)
    m1 = ops.find_manifest_by_link_name('Foo v1.0')
    m2 = ops.find_manifest_by_link_name('Foo')
    assert m1['version'] == '1.0' and m2['version'] == '2.0'

    # uninstall version 1.0 only
    ok, _ = ops.uninstall(ops.desktop_path_for(m1))
    assert ok
    assert not (config.install_dir / 'Foo-1.0').exists()
    assert (config.install_dir / 'Foo-2.0').exists()
    assert (config.watch_dir / 'Foo').is_symlink()
    assert not (config.watch_dir / 'Foo v1.0').exists()


def test_exec_arguments_survive_install(config: Config):
    ok, info = _install(config, '1.0')
    assert ok
    text = (config.install_dir / 'Foo-1.0' / 'Foo-1.0.desktop').read_text()
    assert f'Exec={config.install_dir / "Foo-1.0" / "AppRun"} %U' in text


def test_update_keep_then_delete_new_version_uninstalls(config: Config):
    """Integration test for the user-reported bug.

    1. Install version 156
    2. Update to version 158 with 'keep old version'
    3. Delete the old versioned link (should uninstall v156)
    4. Delete the new plain-name link (should uninstall v158, not skip due to lock)
    """
    import asyncio
    from unittest.mock import AsyncMock

    from app_dir_launcher import update_lock
    from app_dir_launcher.daemon import Daemon

    # 1. Install version 156
    ok, _ = _install(config, '156.0.8078.79')
    assert ok
    assert (config.watch_dir / 'Foo').is_symlink()

    # 2. Update to version 158 with 'keep old version'
    old_manifest = json.loads((config.install_dir / 'Foo-156.0.8078.79.manifest').read_text())
    ok, _ = _install(config, '158.0.8127.36', existing=old_manifest, action='keep')
    assert ok

    # Verify both links exist
    assert (config.watch_dir / 'Foo v156.0.8078.79').is_symlink()
    assert (config.watch_dir / 'Foo').is_symlink()

    # Simulate the wizard releasing all locks after successful install
    # In real operation, _release_update_lock() would do this
    for name in ['Foo', 'Foo v156.0.8078.79']:
        if update_lock.is_locked(name):
            update_lock.unlock(name)

    # Verify both locks are released
    assert update_lock.is_locked('Foo') is False
    assert update_lock.is_locked('Foo v156.0.8078.79') is False

    # 3. Delete old versioned link - should trigger uninstall for v156
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_uninstall_wizard = AsyncMock()

    asyncio.run(daemon._handle_event(config.watch_dir / 'Foo v156.0.8078.79', 'deleted'))

    # Should have called uninstall wizard
    daemon._spawn_uninstall_wizard.assert_awaited_once()
    call_args = daemon._spawn_uninstall_wizard.await_args
    desktop_path = call_args[0][0]
    assert 'Foo-156.0.8078.79' in str(desktop_path)

    # 4. Delete new plain-name link - should trigger uninstall for v158 (bug was: it didn't)
    daemon2 = Daemon(config, test_mode=True)
    daemon2._spawn_uninstall_wizard = AsyncMock()

    asyncio.run(daemon2._handle_event(config.watch_dir / 'Foo', 'deleted'))

    # Should have called uninstall wizard (this is the bug fix verification)
    daemon2._spawn_uninstall_wizard.assert_awaited_once()
    call_args2 = daemon2._spawn_uninstall_wizard.await_args
    desktop_path2 = call_args2[0][0]
    assert 'Foo-158.0.8127.36' in str(desktop_path2)
