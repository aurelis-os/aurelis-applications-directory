"""AppImage uninstaller - removes installed AppImages based on manifest."""

import logging
from pathlib import Path

from .config import Config
from .operations import UninstallOperations
from .utils import notify

logger = logging.getLogger(__name__)


class AppImageUninstaller:
    def __init__(self, config: Config):
        self.config = config
        self._operations = UninstallOperations(config)

    async def uninstall(self, desktop_path: Path) -> bool:
        success, app_info = self._operations.uninstall(desktop_path)
        if success and app_info:
            notify('App Dir Launcher', f'{app_info["name"]} {app_info["version"]} uninstalled')
        return success

    def _find_manifest(self, name: str):
        """Backward compatibility for daemon.py"""
        return self._operations._find_manifest(name)

    def find_manifest_by_link_name(self, link_name: str):
        return self._operations.find_manifest_by_link_name(link_name)

    def desktop_path_for(self, manifest):
        return self._operations.desktop_path_for(manifest)
