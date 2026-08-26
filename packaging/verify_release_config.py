"""Verify that a packaged Desktop build targets the approved public Gateway."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from music_dna_agent.release_config import PRODUCTION_GATEWAY_URL, validated_production_url


def find_release_config(artifact_root: Path) -> Path:
    if artifact_root.is_file() and artifact_root.name == "release-config.json":
        return artifact_root
    candidates = sorted(artifact_root.rglob("release-config.json"))
    if len(candidates) != 1:
        raise ValueError(
            f"Expected exactly one packaged release-config.json, found {len(candidates)}."
        )
    return candidates[0]


def verify_release_config(
    artifact_root: Path, expected_url: str = PRODUCTION_GATEWAY_URL
) -> Path:
    approved_url = validated_production_url(expected_url)
    if approved_url != PRODUCTION_GATEWAY_URL:
        raise ValueError("Expected Gateway URL is not the approved production endpoint.")
    config_path = find_release_config(artifact_root)
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as error:
        raise ValueError("Packaged release configuration is invalid JSON.") from error
    if not isinstance(payload, dict) or set(payload) != {"gateway_url"}:
        raise ValueError("Packaged release configuration must contain only gateway_url.")
    if validated_production_url(payload["gateway_url"]) != approved_url:
        raise ValueError("Packaged release configuration does not target production.")
    return config_path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("artifact_root", type=Path)
    parser.add_argument("--expected-url", default=PRODUCTION_GATEWAY_URL)
    args = parser.parse_args()
    verified = verify_release_config(args.artifact_root, args.expected_url)
    print(f"Verified production release config: {verified}")


if __name__ == "__main__":
    main()
