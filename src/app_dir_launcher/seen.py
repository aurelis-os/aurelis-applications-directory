"""Remember which AppImages the user already dealt with, so they are not offered again."""

import json
from pathlib import Path

from .utils import atomic_write


def _state_file() -> Path:
    return Path.home() / '.local' / 'state' / 'applications-directory-launcher' / 'seen.json'


def _key(path: Path) -> str | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return f'{path}|{st.st_size}|{st.st_mtime_ns}'


def _load() -> list[str]:
    try:
        data = json.loads(_state_file().read_text())
    except Exception:
        return []
    return [str(k) for k in data] if isinstance(data, list) else []


def is_seen(path: Path) -> bool:
    key = _key(path)
    return key is not None and key in _load()


def mark_seen(path: Path) -> None:
    key = _key(path)
    if key is None:
        return
    keys = [k for k in _load() if Path(k.rsplit('|', 2)[0]).exists()]
    if key not in keys:
        keys.append(key)
    atomic_write(_state_file(), json.dumps(keys))
