"""Lock mechanism to prevent uninstaller from triggering during updates."""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_LOCK_FILE = Path.home() / '.config' / 'applications-directory-launcher' / 'lock.json'


def _read() -> list[str]:
    try:
        return json.loads(_LOCK_FILE.read_text())
    except Exception:
        return []


def _write(names: list[str]) -> None:
    _LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    _LOCK_FILE.write_text(json.dumps(names))


def lock(name: str) -> None:
    names = _read()
    if name not in names:
        names.append(name)
        _write(names)
    logger.debug('Locked %s', name)


def unlock(name: str) -> None:
    names = _read()
    if name in names:
        names.remove(name)
        if names:
            _write(names)
        else:
            _LOCK_FILE.unlink(missing_ok=True)
    logger.debug('Unlocked %s', name)


def is_locked(name: str) -> bool:
    return name in _read()
