.PHONY: test lint format run install uninstall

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

install:
	sudo pip install .
	sudo mkdir -p /etc/systemd/user
	sudo cp systemd/app-dir-launcher.service /etc/systemd/user/
	sudo systemctl daemon-reload
	sudo systemctl --global enable app-dir-launcher.service

uninstall:
	sudo systemctl --global disable app-dir-launcher.service 2>/dev/null || true
	sudo rm -f /etc/systemd/user/app-dir-launcher.service
	sudo systemctl daemon-reload
	sudo pip uninstall -y app-dir-launcher

.DEFAULT_GOAL := test