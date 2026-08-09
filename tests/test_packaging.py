"""Regression checks for desktop installer configuration."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_macos_dmg_contains_drag_install_targets() -> None:
    script = (PROJECT_ROOT / "packaging" / "create-dmg.sh").read_text()
    guide = PROJECT_ROOT / "packaging" / "MAC_INSTALLATION.txt"

    assert 'ln -s /Applications "$staging_dir/Applications"' in script
    assert "MAC_INSTALLATION.txt" in script
    assert "Resource busy" in script
    assert guide.exists()
    assert "Privacy & Security" in guide.read_text()


def test_macos_bundle_adds_native_control_window() -> None:
    installer = (PROJECT_ROOT / "packaging" / "install-macos-control-window.sh").read_text()
    controller = (PROJECT_ROOT / "packaging" / "macos-control-window.m").read_text()

    assert "xcrun clang" in installer
    assert 'Music DNA Agent Server"' in installer
    assert "applicationShouldHandleReopen" in controller
    assert "打开页面 / Open Page" in controller
    assert "退出 / Quit" in controller


def test_ci_verifies_macos_installer_before_upload() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    verifier = (PROJECT_ROOT / "packaging" / "verify-macos-release.sh").read_text()

    assert "Verify macOS installer contents" in workflow
    assert "verify-macos-release.sh release/*.dmg" in workflow
    assert 'test -L "$applications_link"' in verifier
    assert 'test -x "$server_executable"' in verifier
    assert "codesign --verify --deep --strict" in verifier
    assert 'hdiutil verify "$dmg_path"' in verifier
    assert "-noverify" in verifier
    assert 'MUSIC_DNA_AGENT_SKIP_BROWSER=1' in verifier
    assert '"$service_url/_stcore/health"' in verifier
