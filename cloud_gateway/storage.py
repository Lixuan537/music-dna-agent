"""SQLite persistence, authentication, quota and idempotency boundaries."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

from cloud_gateway.api_models import AnalysisJob, LyricGeneration, QuotaResponse
from cloud_gateway.config import GatewayConfig


class GatewayStorageError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class GatewayStorage:
    def __init__(self, config: GatewayConfig) -> None:
        self.config = config
        self.config.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.config.database_path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS installations (
                    id TEXT PRIMARY KEY, installation_uuid TEXT UNIQUE NOT NULL,
                    token_hash TEXT UNIQUE NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS daily_quota (
                    installation_id TEXT NOT NULL, quota_date TEXT NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0, reserved INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (installation_id, quota_date),
                    FOREIGN KEY (installation_id) REFERENCES installations(id)
                );
                CREATE TABLE IF NOT EXISTS analysis_jobs (
                    id TEXT PRIMARY KEY, installation_id TEXT NOT NULL, request_id TEXT NOT NULL,
                    audio_hash TEXT NOT NULL, source_audio_hash TEXT,
                    status TEXT NOT NULL, current_step TEXT NOT NULL,
                    audio_duration_seconds REAL, file_size_bytes INTEGER NOT NULL,
                    cache_hit INTEGER NOT NULL DEFAULT 0, provider TEXT NOT NULL,
                    audio_model TEXT, text_model TEXT, created_at TEXT NOT NULL,
                    started_at TEXT, completed_at TEXT, latency_ms INTEGER, error_type TEXT,
                    pipeline_version TEXT NOT NULL, result_json TEXT,
                    usage_json TEXT,
                    UNIQUE (installation_id, request_id),
                    FOREIGN KEY (installation_id) REFERENCES installations(id)
                );
                CREATE TABLE IF NOT EXISTS analysis_lyric_generations (
                    id TEXT PRIMARY KEY, analysis_job_id TEXT NOT NULL,
                    installation_id TEXT NOT NULL, request_id TEXT NOT NULL,
                    status TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
                    input_fingerprint TEXT NOT NULL, result_json TEXT, usage_json TEXT,
                    error_type TEXT, created_at TEXT NOT NULL, completed_at TEXT,
                    UNIQUE (installation_id, request_id),
                    FOREIGN KEY (analysis_job_id) REFERENCES analysis_jobs(id),
                    FOREIGN KEY (installation_id) REFERENCES installations(id)
                );
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(analysis_jobs)").fetchall()
            }
            if "usage_json" not in columns:
                connection.execute("ALTER TABLE analysis_jobs ADD COLUMN usage_json TEXT")
            if "source_audio_hash" not in columns:
                connection.execute("ALTER TABLE analysis_jobs ADD COLUMN source_audio_hash TEXT")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_analysis_jobs_source_lookup "
                "ON analysis_jobs (installation_id, source_audio_hash, status, created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_lyric_generation_job_lookup "
                "ON analysis_lyric_generations (installation_id, analysis_job_id, created_at)"
            )
            connection.commit()

    def _now(self) -> datetime:
        return datetime.now(self.config.timezone())

    def _quota_date(self) -> str:
        return self._now().date().isoformat()

    def register(self, installation_uuid: str, invite_code: str) -> tuple[str, str]:
        if self.config.invite_required and not self.config.invite_code:
            raise GatewayStorageError(
                "GATEWAY_NOT_CONFIGURED", "Gateway invite registration is not configured."
            )
        if self.config.invite_required and not secrets.compare_digest(
            invite_code, self.config.invite_code
        ):
            raise GatewayStorageError("INVALID_INVITE", "The invite code is invalid.")
        token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        installation_id = str(uuid.uuid4())
        with self._connect() as connection:
            existing = connection.execute(
                "SELECT id FROM installations WHERE installation_uuid = ?", (installation_uuid,)
            ).fetchone()
            if existing:
                connection.execute(
                    "UPDATE installations SET token_hash = ? WHERE id = ?",
                    (token_hash, existing["id"]),
                )
                installation_id = existing["id"]
            else:
                connection.execute(
                    "INSERT INTO installations VALUES (?, ?, ?, ?)",
                    (installation_id, installation_uuid, token_hash, self._now().isoformat()),
                )
            connection.commit()
        return installation_id, token

    def authenticate(self, token: str) -> str:
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT id FROM installations WHERE token_hash = ?", (token_hash,)
            ).fetchone()
        if not row:
            raise GatewayStorageError("UNAUTHORIZED_INSTALLATION", "Installation token is invalid.")
        return str(row["id"])

    def quota(self, installation_id: str) -> QuotaResponse:
        quota_date = self._quota_date()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT used, reserved FROM daily_quota "
                "WHERE installation_id = ? AND quota_date = ?",
                (installation_id, quota_date),
            ).fetchone()
        used, reserved = (int(row["used"]), int(row["reserved"])) if row else (0, 0)
        now = self._now()
        reset_at = datetime.combine(
            now.date() + timedelta(days=1), datetime.min.time(), self.config.timezone()
        )
        return QuotaResponse(
            limit=self.config.free_daily_analysis_limit,
            used=used,
            reserved=reserved,
            remaining=max(0, self.config.free_daily_analysis_limit - used - reserved),
            reset_at=reset_at,
        )

    def create_reserved_job(
        self,
        installation_id: str,
        *,
        request_id: str,
        audio_hash: str,
        source_audio_hash: str | None = None,
        file_size_bytes: int,
        audio_duration_seconds: float | None,
    ) -> tuple[AnalysisJob, bool]:
        if file_size_bytes > self.config.max_audio_size_bytes:
            raise GatewayStorageError(
                "AUDIO_TOO_LARGE",
                "Audio file exceeds the configured cloud analysis size limit.",
            )
        if (
            audio_duration_seconds
            and audio_duration_seconds > self.config.max_audio_duration_seconds
        ):
            raise GatewayStorageError(
                "AUDIO_TOO_LONG",
                "Audio duration exceeds the configured cloud analysis limit.",
            )
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM analysis_jobs WHERE installation_id = ? AND request_id = ?",
                (installation_id, request_id),
            ).fetchone()
            if existing:
                connection.commit()
                return self._job_from_row(existing), False
            quota_date = self._quota_date()
            connection.execute(
                "INSERT OR IGNORE INTO daily_quota (installation_id, quota_date) VALUES (?, ?)",
                (installation_id, quota_date),
            )
            quota = connection.execute(
                "SELECT used, reserved FROM daily_quota "
                "WHERE installation_id = ? AND quota_date = ?",
                (installation_id, quota_date),
            ).fetchone()
            if int(quota["used"]) + int(quota["reserved"]) >= self.config.free_daily_analysis_limit:
                connection.rollback()
                raise GatewayStorageError(
                    "DAILY_QUOTA_EXCEEDED", "Daily analysis quota has been reached."
                )
            connection.execute(
                "UPDATE daily_quota SET reserved = reserved + 1 "
                "WHERE installation_id = ? AND quota_date = ?",
                (installation_id, quota_date),
            )
            job_id = str(uuid.uuid4())
            now = self._now().isoformat()
            connection.execute(
                """INSERT INTO analysis_jobs (
                id, installation_id, request_id, audio_hash, source_audio_hash,
                status, current_step,
                audio_duration_seconds, file_size_bytes, provider, created_at, pipeline_version
                ) VALUES (?, ?, ?, ?, ?, 'pending', 'reserved', ?, ?, ?, ?, ?)""",
                (
                    job_id,
                    installation_id,
                    request_id,
                    audio_hash,
                    source_audio_hash,
                    audio_duration_seconds,
                    file_size_bytes,
                    self.config.audio_provider,
                    now,
                    self.config.pipeline_version,
                ),
            )
            row = connection.execute(
                "SELECT * FROM analysis_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            connection.commit()
        return self._job_from_row(row), True

    def mark_running(self, job_id: str, audio_model: str, text_model: str | None) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE analysis_jobs SET status='running', "
                "current_step='audio_understanding', started_at=?, "
                "audio_model=?, text_model=? WHERE id=?",
                (self._now().isoformat(), audio_model, text_model, job_id),
            )
            connection.commit()

    def record_usage(self, job_id: str, usage_json: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE analysis_jobs SET usage_json = ? WHERE id = ?",
                (usage_json, job_id),
            )
            connection.commit()

    def update_audio_metadata(
        self, job_id: str, file_size_bytes: int, duration_seconds: float | None
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE analysis_jobs SET file_size_bytes = ?, "
                "audio_duration_seconds = ? WHERE id = ?",
                (file_size_bytes, duration_seconds, job_id),
            )
            connection.commit()

    def complete(self, job_id: str, result_json: str, latency_ms: int) -> None:
        self._finish(job_id, True, result_json=result_json, latency_ms=latency_ms)

    def fail(self, job_id: str, error_type: str, latency_ms: int) -> None:
        self._finish(job_id, False, error_type=error_type, latency_ms=latency_ms)

    def _finish(self, job_id: str, success: bool, **values: object) -> None:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT * FROM analysis_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            if not row or row["status"] in {"completed", "failed"}:
                connection.commit()
                return
            quota_date = datetime.fromisoformat(row["created_at"]).date().isoformat()
            connection.execute(
                "UPDATE daily_quota SET reserved = MAX(0, reserved - 1), "
                "used = used + ? WHERE installation_id = ? AND quota_date = ?",
                (1 if success else 0, row["installation_id"], quota_date),
            )
            connection.execute(
                """UPDATE analysis_jobs SET status=?, current_step=?, completed_at=?, latency_ms=?,
                error_type=?, result_json=? WHERE id=?""",
                (
                    "completed" if success else "failed",
                    "completed" if success else "failed",
                    self._now().isoformat(),
                    values.get("latency_ms"),
                    values.get("error_type"),
                    values.get("result_json"),
                    job_id,
                ),
            )
            connection.commit()

    def get_job(self, installation_id: str, job_id: str) -> AnalysisJob:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM analysis_jobs WHERE id = ? AND installation_id = ?",
                (job_id, installation_id),
            ).fetchone()
        if not row:
            raise GatewayStorageError("JOB_NOT_FOUND", "Analysis job was not found.")
        return self._job_from_row(row)

    def find_job_by_source_hash(self, installation_id: str, source_audio_hash: str) -> AnalysisJob:
        cutoff = self._now() - timedelta(days=self.config.analysis_result_retention_days)
        with self._connect() as connection:
            row = connection.execute(
                """SELECT * FROM analysis_jobs
                WHERE installation_id = ? AND source_audio_hash = ?
                AND (status IN ('pending', 'running') OR completed_at >= ?)
                ORDER BY CASE status
                    WHEN 'running' THEN 0
                    WHEN 'pending' THEN 1
                    WHEN 'completed' THEN 2
                    ELSE 3
                END, created_at DESC
                LIMIT 1""",
                (installation_id, source_audio_hash, cutoff.isoformat()),
            ).fetchone()
        if not row:
            raise GatewayStorageError("JOB_NOT_FOUND", "Analysis job was not found.")
        return self._job_from_row(row)

    def create_lyric_generation(
        self,
        installation_id: str,
        *,
        analysis_job_id: str,
        request_id: str,
        provider: str,
        model: str,
        input_fingerprint: str,
    ) -> tuple[LyricGeneration, bool]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            job = connection.execute(
                "SELECT status FROM analysis_jobs WHERE id = ? AND installation_id = ?",
                (analysis_job_id, installation_id),
            ).fetchone()
            if not job:
                connection.rollback()
                raise GatewayStorageError("JOB_NOT_FOUND", "Analysis job was not found.")
            if job["status"] != "completed":
                connection.rollback()
                raise GatewayStorageError(
                    "ANALYSIS_NOT_COMPLETED",
                    "Lyrics can only be generated from a completed analysis job.",
                )
            existing = connection.execute(
                "SELECT * FROM analysis_lyric_generations "
                "WHERE installation_id = ? AND request_id = ?",
                (installation_id, request_id),
            ).fetchone()
            if existing:
                connection.commit()
                return self._lyric_generation_from_row(existing), False
            generation_id = str(uuid.uuid4())
            connection.execute(
                """INSERT INTO analysis_lyric_generations (
                id, analysis_job_id, installation_id, request_id, status, provider, model,
                input_fingerprint, created_at
                ) VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)""",
                (
                    generation_id,
                    analysis_job_id,
                    installation_id,
                    request_id,
                    provider,
                    model,
                    input_fingerprint,
                    self._now().isoformat(),
                ),
            )
            row = connection.execute(
                "SELECT * FROM analysis_lyric_generations WHERE id = ?", (generation_id,)
            ).fetchone()
            connection.commit()
        return self._lyric_generation_from_row(row), True

    def mark_lyric_generation_running(self, generation_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE analysis_lyric_generations SET status='running' WHERE id=?",
                (generation_id,),
            )
            connection.commit()

    def complete_lyric_generation(
        self, generation_id: str, result_json: str, usage_json: str
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE analysis_lyric_generations
                SET status='completed', result_json=?, usage_json=?, completed_at=?
                WHERE id=? AND status NOT IN ('completed', 'failed')""",
                (result_json, usage_json, self._now().isoformat(), generation_id),
            )
            connection.commit()

    def fail_lyric_generation(
        self,
        generation_id: str,
        error_type: str,
        *,
        result_json: str | None = None,
        usage_json: str | None = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """UPDATE analysis_lyric_generations
                SET status='failed', error_type=?, result_json=?, usage_json=?, completed_at=?
                WHERE id=? AND status NOT IN ('completed', 'failed')""",
                (
                    error_type,
                    result_json,
                    usage_json,
                    self._now().isoformat(),
                    generation_id,
                ),
            )
            connection.commit()

    def get_lyric_generation(self, installation_id: str, generation_id: str) -> LyricGeneration:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM analysis_lyric_generations WHERE id=? AND installation_id=?",
                (generation_id, installation_id),
            ).fetchone()
        if not row:
            raise GatewayStorageError("LYRIC_GENERATION_NOT_FOUND", "Lyrics were not found.")
        return self._lyric_generation_from_row(row)

    def find_latest_lyric_generation(
        self, installation_id: str, analysis_job_id: str
    ) -> LyricGeneration:
        with self._connect() as connection:
            row = connection.execute(
                """SELECT * FROM analysis_lyric_generations
                WHERE installation_id=? AND analysis_job_id=?
                ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'pending' THEN 1
                    WHEN 'completed' THEN 2 ELSE 3 END, created_at DESC LIMIT 1""",
                (installation_id, analysis_job_id),
            ).fetchone()
        if not row:
            raise GatewayStorageError("LYRIC_GENERATION_NOT_FOUND", "Lyrics were not found.")
        return self._lyric_generation_from_row(row)

    @staticmethod
    def _job_from_row(row: sqlite3.Row) -> AnalysisJob:
        data = dict(row)
        data["cache_hit"] = bool(data["cache_hit"])
        data["prepared_audio_hash"] = data["audio_hash"]
        result_json = data.pop("result_json")
        usage_json = data.pop("usage_json", None)
        data["result"] = json.loads(result_json) if result_json else None
        data["usage"] = json.loads(usage_json) if usage_json else None
        return AnalysisJob.model_validate(data)

    @staticmethod
    def _lyric_generation_from_row(row: sqlite3.Row) -> LyricGeneration:
        data = dict(row)
        result_json = data.pop("result_json", None)
        usage_json = data.pop("usage_json", None)
        data["result"] = json.loads(result_json) if result_json else None
        data["usage"] = json.loads(usage_json) if usage_json else None
        return LyricGeneration.model_validate(data)
