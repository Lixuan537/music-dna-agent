"""SQLite persistence for local Music DNA Agent projects."""

from __future__ import annotations

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

APP_DIRECTORY_NAME = "Music DNA Agent"
DATABASE_FILENAME = "music-dna-agent.sqlite3"


def get_user_data_directory() -> Path:
    """Return the platform-appropriate per-user application data directory."""
    configured_directory = os.environ.get("MUSIC_DNA_AGENT_DATA_DIR")
    if configured_directory:
        return Path(configured_directory)

    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_DIRECTORY_NAME

    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base_directory = (
            Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        )
        return base_directory / APP_DIRECTORY_NAME

    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    base_directory = Path(xdg_data_home) if xdg_data_home else Path.home() / ".local" / "share"
    return base_directory / "music-dna-agent"


def get_database_path() -> Path:
    """Return the default SQLite database path."""
    return get_user_data_directory() / DATABASE_FILENAME


def initialize_database(database_path: Path | None = None) -> Path:
    """Create or safely extend the application database schema."""
    resolved_path = database_path or get_database_path()
    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(resolved_path)) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT NOT NULL,
                song_name TEXT NOT NULL DEFAULT '',
                reference_style TEXT NOT NULL DEFAULT '',
                target_age TEXT NOT NULL DEFAULT '',
                song_usage TEXT NOT NULL DEFAULT '',
                theme TEXT NOT NULL DEFAULT '',
                dna_json TEXT NOT NULL DEFAULT '{}',
                suno_prompt TEXT NOT NULL DEFAULT '',
                lyrics_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS templates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL COLLATE NOCASE,
                template_type TEXT NOT NULL DEFAULT 'original_music',
                payload_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(name, template_type)
            )
            """
        )
        connection.commit()

    return resolved_path


def count_projects(database_path: Path | None = None) -> int:
    """Return the number of saved projects."""
    resolved_path = initialize_database(database_path)
    with closing(sqlite3.connect(resolved_path)) as connection:
        row = connection.execute("SELECT COUNT(*) FROM projects").fetchone()
    return int(row[0]) if row else 0
