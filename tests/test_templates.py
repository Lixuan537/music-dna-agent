"""Tests for validated local template persistence."""

import json
import sqlite3
from pathlib import Path

import pytest

from music_dna_agent.database import initialize_database
from music_dna_agent.templates import (
    ORIGINAL_MUSIC_TEMPLATE,
    TemplateDataError,
    create_template,
    delete_template,
    deserialize_payload,
    get_template,
    list_templates,
    serialize_payload,
    update_template,
    validate_payload,
)


def payload(**overrides: object) -> dict[str, object]:
    result: dict[str, object] = {
        "version": 1,
        "song_count": 1,
        "reference_styles": ["City Pop"],
        "target_age": "25–34",
        "usage": "短视频 Short video",
        "theme": "城市夜色与错过的爱情",
    }
    result.update(overrides)
    return result


def test_create_multiple_templates_and_list_by_name(tmp_path: Path) -> None:
    database_path = tmp_path / "templates.sqlite3"

    j_pop = create_template(
        "J-Pop",
        payload(reference_styles=["J-Pop"]),
        database_path=database_path,
    )
    city_pop = create_template("City Pop", payload(), database_path=database_path)

    templates = list_templates(database_path=database_path)
    assert [template.name for template in templates] == ["City Pop", "J-Pop"]
    assert {template.id for template in templates} == {city_pop.id, j_pop.id}
    assert all(template.template_type == ORIGINAL_MUSIC_TEMPLATE for template in templates)


def test_duplicate_name_and_type_are_rejected_case_insensitively(tmp_path: Path) -> None:
    database_path = tmp_path / "templates.sqlite3"
    create_template("City Pop", payload(), database_path=database_path)

    with pytest.raises(ValueError, match="already exists"):
        create_template("city pop", payload(), database_path=database_path)


def test_get_update_delete_and_missing_template(tmp_path: Path) -> None:
    database_path = tmp_path / "templates.sqlite3"
    created = create_template("千禧年流行", payload(), database_path=database_path)

    loaded = get_template(created.id, database_path)
    assert loaded == created

    updated = update_template(
        created.id,
        "千禧年情歌",
        payload(song_count=2, reference_styles=["Y2K Pop", "R&B"]),
        database_path=database_path,
    )
    assert updated is not None
    assert updated.name == "千禧年情歌"
    assert updated.payload.song_count == 2
    assert updated.payload.reference_styles == ("Y2K Pop", "R&B")

    assert update_template(999, "不存在", payload(), database_path=database_path) is None
    assert delete_template(created.id, database_path)
    assert not delete_template(created.id, database_path)
    assert get_template(created.id, database_path) is None


def test_template_persists_after_database_reconnect(tmp_path: Path) -> None:
    database_path = tmp_path / "templates.sqlite3"
    created = create_template("爵士人声", payload(), database_path=database_path)

    initialize_database(database_path)

    reloaded = get_template(created.id, database_path)
    assert reloaded is not None
    assert reloaded.name == "爵士人声"
    assert reloaded.payload.theme == "城市夜色与错过的爱情"


@pytest.mark.parametrize("song_count", [1, 5])
def test_song_count_accepts_boundaries(song_count: int) -> None:
    validated = validate_payload(
        payload(song_count=song_count, reference_styles=["style"] * song_count)
    )
    assert validated.song_count == song_count
    assert len(validated.reference_styles) == song_count


@pytest.mark.parametrize("song_count", [0, 6, True, 1.5])
def test_song_count_rejects_invalid_values(song_count: object) -> None:
    with pytest.raises(ValueError, match="song_count"):
        validate_payload(payload(song_count=song_count))


def test_reference_styles_are_padded_and_truncated_to_song_count() -> None:
    padded = validate_payload(payload(song_count=3, reference_styles=["City Pop"]))
    truncated = validate_payload(
        payload(song_count=2, reference_styles=["Jazz", "Soul", "Unused"])
    )

    assert padded.reference_styles == ("City Pop", "", "")
    assert truncated.reference_styles == ("Jazz", "Soul")


@pytest.mark.parametrize("name", ["", "   ", "bad\nname", "x" * 81])
def test_invalid_template_names_are_rejected(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError, match="Template name"):
        create_template(name, payload(), database_path=tmp_path / "templates.sqlite3")


def test_unsupported_template_type_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported template type"):
        create_template(
            "分析模板",
            payload(),
            template_type="analysis_music",
            database_path=tmp_path / "templates.sqlite3",
        )


def test_invalid_json_raises_safe_error_and_damaged_row_is_skipped(tmp_path: Path) -> None:
    database_path = initialize_database(tmp_path / "templates.sqlite3")
    valid = create_template("有效模板", payload(), database_path=database_path)
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO templates (name, template_type, payload_json)
            VALUES (?, ?, ?)
            """,
            ("损坏模板", ORIGINAL_MUSIC_TEMPLATE, "{not-json"),
        )
        damaged_id = int(connection.execute("SELECT last_insert_rowid()").fetchone()[0])
        connection.commit()

    with pytest.raises(TemplateDataError, match="invalid or unsupported"):
        get_template(damaged_id, database_path)
    with pytest.raises(TemplateDataError, match="invalid or unsupported"):
        deserialize_payload("{not-json")
    assert [template.id for template in list_templates(database_path=database_path)] == [valid.id]


def test_payload_serialization_excludes_secrets_and_rejects_unknown_fields() -> None:
    safe_json = serialize_payload(payload())
    assert set(json.loads(safe_json)) == {
        "version",
        "song_count",
        "reference_styles",
        "target_age",
        "usage",
        "theme",
    }
    assert "api_key" not in safe_json

    with pytest.raises(ValueError, match="unsupported fields: api_key"):
        serialize_payload(payload(api_key="must-not-be-saved"))
