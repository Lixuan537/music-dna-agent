"""Tests for page-independent background analysis jobs."""

from types import SimpleNamespace

import pytest

from music_dna_agent.jobs import AnalysisJob, AnalysisJobManager


def test_background_job_finishes_after_submission() -> None:
    manager = AnalysisJobManager(max_workers=1)

    def fake_analyzer(audio: bytes, name: str, lyrics: str) -> SimpleNamespace:
        return SimpleNamespace(file_name=name, reference_lyrics=lyrics, byte_count=len(audio))

    job_id = manager.submit([(b"audio", "song.mp3", "准确歌词")], analyzer=fake_analyzer)
    job = manager.get(job_id)
    assert job is not None
    assert job.future is not None
    job.future.result(timeout=2)

    finished = manager.get(job_id)
    assert finished is not None
    assert finished.status == "complete"
    assert finished.stage == "complete"
    assert finished.live_percent() == 100
    assert finished.remaining_seconds() == 0
    assert finished.completed_files == 1
    assert finished.results[0].reference_lyrics == "准确歌词"


def test_background_job_records_failure_without_crashing_ui() -> None:
    manager = AnalysisJobManager(max_workers=1)

    def failing_analyzer(_: bytes, __: str, ___: str) -> SimpleNamespace:
        raise RuntimeError("decoder failed")

    job_id = manager.submit([(b"audio", "bad.mp3", "")], analyzer=failing_analyzer)
    job = manager.get(job_id)
    assert job is not None and job.future is not None
    job.future.result(timeout=2)

    failed = manager.get(job_id)
    assert failed is not None
    assert failed.status == "failed"
    assert "decoder failed" in failed.error


def test_background_job_rejects_empty_batches() -> None:
    manager = AnalysisJobManager(max_workers=1)

    with pytest.raises(ValueError, match="At least one"):
        manager.submit([])
    assert manager.get("missing") is None


def test_running_job_exposes_moving_percent_and_eta(monkeypatch) -> None:
    monkeypatch.setattr("music_dna_agent.jobs.time.monotonic", lambda: 50.0)
    job = AnalysisJob(
        job_id="job",
        file_names=["song.mp3"],
        status="running",
        percent=35,
        stage="transcribing",
        started_at=10.0,
        estimated_seconds=100.0,
    )

    assert 35 < job.live_percent() < 78
    assert job.elapsed_seconds() == 40
    assert job.remaining_seconds() > 0

    job.stage = "decoding"
    job.started_at = 35.0
    job.percent = 5
    assert 5 < job.live_percent() < 24


def test_manager_maps_file_progress_to_batch_progress() -> None:
    manager = AnalysisJobManager(max_workers=1)
    manager._jobs["job"] = AnalysisJob(job_id="job", file_names=["a.mp3", "b.mp3"])

    manager._update_progress("job", 50, "transcribing", 40.0, 1, 2)

    job = manager.get("job")
    assert job is not None
    assert job.percent == 75
    assert job.stage == "transcribing"
    assert job.estimated_seconds == 80
