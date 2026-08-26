"""Validated local persistence for reusable music creation templates."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from music_dna_agent.database import initialize_database

ORIGINAL_MUSIC_TEMPLATE = "original_music"
SUPPORTED_TEMPLATE_TYPES = frozenset({ORIGINAL_MUSIC_TEMPLATE})
PAYLOAD_VERSION = 1
MAX_TEMPLATE_NAME_LENGTH = 80
MAX_TEXT_LENGTH = 5_000
MAX_STYLE_LENGTH = 1_000

PAYLOAD_FIELDS = frozenset(
    {
        "version",
        "song_count",
        "reference_styles",
        "target_age",
        "usage",
        "theme",
    }
)


class TemplateDataError(ValueError):
    """A stored template cannot be decoded safely."""


@dataclass(frozen=True)
class OriginalMusicTemplatePayload:
    """Reusable original-music settings; song names and secrets are excluded."""

    version: int
    song_count: int
    reference_styles: tuple[str, ...]
    target_age: str
    usage: str
    theme: str

    def to_dict(self) -> dict[str, object]:
        """Return only the explicitly supported, non-sensitive payload fields."""
        return {
            "version": self.version,
            "song_count": self.song_count,
            "reference_styles": list(self.reference_styles),
            "target_age": self.target_age,
            "usage": self.usage,
            "theme": self.theme,
        }


@dataclass(frozen=True)
class MusicTemplate:
    """One persisted template with validated original-music settings."""

    id: int
    name: str
    template_type: str
    payload: OriginalMusicTemplatePayload
    created_at: str
    updated_at: str


def _validate_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("Template name must be text.")
    normalized = name.strip()
    if not normalized:
        raise ValueError("Template name cannot be empty.")
    if len(normalized) > MAX_TEMPLATE_NAME_LENGTH:
        raise ValueError(f"Template name cannot exceed {MAX_TEMPLATE_NAME_LENGTH} characters.")
    if any(ord(character) < 32 for character in normalized):
        raise ValueError("Template name cannot contain control characters.")
    return normalized


def _validate_template_type(template_type: str) -> str:
    if template_type not in SUPPORTED_TEMPLATE_TYPES:
        raise ValueError(f"Unsupported template type: {template_type!r}.")
    return template_type


def _validate_text(value: object, field_name: str, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be text.")
    if len(value) > maximum:
        raise ValueError(f"{field_name} cannot exceed {maximum} characters.")
    return value


def validate_payload(
    payload: OriginalMusicTemplatePayload | Mapping[str, object],
) -> OriginalMusicTemplatePayload:
    """Validate and normalize the V1 original-music template payload."""
    raw = payload.to_dict() if isinstance(payload, OriginalMusicTemplatePayload) else payload
    if not isinstance(raw, Mapping):
        raise ValueError("Template payload must be an object.")

    unknown_fields = set(raw) - PAYLOAD_FIELDS
    if unknown_fields:
        names = ", ".join(sorted(str(field) for field in unknown_fields))
        raise ValueError(f"Template payload contains unsupported fields: {names}.")
    missing_fields = PAYLOAD_FIELDS - set(raw)
    if missing_fields:
        names = ", ".join(sorted(missing_fields))
        raise ValueError(f"Template payload is missing required fields: {names}.")

    version = raw["version"]
    if isinstance(version, bool) or not isinstance(version, int) or version != PAYLOAD_VERSION:
        raise ValueError(f"Template payload version must be {PAYLOAD_VERSION}.")

    song_count = raw["song_count"]
    if isinstance(song_count, bool) or not isinstance(song_count, int):
        raise ValueError("song_count must be an integer between 1 and 5.")
    if not 1 <= song_count <= 5:
        raise ValueError("song_count must be between 1 and 5.")

    styles = raw["reference_styles"]
    if not isinstance(styles, (list, tuple)):
        raise ValueError("reference_styles must be a list of text values.")
    normalized_styles = [
        _validate_text(style, "reference_styles item", MAX_STYLE_LENGTH) for style in styles
    ]
    normalized_styles = (normalized_styles + [""] * song_count)[:song_count]

    return OriginalMusicTemplatePayload(
        version=version,
        song_count=song_count,
        reference_styles=tuple(normalized_styles),
        target_age=_validate_text(raw["target_age"], "target_age", MAX_TEXT_LENGTH),
        usage=_validate_text(raw["usage"], "usage", MAX_TEXT_LENGTH),
        theme=_validate_text(raw["theme"], "theme", MAX_TEXT_LENGTH),
    )


def serialize_payload(payload: OriginalMusicTemplatePayload | Mapping[str, object]) -> str:
    """Serialize a validated payload without admitting unknown or sensitive fields."""
    normalized = validate_payload(payload)
    return json.dumps(normalized.to_dict(), ensure_ascii=False, separators=(",", ":"))


def deserialize_payload(payload_json: str) -> OriginalMusicTemplatePayload:
    """Decode stored JSON into a validated payload without exposing its contents in errors."""
    try:
        raw = json.loads(payload_json)
        if not isinstance(raw, dict):
            raise ValueError("Template payload JSON must contain an object.")
        return validate_payload(raw)
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise TemplateDataError("Stored template payload is invalid or unsupported.") from error


def _row_to_template(row: sqlite3.Row) -> MusicTemplate:
    return MusicTemplate(
        id=int(row["id"]),
        name=str(row["name"]),
        template_type=_validate_template_type(str(row["template_type"])),
        payload=deserialize_payload(str(row["payload_json"])),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def create_template(
    name: str,
    payload: OriginalMusicTemplatePayload | Mapping[str, object],
    template_type: str = ORIGINAL_MUSIC_TEMPLATE,
    database_path: Path | None = None,
) -> MusicTemplate:
    """Create and return one locally persisted template."""
    resolved_name = _validate_name(name)
    resolved_type = _validate_template_type(template_type)
    payload_json = serialize_payload(payload)
    resolved_path = initialize_database(database_path)
    try:
        with closing(sqlite3.connect(resolved_path)) as connection:
            cursor = connection.execute(
                """
                INSERT INTO templates (name, template_type, payload_json)
                VALUES (?, ?, ?)
                """,
                (resolved_name, resolved_type, payload_json),
            )
            template_id = int(cursor.lastrowid)
            connection.commit()
    except sqlite3.IntegrityError as error:
        raise ValueError("A template with this name and type already exists.") from error

    template = get_template(template_id, resolved_path)
    if template is None:  # Defensive: a successful insert must be readable.
        raise RuntimeError("Created template could not be loaded.")
    return template


def list_templates(
    template_type: str = ORIGINAL_MUSIC_TEMPLATE,
    database_path: Path | None = None,
) -> list[MusicTemplate]:
    """List valid templates by name, skipping isolated damaged rows safely."""
    resolved_type = _validate_template_type(template_type)
    resolved_path = initialize_database(database_path)
    with closing(sqlite3.connect(resolved_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """
            SELECT id, name, template_type, payload_json, created_at, updated_at
            FROM templates
            WHERE template_type = ?
            ORDER BY name COLLATE NOCASE, id
            """,
            (resolved_type,),
        ).fetchall()

    templates: list[MusicTemplate] = []
    for row in rows:
        try:
            templates.append(_row_to_template(row))
        except (TemplateDataError, ValueError):
            continue
    return templates


def get_template(
    template_id: int,
    database_path: Path | None = None,
) -> MusicTemplate | None:
    """Return one template, or None when its id does not exist."""
    resolved_path = initialize_database(database_path)
    with closing(sqlite3.connect(resolved_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT id, name, template_type, payload_json, created_at, updated_at
            FROM templates
            WHERE id = ?
            """,
            (template_id,),
        ).fetchone()
    return _row_to_template(row) if row else None


