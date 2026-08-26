"""Public release configuration kept separate from user secrets."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

DEVELOPMENT_GATEWAY_URL = "http://127.0.0.1:8765"
RELEASE_CONFIG_FILENAME = "release-config.json"
PRODUCTION_GATEWAY_URL = "https://api.musicdnaai.com"
_PUBLIC_HOSTNAME = re.compile(
    r"^(?=.{1,253}\.?$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\.?$",
    re.IGNORECASE,
)


def _application_root() -> Path:
    bundled_root = getattr(sys, "_MEIPASS", None)
    return Path(bundled_root) if bundled_root else Path(__file__).resolve().parents[1]


def validated_production_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        return ""
    candidate = value.strip().rstrip("/")
    parsed = urlparse(candidate)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return ""
    if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        return ""
    hostname = parsed.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return ""
    try:
        address = ipaddress.ip_address(hostname)
    except ValueError:
        if not _PUBLIC_HOSTNAME.fullmatch(hostname):
            return ""
    else:
        if not address.is_global:
            return ""
    return candidate


def production_gateway_url(config_path: Path | None = None) -> str:
    """Read the public HTTPS Gateway URL bundled with a release installer."""
    path = config_path or _application_root() / RELEASE_CONFIG_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return validated_production_url(payload.get("gateway_url"))


def gateway_url(config_path: Path | None = None) -> str:
    """Resolve development override, then bundled production URL, then localhost."""
    override = os.environ.get("MUSIC_DNA_GATEWAY_URL", "").strip()
    if override:
        return override.rstrip("/")
    return production_gateway_url(config_path) or DEVELOPMENT_GATEWAY_URL
