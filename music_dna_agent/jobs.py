"""In-process background analysis jobs that survive Streamlit page navigation."""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from music_dna_agent.audio_pipeline import UploadedAudioAnalysis, analyze_uploaded_audio

AnalysisInput = tuple[bytes, str, str]
BatchAnalyzer = Callable[[bytes, str, str], UploadedAudioAnalysis]


@dataclass
class AnalysisJob:
    """Mutable state for one background batch."""

    job_id: str
    file_names: list[str]
    status: str = "queued"
    completed_files: int = 0
    current_file: str = ""
    percent: float = 0.0
    stage: str = "queued"
    started_at: float = 0.0
    estimated_seconds: float = 30.0
    results: list[UploadedAudioAnalysis] = field(default_factory=list)
    error: str = ""
    future: Future[list[UploadedAudioAnalysis]] | None = field(default=None, repr=False)

    def live_percent(self) -> int:
        """Return a moving estimate while Whisper is inside one long blocking call."""
        value = self.percent
        if self.status == "running" and self.stage == "decoding" and self.started_at:
            elapsed = time.monotonic() - self.started_at
            value = max(value, 5 + min(19, elapsed / 30 * 19))
        elif self.status == "running" and self.stage == "transcribing" and self.started_at:
            elapsed = time.monotonic() - self.started_at
            value = max(value, 35 + min(43, elapsed / max(self.estimated_seconds, 1) * 43))
        return min(100, max(0, round(value)))

    def elapsed_seconds(self) -> int:
        return round(time.monotonic() - self.started_at) if self.started_at else 0

    def remaining_seconds(self) -> int:
        if self.status == "complete":
            return 0
        return max(0, round(self.estimated_seconds - self.elapsed_seconds()))


class AnalysisJobManager:
    """Run audio work outside Streamlit's page-render thread."""

    def __init__(self, max_workers: int = 1) -> None:
        self._executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="music-dna")
        self._jobs: dict[str, AnalysisJob] = {}
        self._lock = threading.Lock()

    def submit(
        self,
        inputs: list[AnalysisInput],
        analyzer: BatchAnalyzer | None = None,
    ) -> str:
        if not inputs:
            raise ValueError("At least one audio input is required.")
        job_id = uuid.uuid4().hex
        job = AnalysisJob(job_id=job_id, file_names=[item[1] for item in inputs])
        with self._lock:
            self._jobs[job_id] = job
        job.future = self._executor.submit(self._run, job_id, inputs, analyzer)
        return job_id

    def _run(
        self,
        job_id: str,
        inputs: list[AnalysisInput],
        analyzer: BatchAnalyzer | None,
    ) -> list[UploadedAudioAnalysis]:
        with self._lock:
            job = self._jobs[job_id]
            job.status = "running"
            job.stage = "decoding"
            job.started_at = time.monotonic()
        results: list[UploadedAudioAnalysis] = []
        try:
            for audio_bytes, file_name, accurate_lyrics in inputs:
                with self._lock:
                    self._jobs[job_id].current_file = file_name
                if analyzer:
                    result = analyzer(audio_bytes, file_name, accurate_lyrics)
                else:
                    result = _analyze_one(
                        audio_bytes,
                        file_name,
                        accurate_lyrics,
                        lambda percent, stage, estimate: self._update_progress(
                            job_id,
                            percent,
                            stage,
                            estimate,
                            len(results),
                            len(inputs),
                        ),
                    )
                results.append(result)
                with self._lock:
                    job = self._jobs[job_id]
                    job.completed_files = len(results)
                    job.percent = len(results) / len(inputs) * 100
            with self._lock:
                job = self._jobs[job_id]
                job.results = results
                job.status = "complete"
                job.stage = "complete"
                job.percent = 100
            return results
        except Exception as error:
            with self._lock:
                job = self._jobs[job_id]
                job.results = results
                job.status = "failed"
                job.stage = "failed"
                job.error = str(error)
            return results

    def get(self, job_id: str) -> AnalysisJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def _update_progress(
        self,
        job_id: str,
        file_percent: int,
        stage: str,
        estimate: float | None,
        completed_files: int,
        total_files: int,
    ) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.percent = (completed_files + file_percent / 100) / total_files * 100
            job.stage = stage
            if estimate:
                job.estimated_seconds = estimate * total_files


def _analyze_one(
    audio_bytes: bytes,
    file_name: str,
    accurate_lyrics: str,
    progress_callback,
) -> UploadedAudioAnalysis:
    return analyze_uploaded_audio(
        audio_bytes,
        file_name,
        accurate_lyrics=accurate_lyrics,
        progress_callback=progress_callback,
    )


JOB_MANAGER = AnalysisJobManager()
