"""Shared utilities for app-dir-launcher."""

import fcntl
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def is_appimage(file_path: Path) -> bool:
    """Check if a file is an AppImage.

    True for a `.appimage` extension (any case), or for an ELF file whose bytes 8..10 are
    `AI` followed by type 1 or 2 (the AppImage magic).
    """
    if file_path.suffix.lower() == '.appimage':
        return True

    try:
        if not file_path.is_file():
            return False
        with open(file_path, 'rb') as f:
            head = f.read(11)
    except OSError:
        return False

    return len(head) == 11 and head[:4] == b'\x7fELF' and head[8:10] == b'AI' and head[10] in (1, 2)


def wait_for_stable_size(
    file_path: Path, interval: float = 0.5, stable_duration: float = 2.0
) -> bool:
    """Wait for file size to remain stable for a duration.

    Args:
        file_path: Path to file to monitor.
        interval: Check interval in seconds.
        stable_duration: Required stable duration in seconds.

    Returns:
        True if size stabilized, False if file disappeared.
    """
    last_size = -1
    stable_start = 0.0

    while True:
        try:
            current_size = file_path.stat().st_size
        except FileNotFoundError:
            return False

        if current_size == last_size:
            if stable_start == 0.0:
                stable_start = time.monotonic()
            elif time.monotonic() - stable_start >= stable_duration:
                return True
        else:
            last_size = current_size
            stable_start = 0.0

        time.sleep(interval)


def ensure_dirs(paths: list[Path]) -> None:
    for path in paths:
        path.mkdir(parents=True, exist_ok=True)


@contextmanager
def file_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield True
    except BlockingIOError:
        yield False
    finally:
        os.close(fd)
        try:
            lock_path.unlink()
        except OSError:
            pass


def run_cmd(
    cmd: list[str], cwd: Path | None = None, check: bool = True, timeout: float | None = None
) -> subprocess.CompletedProcess:
    logger.debug('Running command: %s', ' '.join(cmd))
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if check and result.returncode != 0:
        logger.error(
            'Command failed: %s\nstdout: %s\nstderr: %s',
            ' '.join(cmd),
            result.stdout,
            result.stderr,
        )
        raise subprocess.CalledProcessError(result.returncode, cmd, result.stdout, result.stderr)
    return result


def notify(
    title: str, body: str, action: str | None = None, action_label: str | None = None
) -> bool:
    cmd = ['notify-send', title, body]
    if action and action_label:
        cmd.extend(['--action', f'{action}={action_label}'])
    try:
        run_cmd(cmd, check=False, timeout=5)
        return True
    except (FileNotFoundError, subprocess.SubprocessError, subprocess.TimeoutExpired):
        logger.info('Notification (notify-send not available or timed out): %s - %s', title, body)
        return False


def get_appimage_version_from_filename(path: Path) -> str | None:
    """Extract version from AppImage filename, e.g. App-1.2.3-arch.appimage -> '1.2.3'."""
    import re

    stem = path.stem
    for part in stem.split('-'):
        if re.match(r'^\d+[\d.]+$', part):
            return part
    return None


def get_file_mtime_iso(path: Path) -> str:
    mtime = path.stat().st_mtime
    return datetime.fromtimestamp(mtime).isoformat()


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode='w', dir=path.parent, delete=False, prefix=f'.{path.name}.tmp'
    ) as tmp:
        tmp.write(content)
        tmp_path = Path(tmp.name)
    try:
        tmp_path.replace(path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def read_json(path: Path) -> dict[str, Any]:
    with path.open('r') as f:
        return json.load(f)


def write_json(path: Path, data: dict[str, Any]) -> None:
    atomic_write(path, json.dumps(data, indent=2))


def safe_rmtree(path: Path) -> None:
    if path.is_symlink() or not path.exists():
        path.unlink(missing_ok=True)
        return
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def find_desktop_file(root: Path) -> Path | None:
    for desktop in root.rglob('*.desktop'):
        return desktop
    return None


def get_free_space(path: Path) -> int:
    stat = os.statvfs(path)
    return stat.f_bavail * stat.f_frsize


def check_disk_space(path: Path, required: int) -> bool:
    return get_free_space(path) >= required


def sanitize_name(name: str) -> str:
    """Make an application name safe to use as a file name."""
    return ''.join(c if c.isalnum() or c in ' -_' else '_' for c in name).strip()


def sanitize_version(version: str) -> str:
    """Make a version string safe to use as a file name."""
    return ''.join(c if c.isalnum() or c in '.-_' else '_' for c in version).strip()


def is_within(path: Path, roots: list[Path]) -> bool:
    """True if `path` lies strictly inside one of `roots`.

    The last path component is NOT resolved, so a symlink is judged by where the link
    itself lives, not by where it points.
    """
    try:
        candidate = path.parent.resolve() / path.name
    except OSError:
        return False
    for root in roots:
        try:
            resolved_root = root.resolve()
        except OSError:
            continue
        if candidate != resolved_root and resolved_root in candidate.parents:
            return True
    return False
