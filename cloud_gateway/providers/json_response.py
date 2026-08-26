"""Small shared helpers for strict JSON-only provider responses."""

from __future__ import annotations

import json
import re
from typing import Any


def strip_json_fence(text: str) -> str:
    """Remove one optional Markdown JSON fence without accepting surrounding prose."""
    value = text.strip()
    match = re.fullmatch(
        r"```(?:json)?\s*(.*?)\s*```",
        value,
        flags=re.DOTALL | re.IGNORECASE,
    )
    return match.group(1).strip() if match else value


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse one JSON object; callers own their domain-level schema validation."""
    parsed = json.loads(strip_json_fence(text))
    if not isinstance(parsed, dict):
        raise ValueError("Provider response must be a JSON object.")
    return parsed
