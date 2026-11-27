"""Tests for the packaged systemd unit."""

from importlib.resources import files


def test_unit_is_packaged_and_sane():
    text = files('app_dir_launcher').joinpath('data/app-dir-launcher.service').read_text()
    assert 'ExecStart=%h/.local/bin/app-dir-launcher' in text
    assert 'Restart=on-failure' in text
    assert 'ProtectHome' not in text
    assert 'PrivateTmp' not in text
    assert 'WantedBy=graphical-session.target' in text
