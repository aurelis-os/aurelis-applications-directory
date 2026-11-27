#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/aurelis-os/aurelis-applications-directory"
INSTALL_DIR="${HOME}/.local/share/aurelis-applications-directory"

echo "Installing aurelis-applications-directory system-wide from ${REPO_URL}..."

# Clone or update the repository
if [[ -d "${INSTALL_DIR}/.git" ]]; then
    echo "Repository already exists, updating..."
    git -C "${INSTALL_DIR}" pull
else
    echo "Cloning repository..."
    git clone "${REPO_URL}" "${INSTALL_DIR}"
fi

# Run make install (system-wide, requires sudo)
cd "${INSTALL_DIR}"
sudo make install

echo "System-wide installation complete!"
echo "The daemon will start automatically on next login for all users."
echo "To start it now for current user: systemctl --user start app-dir-launcher.service"