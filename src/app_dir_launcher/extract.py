"""Extract an AppImage, preferably without executing it."""

import logging
import os
import shutil
import struct
import subprocess
from pathlib import Path

from .utils import run_cmd

logger = logging.getLogger(__name__)

SQUASHFS_MAGICS = (b'hsqs', b'sqsh')


class ExtractError(Exception):
    """The AppImage could not be extracted."""


def squashfs_offset(path: Path) -> int | None:
    """Offset of the squashfs image inside a type-2 AppImage, or None if it can't be found.

    The image starts right after the ELF runtime, i.e. at e_shoff + e_shentsize * e_shnum.
    """
    try:
        with open(path, 'rb') as f:
            header = f.read(64)
            if len(header) < 64 or header[:4] != b'\x7fELF' or header[5] != 1:
                return None  # not ELF, or not little-endian
            if header[4] == 2:  # 64-bit
                (shoff,) = struct.unpack_from('<Q', header, 0x28)
                (shentsize, shnum) = struct.unpack_from('<HH', header, 0x3A)
            elif header[4] == 1:  # 32-bit
                (shoff,) = struct.unpack_from('<I', header, 0x20)
                (shentsize, shnum) = struct.unpack_from('<HH', header, 0x2E)
            else:
                return None
            offset = shoff + shentsize * shnum
            f.seek(offset)
            if f.read(4) in SQUASHFS_MAGICS:
                return offset
    except (OSError, struct.error):
        return None
    return None


def extract_appimage(appimage_path: Path, dest_parent: Path, allow_execute: bool = False) -> Path:
    """Extract `appimage_path` into `dest_parent/squashfs-root` and return that path.

    Uses `unsquashfs` (does not run the file). Only if that is impossible AND
    `allow_execute` is True does it fall back to `<appimage> --appimage-extract`.
    """
    target = dest_parent / 'squashfs-root'
    offset = squashfs_offset(appimage_path)
    unsquashfs = shutil.which('unsquashfs')

    if offset is not None and unsquashfs:
        result = run_cmd(
            [unsquashfs, '-n', '-f', '-d', str(target), '-o', str(offset), str(appimage_path)],
            check=False,
        )
        if result.returncode == 0 and target.is_dir():
            return target
        logger.warning('unsquashfs failed for %s: %s', appimage_path, result.stderr)
        shutil.rmtree(target, ignore_errors=True)

    if not allow_execute:
        raise ExtractError(f'Cannot inspect {appimage_path.name} without running it')

    try:
        if not os.access(appimage_path, os.X_OK):
            appimage_path.chmod(appimage_path.stat().st_mode | 0o111)
        run_cmd([str(appimage_path), '--appimage-extract'], cwd=dest_parent, check=True)
    except (subprocess.CalledProcessError, OSError) as e:
        raise ExtractError(f'Extraction failed for {appimage_path.name}: {e}') from e
    return target
