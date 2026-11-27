"""Tests for utils module."""

from pathlib import Path

from app_dir_launcher.utils import (
    atomic_write,
    find_desktop_file,
    get_file_mtime_iso,
    read_json,
    safe_rmtree,
    sanitize_name,
    sanitize_version,
    write_json,
)


def test_atomic_write(tmp_path: Path):
    target = tmp_path / 'test.txt'
    atomic_write(target, 'hello')
    assert target.read_text() == 'hello'

    atomic_write(target, 'world')
    assert target.read_text() == 'world'


def test_read_write_json(tmp_path: Path):
    target = tmp_path / 'test.json'
    data = {'key': 'value', 'num': 42}
    write_json(target, data)
    assert read_json(target) == data


def test_safe_rmtree_file(tmp_path: Path):
    target = tmp_path / 'test.txt'
    target.write_text('hello')
    safe_rmtree(target)
    assert not target.exists()


def test_safe_rmtree_dir(tmp_path: Path):
    target = tmp_path / 'testdir'
    target.mkdir()
    (target / 'file.txt').write_text('hello')
    safe_rmtree(target)
    assert not target.exists()


def test_safe_rmtree_symlink(tmp_path: Path):
    target = tmp_path / 'test.txt'
    target.write_text('hello')
    link = tmp_path / 'link.txt'
    link.symlink_to(target)
    safe_rmtree(link)
    assert not link.exists()
    assert target.exists()


def test_get_file_mtime_iso(tmp_path: Path):
    target = tmp_path / 'test.txt'
    target.write_text('hello')
    iso = get_file_mtime_iso(target)
    assert 'T' in iso


def test_find_desktop_file(tmp_path: Path):
    (tmp_path / 'subdir').mkdir()
    (tmp_path / 'subdir' / 'app.desktop').write_text('[Desktop Entry]\nName=Test\n')
    result = find_desktop_file(tmp_path)
    assert result is not None
    assert result.name == 'app.desktop'


def test_find_desktop_file_not_found(tmp_path: Path):
    result = find_desktop_file(tmp_path)
    assert result is None


def test_sanitize_name():
    assert sanitize_name('Foo (Beta).x') == 'Foo _Beta__x'
    assert sanitize_name('  Foo  ') == 'Foo'


def test_sanitize_version():
    assert sanitize_version('1.2.3-rc1') == '1.2.3-rc1'
    assert sanitize_version('1.2/3') == '1.2_3'
