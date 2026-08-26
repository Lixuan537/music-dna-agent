"""Release metadata and public Gateway configuration tests."""

from __future__ import annotations

import json
import re
import runpy
from pathlib import Path

import pytest

from music_dna_agent import __version__
from music_dna_agent.release_config import (
    DEVELOPMENT_GATEWAY_URL,
    PRODUCTION_GATEWAY_URL,
    gateway_url,
    validated_production_url,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_gateway_url_prefers_explicit_development_override(
    tmp_path: Path, monkeypatch
) -> None:
    config = tmp_path / "release-config.json"
    config.write_text(json.dumps({"gateway_url": "https://api.example.com"}))
    monkeypatch.setenv("MUSIC_DNA_GATEWAY_URL", "http://127.0.0.1:9999/")

    assert gateway_url(config) == "http://127.0.0.1:9999"


def test_gateway_url_uses_bundled_https_production_config(tmp_path: Path, monkeypatch) -> None:
    config = tmp_path / "release-config.json"
    config.write_text(json.dumps({"gateway_url": "https://api.example.com/"}))
    monkeypatch.delenv("MUSIC_DNA_GATEWAY_URL", raising=False)

    assert gateway_url(config) == "https://api.example.com"


def test_invalid_or_missing_release_config_falls_back_to_localhost(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.delenv("MUSIC_DNA_GATEWAY_URL", raising=False)
    invalid = tmp_path / "release-config.json"
    invalid.write_text(json.dumps({"gateway_url": "http://public.example.com"}))

    assert gateway_url(invalid) == DEVELOPMENT_GATEWAY_URL
    assert gateway_url(tmp_path / "missing.json") == DEVELOPMENT_GATEWAY_URL


def test_release_config_writer_rejects_credentials_and_non_https() -> None:
    assert validated_production_url(f"{PRODUCTION_GATEWAY_URL}/") == PRODUCTION_GATEWAY_URL
    for invalid in (
        "http://api.example.com",
        "https://localhost",
        "https://127.0.0.1",
        "https://10.0.0.1",
        "https://172.16.0.1",
        "https://192.168.1.2",
        "https://user:password@api.example.com",
        "https://api.example.com?token=secret",
        "https://api.example.com#fragment",
    ):
        assert validated_production_url(invalid) == ""


def test_release_config_contains_only_approved_gateway_url(tmp_path: Path) -> None:
    writer = runpy.run_path(str(PROJECT_ROOT / "packaging" / "write_release_config.py"))
    output = tmp_path / "release-config.json"

    writer["write_release_config"](f"{PRODUCTION_GATEWAY_URL}/", output)

    assert json.loads(output.read_text(encoding="utf-8")) == {
        "gateway_url": PRODUCTION_GATEWAY_URL
    }


def test_packaged_release_config_verifier_requires_exact_production_url(tmp_path: Path) -> None:
    verifier = runpy.run_path(str(PROJECT_ROOT / "packaging" / "verify_release_config.py"))
    resources = tmp_path / "Music DNA Agent.app" / "Contents" / "Resources"
    resources.mkdir(parents=True)
    config = resources / "release-config.json"
    config.write_text(json.dumps({"gateway_url": PRODUCTION_GATEWAY_URL}), encoding="utf-8")

    assert verifier["verify_release_config"](tmp_path) == config

    config.write_text(
        json.dumps({"gateway_url": PRODUCTION_GATEWAY_URL, "invite_code": "forbidden"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="only gateway_url"):
        verifier["verify_release_config"](tmp_path)


def test_release_versions_are_consistent() -> None:
    pyproject = (PROJECT_ROOT / "pyproject.toml").read_text()
    spec = (PROJECT_ROOT / "packaging" / "music-dna-agent.spec").read_text()
    windows = (PROJECT_ROOT / "packaging" / "windows-installer.iss").read_text()
    ui = (PROJECT_ROOT / "music_dna_agent" / "ui.py").read_text()

    package_version = re.search(r'^version = "([^"]+)"$', pyproject, re.MULTILINE)
    assert package_version and package_version.group(1) == __version__ == "0.3.0b1"
    assert '"CFBundleShortVersionString": "0.3.0"' in spec
    assert '#define AppVersion "0.3.0"' in windows
    assert "V0.3 Beta 1" in ui


def test_tag_build_requires_public_url_and_audited_ffmpeg() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    spec = (PROJECT_ROOT / "packaging" / "music-dna-agent.spec").read_text()

    assert "MUSIC_DNA_PRODUCTION_GATEWAY_URL" in workflow
    assert "MUSIC_DNA_REQUIRE_BUNDLED_FFMPEG" in workflow
    assert "Release Gateway URL must be exactly" in spec
    assert "Missing audited bundled FFmpeg" in spec


def test_release_artifact_names_are_consistent() -> None:
    dmg = (PROJECT_ROOT / "packaging" / "create-dmg.sh").read_text()
    windows = (PROJECT_ROOT / "packaging" / "windows-installer.iss").read_text()
    install = (PROJECT_ROOT / "docs" / "INSTALL.md").read_text()
    expected = (
        "Music-DNA-Agent-v0.3.0-beta.1-macos-intel.dmg",
        "Music-DNA-Agent-v0.3.0-beta.1-macos-arm64.dmg",
        "Music-DNA-Agent-v0.3.0-beta.1-windows-x64.exe",
    )
    assert all(name in dmg + windows + install for name in expected)
