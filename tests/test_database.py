"""Tests for SQLite initialization and project counting."""

import sqlite3
from pathlib import Path

from music_dna_agent.database import count_projects, initialize_database


def test_initialize_database_creates_expected_schema(tmp_path: Path) -> None:
    database_path = tmp_path / "nested" / "test.sqlite3"

    result = initialize_database(database_path)

    assert result == database_path
    assert database_path.exists()
    with sqlite3.connect(database_path) as connection:
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(projects)").fetchall()
        }
    assert {
        "id",
        "project_name",
        "song_name",
        "reference_style",
        "target_age",
        "song_usage",
        "theme",
        "dna_json",
        "suno_prompt",
        "lyrics_json",
        "created_at",
    } == columns


def test_initialize_database_is_idempotent(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"

    initialize_database(database_path)
    initialize_database(database_path)

    assert count_projects(database_path) == 0


def test_count_projects_returns_inserted_project_count(tmp_path: Path) -> None:
    database_path = initialize_database(tmp_path / "test.sqlite3")
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO projects (project_name) VALUES (?)",
            ("回到小村落",),
        )
        connection.commit()

    assert count_projects(database_path) == 1

