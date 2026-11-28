"""Lock mechanism to prevent uninstaller from triggering during updates.

A lock is a link name plus the time it was taken. Locks expire after LOCK_TTL_SECONDS so a
crashed wizard can never block uninstalls forever.

## Update Race Condition Protection

When updating an app and keeping the old version, the old symlink (e.g., "AppName") must be
renamed to include the version (e.g., "AppName v1.0"). This rename generates a deletion event
for the old link name, which the daemon could misinterpret as a user-initiated removal.

To prevent this race condition:

1. Lock all relevant names before install begins (wizard.py): before the worker thread starts,
   the wizard locks both the current plain name and the future versioned name. The lock has a
   15-minute TTL which is more than sufficient for the entire install operation.

2. Never disturb the lock during rename: the lock file is not written to during the rename
   operation itself. The lock remains stable throughout the filesystem operations.

3. Release all locks after install (wizard.py): once the install completes successfully, ALL
   locks are released. After the new version is installed, the daemon is free to respond to
   deletion of either the old versioned link or the new plain-name link.

The daemon checks is_locked() before spawning the uninstall wizard, so deletion events during
the rename window are correctly ignored.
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
