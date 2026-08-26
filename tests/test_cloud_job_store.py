"""Persistent cloud job reference tests."""

import json
from pathlib import Path

from music_dna_agent.cloud_job_store import CloudJobReference, CloudJobStore


def _reference(source_hash: str = "a" * 64, status: str = "running") -> CloudJobReference:
    return CloudJobReference(
        source_audio_hash=source_hash,
        job_id="job-id",
        request_id="request-id",
        status=status,
        created_at="2026-08-25T10:00:00+08:00",
        updated_at="2026-08-25T10:01:00+08:00",
    )


def test_store_creates_updates_and_reloads_after_restart(tmp_path: Path) -> None:
    path = tmp_path / "cloud_jobs.json"
    assert CloudJobStore(path).save(_reference())

    reopened = CloudJobStore(path)
    assert reopened.get("a" * 64) == _reference()
    updated = reopened.update_status(
        "a" * 64, "completed", updated_at="2026-08-25T10:02:00+08:00"
    )

    assert updated and updated.status == "completed"
    assert CloudJobStore(path).get("a" * 64) == updated
    assert oct(path.stat().st_mode & 0o777) == "0o600"


def test_corrupted_store_is_ignored_and_can_be_replaced(tmp_path: Path) -> None:
    path = tmp_path / "cloud_jobs.json"
    path.write_text("{broken secret-token", encoding="utf-8")
    store = CloudJobStore(path)

    assert store.get("a" * 64) is None
    assert store.save(_reference())
    assert store.get("a" * 64) == _reference()


def test_different_source_hashes_are_isolated_and_no_secret_fields_are_stored(
    tmp_path: Path,
) -> None:
    path = tmp_path / "cloud_jobs.json"
    store = CloudJobStore(path)
    store.save(_reference("a" * 64))
    store.save(_reference("b" * 64, "completed"))

    assert store.get("a" * 64).status == "running"
    assert store.get("b" * 64).status == "completed"
    payload = json.loads(path.read_text(encoding="utf-8"))
    serialized = json.dumps(payload).lower()
    assert "api_key" not in serialized
    assert "token" not in serialized
    assert "audio_bytes" not in serialized
    assert "lyrics" not in serialized
