"""Tests for daemon event handling."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app_dir_launcher.config import Config
from app_dir_launcher.daemon import Daemon


@pytest.fixture
def config(tmp_path: Path, monkeypatch) -> Config:
    home = tmp_path / 'home'
    for d in ('Applications', '.local/share/applications', '.local/share/appimages'):
        (home / d).mkdir(parents=True)
    monkeypatch.setenv('HOME', str(home))
    return Config.load()


def _install_fake(config: Config, ident: str, link_name: str) -> Path:
    app_dir = config.install_dir / ident
    app_dir.mkdir()
    desktop = app_dir / f'{ident}.desktop'
    desktop.write_text('[Desktop Entry]\nName=Foo\n')
    manifest = {
        'id': ident,
        'name': 'Foo',
        'version': ident.split('-')[1],
        'desktop_name': f'{ident}.desktop',
        'entries': [{'path': str(config.watch_dir / link_name), 'type': 'symlink', 'size': 0}],
    }
    (config.install_dir / f'{ident}.manifest').write_text(json.dumps(manifest))
    return desktop


async def test_deleted_link_spawns_uninstall_for_right_version(config: Config):
    _install_fake(config, 'Foo-1.0', 'Foo v1.0')
    desktop2 = _install_fake(config, 'Foo-2.0', 'Foo')
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_uninstall_wizard = AsyncMock()

    await daemon._handle_event(config.watch_dir / 'Foo', 'deleted')

    daemon._spawn_uninstall_wizard.assert_awaited_once_with(desktop2, config.watch_dir / 'Foo')


async def test_deleted_unknown_entry_is_ignored(config: Config):
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_uninstall_wizard = AsyncMock()
    await daemon._handle_event(config.watch_dir / 'Whatever.AppImage', 'deleted')
    daemon._spawn_uninstall_wizard.assert_not_awaited()


def test_cancel_recreates_exact_link(config: Config):
    desktop = _install_fake(config, 'Foo-1.0', 'Foo v1.0')
    daemon = Daemon(config, test_mode=True)
    link = config.watch_dir / 'Foo v1.0'
    daemon._recreate_uninstall_symlink(link, desktop)
    assert link.is_symlink() and link.resolve() == desktop.resolve()


async def test_created_event_not_repeated_for_seen_file(config: Config):
    f = config.watch_dir / 'a.AppImage'
    f.write_text('x')
    daemon = Daemon(config, test_mode=True)
    daemon._spawn_install_wizard = AsyncMock()

    await daemon._handle_event(f, 'created')
    await daemon._handle_event(f, 'created')

    assert daemon._spawn_install_wizard.await_count == 1


async def test_events_are_serialized(config: Config):
    import asyncio

    daemon = Daemon(config, test_mode=True)
    running = 0
    max_running = 0

    async def fake_wizard(path: Path):
        nonlocal running, max_running
        running += 1
        max_running = max(max_running, running)
        await asyncio.sleep(0.05)
        running -= 1

    daemon._spawn_install_wizard = fake_wizard
    files = []
    for i in range(3):
        f = config.watch_dir / f'app{i}.AppImage'
        f.write_text(str(i))
        files.append(f)

    await asyncio.gather(*(daemon._handle_event(f, 'created') for f in files))
    assert max_running == 1


async def test_no_display_does_not_mark_seen(config: Config, monkeypatch):
    from app_dir_launcher import seen

    monkeypatch.delenv('DISPLAY', raising=False)
    monkeypatch.delenv('WAYLAND_DISPLAY', raising=False)
    f = config.watch_dir / 'a.AppImage'
    f.write_text('x')
    daemon = Daemon(config, test_mode=True)
    await daemon._handle_event(f, 'created')
    assert seen.is_seen(f) is False
