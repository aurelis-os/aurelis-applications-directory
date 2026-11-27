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
