"""Lock mechanism to prevent uninstaller from triggering during updates.

A lock is a link name plus the time it was taken. Locks expire after LOCK_TTL_SECONDS so a
crashed wizard can never block uninstalls forever.
"""

import json
import logging
import time
from pathlib import Path

from .utils import atomic_write

logger = logging.getLogger(__name__)

LOCK_TTL_SECONDS = 900


def _lock_file() -> Path:
    return Path.home() / '.config' / 'applications-directory-launcher' / 'lock.json'


def _read() -> dict[str, float]:
    try:
        data = json.loads(_lock_file().read_text())
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}  # old list format or garbage: treat as no locks
    result: dict[str, float] = {}
    for name, stamp in data.items():
        try:
            result[str(name)] = float(stamp)
        except (TypeError, ValueError):
            continue
    return result


def _write(locks: dict[str, float]) -> None:
    if locks:
        atomic_write(_lock_file(), json.dumps(locks))
    else:
        _lock_file().unlink(missing_ok=True)


def lock(name: str) -> None:
    locks = _read()
    locks[name] = time.time()
    _write(locks)
    logger.debug('Locked %s', name)


def unlock(name: str) -> None:
    locks = _read()
    if name in locks:
        del locks[name]
        _write(locks)
    logger.debug('Unlocked %s', name)


def is_locked(name: str) -> bool:
    stamp = _read().get(name)
    return stamp is not None and (time.time() - stamp) < LOCK_TTL_SECONDS
