"""AppImage installer - extracts and integrates AppImages."""

import logging
from pathlib import Path

from .config import Config
from .operations import InstallOperations
from .utils import notify

logger = logging.getLogger(__name__)


class AppImageInstaller:
    def __init__(self, config: Config):
        self.config = config
        self._operations = InstallOperations(config)

    async def install(self, appimage_path: Path) -> bool:
        success, manifest_info = self._operations.install(appimage_path)
        if success and manifest_info:
            notify(
                'App Dir Launcher',
                f'{manifest_info["name"]} {manifest_info["version"]} installed',
                action='launch',
                action_label='Launch',
            )
        elif not success:
            notify('App Dir Launcher', f'Failed to install {appimage_path.name}')
        return success
