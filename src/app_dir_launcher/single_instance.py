"""Single-instance lock using abstract Unix domain socket."""

import atexit
import socket
from typing import Self


class SingleInstanceLock:
    """Ensures only one instance of the daemon runs at a time.

    Uses an abstract Unix domain socket (Linux-specific) for locking.
    The socket name is in the abstract namespace (starts with null byte),
    so it doesn't create a filesystem entry and is automatically cleaned up
    when the process exits.
    """

    SOCKET_NAME = b'\0app-dir-launcher-lock'
    TEST_SOCKET_NAME = b'\0app-dir-launcher-lock-test'

    def __init__(self, test_mode: bool = False):
        self._socket: socket.socket | None = None
        self._acquired = False
        self._socket_name = self.TEST_SOCKET_NAME if test_mode else self.SOCKET_NAME

    def acquire(self) -> bool:
        """Attempt to acquire the lock.

        Returns:
            True if lock acquired, False if another instance holds it.
        """
        try:
            self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._socket.bind(self._socket_name)
            self._acquired = True
            atexit.register(self.release)
            return True
        except OSError:
            return False

    def release(self) -> None:
        """Release the lock."""
        if self._socket and self._acquired:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None
            self._acquired = False

    def __enter__(self) -> Self:
        if not self.acquire():
            raise RuntimeError('Another instance is already running')
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()
