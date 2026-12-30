"""Smoke tests for a clean installation and the local bookmark."""

import importlib.util
import os
import plistlib
import socket
import subprocess
import time
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def launcher(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("launcher", Path(__file__).parents[1] / "start.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "HOME", tmp_path)
    monkeypatch.setattr(mod, "STATE", tmp_path / "state")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return mod


def test_loopback_bookmark(launcher, tmp_path):
    with socket.socket() as sock:
        sock.bind((launcher.ADDRESS, 0))
        launcher.PORT = sock.getsockname()[1]
    cmd = launcher.command()
    assert "--server.address=127.0.0.1" in cmd
    assert not launcher.ready()
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    proc = subprocess.Popen(cmd, cwd=launcher.APP, env=env)
    try:
        for _ in range(100):
            if launcher.ready():
                break
            assert proc.poll() is None
            time.sleep(0.2)
        assert launcher.ready()
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=15)


def test_startup_registration_is_per_user(launcher, tmp_path, monkeypatch):
    run = Mock(return_value=Mock(returncode=1))
    monkeypatch.setattr(launcher.subprocess, "run", run)
    monkeypatch.setattr(launcher.os, "getuid", lambda: 1234, raising=False)
    monkeypatch.setattr(launcher.platform, "system", lambda: "Darwin")
    launcher.install()
    agent = tmp_path / "Library/LaunchAgents/com.garmin.dashboard.server.plist"
    entry = plistlib.loads(agent.read_bytes())
    assert entry["ProgramArguments"] == launcher.command()
    assert entry["RunAtLoad"] and entry["Umask"] == 0o077
    assert not any("password" in arg.lower() for arg in entry["ProgramArguments"])
    monkeypatch.setattr(launcher.platform, "system", lambda: "Linux")
    launcher.install()
    desktop = tmp_path / ".config/autostart/garmin-dashboard.desktop"
    assert "--serve" in desktop.read_text()
    monkeypatch.setattr(launcher.platform, "system", lambda: "Windows")
    assert launcher.login_command()[0].endswith("pythonw.exe")
    assert launcher.login_command()[-1] == "--serve"
