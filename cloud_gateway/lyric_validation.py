"""Local-only structural and originality checks for generated lyrics."""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

from cloud_gateway.schemas import FullLyricVersion

# Python 3.9 compatibility requires Optional instead of PEP 604 unions.
# ruff: noqa: UP045

REQUIRED_VERSION_TYPES = {
    "reference_structure",
    "rhyme_parallelism",
    "natural_anti_ai",
    "hook_focus",
    "artistic",
}
EMPTY_ALLOWED_SECTIONS = {"intro", "instrumental", "drop", "interlude"}


class LyricValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    severity: Literal["warning", "error"]
    message: str
    version: Optional[str] = None
    section: Optional[str] = None


def _normalized(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]", "", text, flags=re.UNICODE).lower()


def _normalized_section(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


def _version_text(version: FullLyricVersion) -> str:
    return "".join(_normalized(line) for section in version.sections for line in section.lines)


def _reference_copy_issues(
    version: FullLyricVersion, reference_lyrics: str
) -> list[LyricValidationIssue]:
    reference_lines = [
        _normalized(line) for line in reference_lyrics.splitlines() if len(_normalized(line)) >= 8
    ]
    if not reference_lines:
        return []
    for section in version.sections:
        for line in section.lines:
            candidate = _normalized(line)
            if len(candidate) < 8:
                continue
            for reference in reference_lines:
                match = SequenceMatcher(None, candidate, reference)
                longest = match.find_longest_match().size
                if (min(len(candidate), len(reference)) >= 10 and match.ratio() >= 0.82) or (
                    longest >= 12
                ):
                    return [
                        LyricValidationIssue(
                            code="REFERENCE_COPY_RISK",
                            severity="error",
                            version=version.version_type,
                            section=section.section_type,
                            message="Generated lyrics are too similar to the reference lyrics.",
                        )
                    ]
    return []


def validate_lyric_versions(
    versions: list[FullLyricVersion],
    *,
    target_structure: list[str],
    reference_lyrics: str = "",
) -> list[LyricValidationIssue]:
    issues: list[LyricValidationIssue] = []
    version_types = [version.version_type for version in versions]
    if len(versions) != 5:
        issues.append(
            LyricValidationIssue(
                code="LYRIC_VERSION_COUNT",
                severity="error",
                message="Exactly five lyric versions are required.",
            )
        )
    if len(set(version_types)) != len(version_types):
        issues.append(
            LyricValidationIssue(
                code="DUPLICATE_VERSION_TYPE",
                severity="error",
                message="Lyric version types must be unique.",
            )
        )
    if set(version_types) != REQUIRED_VERSION_TYPES:
        issues.append(
            LyricValidationIssue(
                code="VERSION_TYPES_INCOMPLETE",
                severity="error",
                message="The five required lyric directions are incomplete.",
            )
        )

    expected = [_normalized_section(item) for item in target_structure]
    for version in versions:
        actual = [
            _normalized_section(section.section_type)
            for section in sorted(version.sections, key=lambda item: item.order)
        ]
        if expected and actual != expected:
            issues.append(
                LyricValidationIssue(
                    code="TARGET_STRUCTURE_MISMATCH",
                    severity="error",
                    version=version.version_type,
                    message="Generated section order does not match the target structure.",
                )
            )
        for section in version.sections:
            kind = _normalized_section(section.section_type)
            empty_allowed = any(name in kind for name in EMPTY_ALLOWED_SECTIONS)
            if not section.lines and not empty_allowed:
                issues.append(
                    LyricValidationIssue(
                        code="EMPTY_LYRIC_SECTION",
                        severity="error",
                        version=version.version_type,
                        section=section.section_type,
                        message="A vocal section contains no lyric lines.",
                    )
                )
            if len(section.lines) > 12:
                issues.append(
                    LyricValidationIssue(
                        code="SECTION_DENSITY_HIGH",
                        severity="warning",
                        version=version.version_type,
                        section=section.section_type,
                        message="This section may contain too many lyric lines.",
                    )
                )
            long_lines = [line for line in section.lines if len(_normalized(line)) > 28]
            if len(long_lines) >= 2:
                issues.append(
                    LyricValidationIssue(
                        code="LONG_LINES_REPEATED",
                        severity="warning",
                        version=version.version_type,
                        section=section.section_type,
                        message="Several lyric lines may be difficult to sing naturally.",
                    )
                )
        issues.extend(_reference_copy_issues(version, reference_lyrics))

    hook_version = next(
        (version for version in versions if version.version_type == "hook_focus"), None
    )
    if hook_version:
        chorus_lines = [
            line
            for section in hook_version.sections
            if "chorus" in section.section_type.lower() or "hook" in section.section_type.lower()
            for line in section.lines
        ]
        normalized_lines = [_normalized(line) for line in chorus_lines if _normalized(line)]
        has_strategy = bool(normalized_lines) and (
            len(set(normalized_lines)) < len(normalized_lines)
            or min(len(line) for line in normalized_lines) <= 14
        )
        if not has_strategy:
            issues.append(
                LyricValidationIssue(
                    code="HOOK_STRATEGY_WEAK",
                    severity="warning",
                    version="hook_focus",
                    message="Hook Focus lacks a short or repeated chorus strategy.",
                )
            )

    for index, first in enumerate(versions):
        first_text = _version_text(first)
        if len(first_text) < 20:
            continue
        for second in versions[index + 1 :]:
            second_text = _version_text(second)
            if len(second_text) < 20:
                continue
            if SequenceMatcher(None, first_text, second_text).ratio() >= 0.82:
                issues.append(
                    LyricValidationIssue(
                        code="VERSIONS_TOO_SIMILAR",
                        severity="error",
                        version=f"{first.version_type},{second.version_type}",
                        message="Two lyric versions are too similar.",
                    )
                )
    return issues
