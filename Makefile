.PHONY: test lint format run install-service clean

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

install-service:
	mkdir -p ~/.config/systemd/user
	cp systemd/app-dir-launcher.service ~/.config/systemd/user/
	systemctl --user daemon-reload
	systemctl --user enable --now app-dir-launcher.service

clean:
	rm -rf ~/.local/share/appimages ~/.local/share/applications/*-*.desktop ~/Applications/*-*.desktop
	rm -rf /tmp/app-dir-launcher-*

.DEFAULT_GOAL := test