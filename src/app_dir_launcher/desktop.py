"""Desktop file parsing and manipulation using configparser."""

import configparser
import logging
import shlex
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def _quote_exec_token(token: str) -> str:
    """Quote one token of an Exec= line if needed. Field codes like %U stay unquoted."""
    if token and not any(c in token for c in ' \t\n"\'\\<>~|&;$*?#()`'):
        return token
    escaped = token.replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`')
    escaped = escaped.replace('$', '\\$')
    return f'"{escaped}"'


def rewrite_exec(original: str | None, program: str) -> str:
    """Replace the program (first token) of an Exec value with `program`, keep the arguments."""
    program = program.replace('%', '%%')
    try:
        tokens = shlex.split(original) if original else []
    except ValueError:
        tokens = []
    rest = tokens[1:]
    return ' '.join([_quote_exec_token(program), *(_quote_exec_token(t) for t in rest)])


class DesktopFile:
    def __init__(self, path: Path):
        self.path = path
        self.parser = configparser.ConfigParser(interpolation=None, strict=False)
        self.parser.optionxform = str

    @classmethod
    def parse(cls, path: Path) -> 'DesktopFile':
        desktop = cls(path)
        desktop.parser.read(path, encoding='utf-8')
        return desktop

    def get_name(self) -> str | None:
        return self._get('Name')

    def get_version(self) -> str | None:
        return self._get('X-AppImage-Version')

    def get_exec(self) -> str | None:
        return self._get('Exec')

    def get_icon(self) -> str | None:
        return self._get('Icon')

    def get_type(self) -> str | None:
        return self._get('Type')

    def _get(self, key: str) -> str | None:
        if self.parser.has_section('Desktop Entry'):
            return self.parser['Desktop Entry'].get(key)
        return None

    def set_exec(self, exec_path: str) -> None:
        """Point Exec at `exec_path`, keeping the original arguments."""
        self._set('Exec', rewrite_exec(self.get_exec(), exec_path))

    def set_icon(self, icon_path: str) -> None:
        self._set('Icon', icon_path)

    def set_version(self, version: str) -> None:
        self._set('X-AppImage-Version', version)

    def set_name(self, name: str) -> None:
        self._set('Name', name)

    def _set(self, key: str, value: str) -> None:
        if not self.parser.has_section('Desktop Entry'):
            self.parser.add_section('Desktop Entry')
        self.parser['Desktop Entry'][key] = value

    def update_exec_icon(self, exec_path: str, icon_path: str) -> None:
        self.set_exec(exec_path)
        self.set_icon(icon_path)
        self.parser.remove_option('Desktop Entry', 'TryExec')
        for section in self.parser.sections():
            if section.startswith('Desktop Action ') and self.parser.has_option(section, 'Exec'):
                self.parser[section]['Exec'] = rewrite_exec(self.parser[section]['Exec'], exec_path)

    def write(self, path: Path | None = None) -> None:
        target = path or self.path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('w', encoding='utf-8') as f:
            self.parser.write(f, space_around_delimiters=False)

    def validate(self) -> bool:
        try:
            result = subprocess.run(
                ['desktop-file-validate', str(self.path)],
                capture_output=True,
                text=True,
            )
            if result.returncode != 0:
                logger.warning('desktop-file-validate failed for %s: %s', self.path, result.stderr)
                return False
            return True
        except FileNotFoundError:
            logger.debug('desktop-file-validate not available, skipping validation')
            return True
        except Exception as e:
            logger.warning('Error validating desktop file %s: %s', self.path, e)
            return True
