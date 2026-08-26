"""Small, non-secret local index for recovering Gateway analysis jobs."""

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path

HASH_PATTERN = re.compile(r"^[a-f0-9]{64}$")
VALID_STATUSES = {"pending", "running", "completed", "failed", "expired"}


@dataclass(frozen=True)
class CloudJobReference:
    source_audio_hash: str
    job_id: str
    request_id: str
    status: str
    created_at: str
    updated_at: str

    def __post_init__(self) -> None:
        if not HASH_PATTERN.fullmatch(self.source_audio_hash):
            raise ValueError("Invalid source audio hash.")
        if not self.job_id or not self.request_id:
            raise ValueError("Job and request identifiers are required.")
        if self.status not in VALID_STATUSES:
            raise ValueError("Invalid cloud job status.")
        datetime.fromisoformat(self.created_at)
        datetime.fromisoformat(self.updated_at)


class CloudJobStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self, source_audio_hash: str) -> CloudJobReference | None:
        return self._load().get(source_audio_hash)

    def save(self, reference: CloudJobReference) -> bool:
        references = self._load()
        references[reference.source_audio_hash] = reference
        return self._write(references)

    def update_status(
        self, source_audio_hash: str, status: str, *, updated_at: str
    ) -> CloudJobReference | None:
        current = self.get(source_audio_hash)
        if current is None:
            return None
        updated = replace(current, status=status, updated_at=updated_at)
        self.save(updated)
        return updated

    def remove(self, source_audio_hash: str) -> bool:
        references = self._load()
        if source_audio_hash not in references:
            return False
        references.pop(source_audio_hash)
        return self._write(references)

    def _load(self) -> dict[str, CloudJobReference]:
        if not self.path.exists():
            return {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != 1:
                return {}
            items = raw.get("references", {})
            if not isinstance(items, dict):
                return {}
            references: dict[str, CloudJobReference] = {}
            for source_hash, value in items.items():
                if not isinstance(value, dict):
                    continue
                reference = CloudJobReference(**value)
                if reference.source_audio_hash == source_hash:
                    references[source_hash] = reference
            return references
        except (OSError, ValueError, TypeError, KeyError):
            return {}

    def _write(self, references: dict[str, CloudJobReference]) -> bool:
        temporary_path = self.path.with_name(f".{self.path.name}.{uuid.uuid4().hex}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "references": {
                            source_hash: asdict(reference)
                            for source_hash, reference in references.items()
                        },
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
            os.chmod(temporary_path, 0o600)
            os.replace(temporary_path, self.path)
            return True
        except OSError:
            temporary_path.unlink(missing_ok=True)
            return False
