"""Create the public, non-secret Desktop release configuration."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from music_dna_agent.release_config import PRODUCTION_GATEWAY_URL, validated_production_url


def write_release_config(gateway_url: str, output: Path) -> Path:
    validated_url = validated_production_url(gateway_url)
    if validated_url != PRODUCTION_GATEWAY_URL:
        raise ValueError(
            f"Production Gateway URL must be the approved endpoint: {PRODUCTION_GATEWAY_URL}"
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps({"gateway_url": validated_url}, indent=2) + "\n",
        encoding="utf-8",
    )
    return output


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gateway-url", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        write_release_config(args.gateway_url, args.output)
    except ValueError as error:
        raise SystemExit(str(error)) from None


if __name__ == "__main__":
    main()
