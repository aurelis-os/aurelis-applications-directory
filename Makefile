.PHONY: test lint format run launch-test install uninstall

test:
	python -m pytest src/tests -v

lint:
	python -m ruff check src

format:
	python -m ruff format src

run:
	HOME=$(CURDIR)/test/home $(CURDIR)/.venv/bin/python -c "import sys; sys.path.insert(0, '$(CURDIR)/src'); import app_dir_launcher.__main__; app_dir_launcher.__main__.main()" --test-mode

launch-test:
	HOME=$(CURDIR)/test/home $(CURDIR)/.venv/bin/python -m app_dir_launcher.appimage_launch $(APPIMAGE)

VENV := $(HOME)/.local/share/app-dir-launcher/venv
BIN := $(HOME)/.local/bin

install:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install .
	mkdir -p $(BIN)
	ln -sf $(VENV)/bin/app-dir-launcher $(BIN)/app-dir-launcher
	ln -sf $(VENV)/bin/appimage-launch $(BIN)/appimage-launch
	$(BIN)/app-dir-launcher --install-service

uninstall:
	systemctl --user disable --now app-dir-launcher.service 2>/dev/null || true
	rm -f $(HOME)/.config/systemd/user/app-dir-launcher.service
	systemctl --user daemon-reload 2>/dev/null || true
	rm -f $(BIN)/app-dir-launcher $(BIN)/appimage-launch
	rm -rf $(HOME)/.local/share/app-dir-launcher/venv

.DEFAULT_GOAL := test