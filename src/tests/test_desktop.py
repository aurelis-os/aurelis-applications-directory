"""Tests for desktop file handling."""

from pathlib import Path

from app_dir_launcher.desktop import DesktopFile


def test_parse_desktop_file(tmp_path: Path):
    desktop_path = tmp_path / 'test.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
X-AppImage-Version=1.0.0
Exec=AppRun
Icon=testapp
Comment=A test application
""")

    desktop = DesktopFile.parse(desktop_path)
    assert desktop.get_name() == 'TestApp'
    assert desktop.get_version() == '1.0.0'
    assert desktop.get_exec() == 'AppRun'
    assert desktop.get_icon() == 'testapp'
    assert desktop.get_type() == 'Application'


def test_update_exec_icon(tmp_path: Path):
    desktop_path = tmp_path / 'test.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Exec=AppRun
Icon=testapp
""")

    desktop = DesktopFile.parse(desktop_path)
    desktop.update_exec_icon('/absolute/path/AppRun', '/absolute/path/icon.png')
    desktop.write()

    content = desktop_path.read_text()
    assert 'Exec=/absolute/path/AppRun' in content
    assert 'Icon=/absolute/path/icon.png' in content


def test_update_exec_icon_with_spaces(tmp_path: Path):
    desktop_path = tmp_path / 'test.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Exec=AppRun
Icon=testapp
""")

    desktop = DesktopFile.parse(desktop_path)
    desktop.update_exec_icon('/absolute/path with spaces/AppRun', '/absolute/path/icon.png')
    desktop.write()

    content = desktop_path.read_text()
    assert 'Exec="/absolute/path with spaces/AppRun"' in content
    assert 'Icon=/absolute/path/icon.png' in content


def test_write_new_desktop(tmp_path: Path):
    desktop_path = tmp_path / 'new.desktop'
    desktop = DesktopFile(desktop_path)
    desktop.set_name('NewApp')
    desktop.set_version('2.0.0')
    desktop.set_exec('/path/to/AppRun')
    desktop.set_icon('/path/to/icon.png')
    desktop.write()

    assert desktop_path.exists()
    content = desktop_path.read_text()
    assert 'Name=NewApp' in content
    assert 'X-AppImage-Version=2.0.0' in content
    assert 'Exec=/path/to/AppRun' in content
    assert 'Icon=/path/to/icon.png' in content


def test_write_new_desktop_with_spaces(tmp_path: Path):
    desktop_path = tmp_path / 'new.desktop'
    desktop = DesktopFile(desktop_path)
    desktop.set_name('NewApp')
    desktop.set_version('2.0.0')
    desktop.set_exec('/path with spaces/to/AppRun')
    desktop.set_icon('/path/to/icon.png')
    desktop.write()

    assert desktop_path.exists()
    content = desktop_path.read_text()
    assert 'Name=NewApp' in content
    assert 'X-AppImage-Version=2.0.0' in content
    assert 'Exec="/path with spaces/to/AppRun"' in content
    assert 'Icon=/path/to/icon.png' in content


def test_missing_version_fallback(tmp_path: Path):
    desktop_path = tmp_path / 'test.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Exec=AppRun
""")

    desktop = DesktopFile.parse(desktop_path)
    assert desktop.get_version() is None


def test_validate_desktop_file(tmp_path: Path):
    desktop_path = tmp_path / 'test.desktop'
    desktop_path.write_text("""[Desktop Entry]
Type=Application
Name=TestApp
Exec=AppRun
""")

    desktop = DesktopFile.parse(desktop_path)
    result = desktop.validate()
    assert result is True


def test_parse_duplicate_keys_and_unicode(tmp_path):
    p = tmp_path / 'a.desktop'
    p.write_text('[Desktop Entry]\nName=Café\nExec=a\nExec=b\n', encoding='utf-8')
    d = DesktopFile.parse(p)
    assert d.get_name() == 'Café'
    assert d.get_exec() == 'b'  # last duplicate wins with strict=False


def test_update_exec_keeps_arguments_and_drops_tryexec(tmp_path):
    p = tmp_path / 'a.desktop'
    p.write_text(
        '[Desktop Entry]\nName=A\nExec=myapp --no-sandbox %U\nTryExec=myapp\nIcon=a\n'
        '[Desktop Action new]\nName=New\nExec=myapp --new\n',
        encoding='utf-8',
    )
    d = DesktopFile.parse(p)
    d.update_exec_icon('/opt/My Apps/AppRun', '/opt/icon.png')
    assert d.get_exec() == '"/opt/My Apps/AppRun" --no-sandbox %U'
    assert d.get_icon() == '/opt/icon.png'
    assert not d.parser.has_option('Desktop Entry', 'TryExec')
    assert d.parser['Desktop Action new']['Exec'] == '"/opt/My Apps/AppRun" --new'


def test_update_exec_plain_path(tmp_path):
    p = tmp_path / 'a.desktop'
    p.write_text('[Desktop Entry]\nName=A\nExec=AppRun\n', encoding='utf-8')
    d = DesktopFile.parse(p)
    d.update_exec_icon('/opt/x/AppRun', '')
    assert d.get_exec() == '/opt/x/AppRun'
