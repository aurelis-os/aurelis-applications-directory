#!/usr/bin/env bash
set -euo pipefail

SRC_DIR="${HOME}/.local/share/aurelis-applications-directory"

if [[ -f "${SRC_DIR}/Makefile" ]]; then
    make -C "${SRC_DIR}" uninstall
    rm -rf "${SRC_DIR}"
else
    echo "Source directory not found: ${SRC_DIR}; nothing to uninstall."
fi
echo "Uninstalled. Your installed AppImages in ~/.local/share/appimages were NOT touched."