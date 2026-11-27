#!/usr/bin/env bash
set -euo pipefail

INSTALL_DIR="${HOME}/.local/share/aurelis-applications-directory"

echo "Uninstalling aurelis-applications-directory system-wide..."

if [[ ! -d "${INSTALL_DIR}" ]]; then
    echo "Installation directory not found: ${INSTALL_DIR}"
    echo "Nothing to uninstall."
    exit 0
fi

cd "${INSTALL_DIR}"
sudo make uninstall

# Remove the installation directory
rm -rf "${INSTALL_DIR}"

echo "System-wide uninstallation complete!"