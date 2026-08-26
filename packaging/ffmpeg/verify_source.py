"""Fail closed when a pinned source archive checksum changes."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_source(path: Path, expected_sha256: str) -> None:
    if not path.is_file():
        raise ValueError(f"Pinned source archive is missing: {path}")
    actual = sha256_file(path)
    if actual != expected_sha256.lower():
        raise ValueError(f"Source checksum mismatch for {path.name}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("expected_sha256")
    args = parser.parse_args()
    try:
        verify_source(args.path, args.expected_sha256)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    print(f"Verified pinned source: {args.path.name}")


if __name__ == "__main__":
    main()
