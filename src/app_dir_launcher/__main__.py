"""Main entry point for app-dir-launcher."""

import argparse
import logging
import os
import sys
from pathlib import Path

from .config import Config
from .daemon import Daemon


def setup_logging(test_mode: bool = False) -> None:
    level = logging.DEBUG if test_mode else logging.INFO
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers = [handler]


def install_service() -> int:
    import subprocess
    from importlib.resources import files

    service_content = (
        files('app_dir_launcher')
        .joinpath('data/app-dir-launcher.service')
        .read_text(encoding='utf-8')
    )
    service_dir = Path.home() / '.config' / 'systemd' / 'user'
    service_dir.mkdir(parents=True, exist_ok=True)
    service_file = service_dir / 'app-dir-launcher.service'
    service_file.write_text(service_content)
    subprocess.run(['systemctl', '--user', 'daemon-reload'], check=True)
    subprocess.run(
        ['systemctl', '--user', 'enable', '--now', 'app-dir-launcher.service'], check=True
    )
    print('Service installed and started')
    return 0


def run_wizard_install(appimage_path: Path) -> int:
    from .wizard import run_install_wizard

    return run_install_wizard(appimage_path)


def run_wizard_uninstall(desktop_path: Path, original_symlink: Path | None = None) -> int:
    from .wizard import run_uninstall_wizard

    return run_uninstall_wizard(desktop_path, original_symlink)


def main() -> int:
    parser = argparse.ArgumentParser(
        description='App Dir Launcher - Monitors ~/Applications for AppImages'
    )
    parser.add_argument(
        '--test-mode', action='store_true', help='Run in test mode using test/home as $HOME'
    )
    parser.add_argument('--once', action='store_true', help='Scan once and exit (for testing)')
    parser.add_argument(
        '--install-service', action='store_true', help='Install and enable systemd user service'
    )
    parser.add_argument('--wizard-install', type=Path, help='Launch install wizard for AppImage')
    parser.add_argument(
        '--wizard-uninstall', type=Path, help='Launch uninstall wizard for desktop file'
    )
    parser.add_argument(
        '--original-symlink',
        type=Path,
        help='Original symlink path for uninstall cancel recreation',
    )
    args = parser.parse_args()

    if args.install_service:
        return install_service()

    if args.wizard_install:
        return run_wizard_install(args.wizard_install)

    if args.wizard_uninstall:
        return run_wizard_uninstall(args.wizard_uninstall, args.original_symlink)

    test_mode = args.test_mode or os.environ.get('APP_DIR_LAUNCHER_TEST_MODE') == '1'

    if test_mode:
        test_home = Path(__file__).parent.parent.parent / 'test' / 'home'
        os.environ['HOME'] = str(test_home)
        setup_logging(test_mode=True)
        config = Config.load()
        daemon = Daemon(config, test_mode=True)
        if args.once:
            daemon.run_once()
        else:
            import asyncio

            asyncio.run(daemon.start())
    else:
        setup_logging()
        config = Config.load()
        daemon = Daemon(config)
        if args.once:
            daemon.run_once()
        else:
            import asyncio

            asyncio.run(daemon.start())
    return 0


if __name__ == '__main__':
    sys.exit(main())
