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
    assert 'test -x "$ffmpeg_executable"' in verifier
    assert "codesign --verify --deep --strict" in verifier
    assert 'hdiutil verify "$dmg_path"' in verifier
    assert "-noverify" in verifier
    assert 'MUSIC_DNA_AGENT_SKIP_BROWSER=1' in verifier
    assert '"$service_url/_stcore/health"' in verifier


def test_ci_builds_and_verifies_native_ffmpeg_before_tag_packaging() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()

    assert "ffmpeg:" in workflow
    assert "macos-15-intel" in workflow
    assert "macos-15" in workflow
    assert "windows-latest" in workflow
    assert "build-macos.sh" in workflow
    assert "build-windows-msys2.sh" in workflow
    assert "verify_binary.py" in workflow
    assert "Download verified native FFmpeg" in workflow
    assert "MUSIC_DNA_REQUIRE_BUNDLED_FFMPEG" in workflow
    assert "MUSIC_DNA_REQUIRE_PRODUCTION_CONFIG" in workflow


def test_ffmpeg_only_dispatch_cannot_continue_to_installer_build() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()

    assert "mode:" in workflow
    assert "- ffmpeg-only" in workflow
    assert "inputs.mode != 'ffmpeg-only'" in workflow
    assert "--report" in workflow
    assert "verification-report.json" in workflow
    assert "packaging/ffmpeg/PROVENANCE.md" in workflow
    assert "packaging/ffmpeg/licenses/" in workflow


def test_full_dispatch_and_existing_events_keep_installer_flow() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()

    assert "default: full" in workflow
    assert "push:" in workflow
    assert "pull_request:" in workflow
    assert "Build Windows installer" in workflow
    assert "Build macOS DMG" in workflow
    assert "startsWith(github.ref, 'refs/tags/v')" in workflow


def test_native_ffmpeg_toolchains_are_explicit_and_preflighted() -> None:
    workflow = (PROJECT_ROOT / ".github" / "workflows" / "ci.yml").read_text()
    macos = (PROJECT_ROOT / "packaging" / "ffmpeg" / "build-macos.sh").read_text()
    windows = (
        PROJECT_ROOT / "packaging" / "ffmpeg" / "build-windows-msys2.sh"
    ).read_text()

    assert "Install Intel FFmpeg assembler" in workflow
    assert "matrix.architecture == 'x86_64'" in workflow
    assert "brew install nasm" in workflow
    assert "mingw-w64-x86_64-python" in workflow
    assert "mingw-w64-x86_64-nasm" in workflow
    assert "mingw-w64-x86_64-binutils" in workflow
    assert "pkg-config --version" in macos
    assert "python3 --version" in macos
    assert "nasm -v" in macos
    assert '"$mingw_tool" --version' in windows
    assert "which \"$mingw_tool\"" in windows
    assert "/mingw64/bin/*" in windows
    assert "for mingw_tool in gcc ar ranlib strip" in windows
    assert "x86_64-w64-mingw32-ar" not in windows
    assert "x86_64-w64-mingw32-ranlib" not in windows
    assert "x86_64-w64-mingw32-strip" not in windows
    assert "python --version" in windows
    assert "which python" in windows
    assert "pkg-config --version" in windows
    assert "nasm -v" in windows


def test_windows_lame_build_is_library_only_and_verified_before_ffmpeg() -> None:
    windows = (
        PROJECT_ROOT / "packaging" / "ffmpeg" / "build-windows-msys2.sh"
    ).read_text(encoding="utf-8")
    macos = (
        PROJECT_ROOT / "packaging" / "ffmpeg" / "build-macos.sh"
    ).read_text(encoding="utf-8")

    assert "--disable-frontend" in windows
    assert "--disable-frontend" not in macos
    assert 'lame_static_library="$prefix/lib/libmp3lame.a"' in windows
    assert 'lame_header="$prefix/include/lame/lame.h"' in windows
    assert "LAME_LIBRARY=$lame_static_library" in windows
    assert "LAME_HEADER=$lame_header" in windows
    assert "LAME pkg-config directory was not installed" not in windows
    assert 'PKG_CONFIG_PATH="$prefix/lib/pkgconfig"' not in windows
    assert "lame.exe" not in windows
    assert "--enable-libmp3lame" in windows
    assert "--cross-prefix=x86_64-w64-mingw32-" in windows
    assert "--ar=ar" in windows
    assert "--ranlib=ranlib" in windows
    assert "--strip=strip" in windows
    assert "--ar=ar" not in macos
    assert "--ranlib=ranlib" not in macos
    assert "--strip=strip" not in macos
    assert '--extra-cflags="-O2 -I$prefix/include"' in windows
    assert '--extra-ldflags="-L$prefix/lib"' in windows
    assert 'tail -n 80 "ffbuild/config.log"' in windows
    assert 'readonly LAME_VERSION="3.100"' in windows
    assert (
        'readonly LAME_SHA256="ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e"'
        in windows
    )
    assert "--enable-gpl" not in windows
    assert "--enable-nonfree" not in windows


def test_windows_release_verifier_checks_config_ffmpeg_and_version() -> None:
    verifier = (
        PROJECT_ROOT / "packaging" / "verify-windows-release.ps1"
    ).read_text(encoding="utf-8")

    assert "Music-DNA-Agent-v0.3.0-beta.1-windows-x64.exe" in verifier
    assert "verify_release_config.py" in verifier
    assert "verify_binary.py" in verifier
    assert "ffmpeg.exe" in verifier
    assert 'ExpectedVersion = "0.3.0"' in verifier


def test_release_bundle_includes_ffmpeg_license_materials() -> None:
    spec = (PROJECT_ROOT / "packaging" / "music-dna-agent.spec").read_text()
    license_dir = PROJECT_ROOT / "packaging" / "ffmpeg" / "licenses"

    assert '("packaging/ffmpeg/licenses", "resources/ffmpeg/licenses")' in spec
    for name in (
        "COPYING.LGPLv2.1",
        "LAME_LICENSE.txt",
        "THIRD_PARTY_NOTICES.md",
        "SOURCE_INFO.md",
    ):
        assert (license_dir / name).is_file()
