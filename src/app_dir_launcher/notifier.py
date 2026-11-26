"""Desktop notification wrapper using notify-send."""

import logging

from .utils import notify as _notify

logger = logging.getLogger(__name__)


def notify(
    title: str, body: str, action: str | None = None, action_label: str | None = None
) -> bool:
    """Send a desktop notification using notify-send."""
    return _notify(title, body, action, action_label)


def notify_install(name: str, version: str, desktop_path: str | None = None) -> bool:
    """Send installation notification with launch action."""
    action = 'launch' if desktop_path else None
    return notify(
        'App Dir Launcher',
        f'{name} {version} installed',
        action=action,
        action_label='Launch',
    )


def notify_uninstall(name: str, version: str) -> bool:
    """Send uninstallation notification."""
    return notify('App Dir Launcher', f'{name} {version} uninstalled')


def notify_error(message: str) -> bool:
    """Send error notification."""
    return notify('App Dir Launcher', f'Error: {message}')
