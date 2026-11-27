#!/usr/bin/env bash
set -euo pipefail

REPO_URL="https://github.com/aurelis-os/aurelis-applications-directory"
REF="${APP_DIR_LAUNCHER_REF:-main}"   # set to a tag or commit to pin a version
SRC_DIR="${HOME}/.local/share/aurelis-applications-directory"

echo "Installing app-dir-launcher for user ${USER} (ref: ${REF})..."

if [[ -d "${SRC_DIR}/.git" ]]; then
    git -C "${SRC_DIR}" fetch --tags --quiet origin
else
    git clone --quiet "${REPO_URL}" "${SRC_DIR}"
fi
git -C "${SRC_DIR}" checkout --quiet "${REF}"
if git -C "${SRC_DIR}" symbolic-ref --quiet HEAD >/dev/null; then
    git -C "${SRC_DIR}" pull --quiet --ff-only
fi

make -C "${SRC_DIR}" install

echo "Installed. The service starts with your graphical session."
echo "Start it now with: systemctl --user start app-dir-launcher.service"