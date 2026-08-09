"""Desktop entry point used by PyInstaller builds."""

from __future__ import annotations

import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path


def _application_root() -> Path:
    bundled_root = getattr(sys, "_MEIPASS", None)
    return Path(bundled_root) if bundled_root else Path(__file__).resolve().parent


def _available_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as candidate:
        candidate.bind(("127.0.0.1", 0))
        return int(candidate.getsockname()[1])


def _configured_port() -> int:
    configured = os.environ.get("MUSIC_DNA_AGENT_PORT")
    if not configured:
        return _available_port()
    port = int(configured)
    if not 1 <= port <= 65535:
        raise ValueError("MUSIC_DNA_AGENT_PORT must be between 1 and 65535")
    return port


def _write_service_url(url: str) -> None:
    destination = os.environ.get("MUSIC_DNA_AGENT_PORT_FILE")
    if destination:
        Path(destination).write_text(url, encoding="utf-8")


def _open_when_ready(url: str, timeout_seconds: int = 45) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/_stcore/health", timeout=1) as response:
                if response.status == 200:
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(0.25)


def main() -> None:
    """Start the local Streamlit server and open the default browser."""
    from streamlit.web import cli as streamlit_cli

    app_path = _application_root() / "app.py"
    if not app_path.exists():
        raise FileNotFoundError(f"Application entry point was not bundled: {app_path}")
    port = _configured_port()
    url = f"http://127.0.0.1:{port}"
    _write_service_url(url)
    if os.environ.get("MUSIC_DNA_AGENT_SKIP_BROWSER") != "1":
        threading.Thread(target=_open_when_ready, args=(url,), daemon=True).start()
    sys.argv = [
        "streamlit",
        "run",
        str(app_path),
        "--server.address=127.0.0.1",
        f"--server.port={port}",
        "--server.headless=true",
        "--global.developmentMode=false",
        "--browser.gatherUsageStats=false",
    ]
    raise SystemExit(streamlit_cli.main())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