def update_template(
    template_id: int,
    name: str,
    payload: OriginalMusicTemplatePayload | Mapping[str, object],
    template_type: str = ORIGINAL_MUSIC_TEMPLATE,
    database_path: Path | None = None,
) -> MusicTemplate | None:
    """Replace a template's validated settings; return None when its id is absent."""
    resolved_name = _validate_name(name)
    resolved_type = _validate_template_type(template_type)
    payload_json = serialize_payload(payload)
    resolved_path = initialize_database(database_path)
    try:
        with closing(sqlite3.connect(resolved_path)) as connection:
            cursor = connection.execute(
                """
                UPDATE templates
                SET name = ?, template_type = ?, payload_json = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (resolved_name, resolved_type, payload_json, template_id),
            )
            connection.commit()
    except sqlite3.IntegrityError as error:
        raise ValueError("A template with this name and type already exists.") from error
    return get_template(template_id, resolved_path) if cursor.rowcount else None


def delete_template(template_id: int, database_path: Path | None = None) -> bool:
    """Delete one template without affecting projects or other templates."""
    resolved_path = initialize_database(database_path)
    with closing(sqlite3.connect(resolved_path)) as connection:
        cursor = connection.execute("DELETE FROM templates WHERE id = ?", (template_id,))
        connection.commit()
    return cursor.rowcount > 0
