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


def test_ci_verifies_macos_installer_before_upload() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    verifier = (PROJECT_ROOT / "packaging" / "verify-macos-release.sh").read_text()

    assert "Verify macOS installer contents" in workflow
    assert "verify-macos-release.sh release/*.dmg" in workflow
    assert 'test -L "$applications_link"' in verifier
    assert "codesign --verify --deep --strict" in verifier
