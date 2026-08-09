"""Tests for desktop launcher coordination."""

import importlib.util
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LAUNCHER_PATH = PROJECT_ROOT / "desktop_launcher.py"
SPEC = importlib.util.spec_from_file_location("desktop_launcher", LAUNCHER_PATH)
assert SPEC is not None and SPEC.loader is not None
desktop_launcher = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(desktop_launcher)


def test_configured_port_uses_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_PORT", "18501")

    assert desktop_launcher._configured_port() == 18501


def test_configured_port_rejects_invalid_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_PORT", "70000")

    with pytest.raises(ValueError, match="between 1 and 65535"):
        desktop_launcher._configured_port()


def test_write_service_url_for_native_launcher(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    destination = tmp_path / "service.url"
    monkeypatch.setenv("MUSIC_DNA_AGENT_PORT_FILE", str(destination))

    desktop_launcher._write_service_url("http://127.0.0.1:18501")

    assert destination.read_text() == "http://127.0.0.1:18501"
