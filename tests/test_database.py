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
    with sqlite3.connect(database_path) as connection:
        template_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(templates)").fetchall()
        }
        template_indexes = connection.execute("PRAGMA index_list(templates)").fetchall()
    assert {
        "id",
        "name",
        "template_type",
        "payload_json",
        "created_at",
        "updated_at",
    } == template_columns
    assert any(index[2] == 1 for index in template_indexes)


def test_initialize_database_is_idempotent(tmp_path: Path) -> None:
    database_path = tmp_path / "test.sqlite3"

    initialize_database(database_path)
    initialize_database(database_path)

    assert count_projects(database_path) == 0


def test_initialize_database_upgrades_old_database_without_losing_projects(
    tmp_path: Path,
) -> None:
    database_path = tmp_path / "old.sqlite3"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT NOT NULL
            )
            """
        )
        connection.execute("INSERT INTO projects (project_name) VALUES (?)", ("旧项目",))
        connection.commit()

    initialize_database(database_path)
    initialize_database(database_path)

    with sqlite3.connect(database_path) as connection:
        project_names = connection.execute("SELECT project_name FROM projects").fetchall()
        templates_table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'templates'"
        ).fetchone()
    assert project_names == [("旧项目",)]
    assert templates_table == ("templates",)


def test_count_projects_returns_inserted_project_count(tmp_path: Path) -> None:
    database_path = initialize_database(tmp_path / "test.sqlite3")
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO projects (project_name) VALUES (?)",
            ("回到小村落",),
        )
        connection.commit()

    assert count_projects(database_path) == 1
