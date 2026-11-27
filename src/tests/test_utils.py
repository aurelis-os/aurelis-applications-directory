"""Tests for utils module."""

from pathlib import Path

from app_dir_launcher.utils import (
    atomic_write,
    find_desktop_file,
    get_file_mtime_iso,
    is_appimage,
    is_within,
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


def test_find_desktop_file_prefers_top_level(tmp_path: Path):
    nested = tmp_path / 'usr' / 'share' / 'applications'
    nested.mkdir(parents=True)
    (nested / 'aaa-other.desktop').write_text('[Desktop Entry]\n')
    (tmp_path / 'zzz-main.desktop').write_text('[Desktop Entry]\n')
    assert find_desktop_file(tmp_path) == tmp_path / 'zzz-main.desktop'


def test_sanitize_name():
    assert sanitize_name('Foo (Beta).x') == 'Foo _Beta__x'
    assert sanitize_name('  Foo  ') == 'Foo'


def test_sanitize_version():
    assert sanitize_version('1.2.3-rc1') == '1.2.3-rc1'
    assert sanitize_version('1.2/3') == '1.2_3'


def test_is_within(tmp_path: Path):
    root = tmp_path / 'root'
    root.mkdir()
    inside = root / 'a'
    inside.write_text('x')
    outside = tmp_path / 'b'
    outside.write_text('x')
    assert is_within(inside, [root]) is True
    assert is_within(outside, [root]) is False
    assert is_within(root, [root]) is False  # the root itself is never removable
    link = root / 'link'
    link.symlink_to(outside)
    assert is_within(link, [root]) is True  # the link lives inside root


def test_is_appimage_magic_without_extension(tmp_path: Path):
    f = tmp_path / 'noext'
    f.write_bytes(b'\x7fELF\x02\x01\x01\x00AI\x02' + b'\x00' * 64)
    assert is_appimage(f) is True


def test_is_appimage_rejects_plain_elf_and_text(tmp_path: Path):
    elf = tmp_path / 'plain'
    elf.write_bytes(b'\x7fELF\x02\x01\x01\x00' + b'\x00' * 64)
    text = tmp_path / 'text'
    text.write_text('hello')
    assert is_appimage(elf) is False
    assert is_appimage(text) is False
    assert is_appimage(tmp_path / 'missing') is False
