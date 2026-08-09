"""Validation and metadata helpers for locally uploaded audio files."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from docx import Document

from music_dna_agent.analyzer import SongReference

SUPPORTED_AUDIO_EXTENSIONS = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
SUPPORTED_LYRIC_EXTENSIONS = {".txt", ".lrc", ".md", ".srt", ".docx"}
MAX_BATCH_FILES = 5
MAX_FILE_SIZE_BYTES = 100 * 1024 * 1024
MAX_LYRIC_FILE_SIZE_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class AudioFileInfo:
    """Safe metadata extracted without writing an uploaded file to disk."""

    file_name: str
    title: str
    extension: str
    size_bytes: int

    @property
    def size_megabytes(self) -> float:
        return self.size_bytes / (1024 * 1024)


def inspect_audio_file(file_name: str, size_bytes: int) -> AudioFileInfo:
    """Validate one local upload and derive a display title from its file name."""
    safe_name = Path(file_name).name
    extension = Path(safe_name).suffix.lower()
    if extension not in SUPPORTED_AUDIO_EXTENSIONS:
        raise ValueError("Unsupported audio format.")
    if size_bytes <= 0:
        raise ValueError("Audio file is empty.")
    if size_bytes > MAX_FILE_SIZE_BYTES:
        raise ValueError("Audio file exceeds the 100 MB limit.")

    title = Path(safe_name).stem.strip()
    if not title:
        raise ValueError("Audio file name must contain a song title.")
    return AudioFileInfo(
        file_name=safe_name,
        title=title,
        extension=extension.removeprefix("."),
        size_bytes=size_bytes,
    )


def create_uploaded_song_reference(
    file_name: str,
    size_bytes: int,
    style: str = "",
) -> SongReference:
    """Create an analyzer input from validated local upload metadata."""
    info = inspect_audio_file(file_name, size_bytes)
    return SongReference(
        name=info.title,
        style=style,
        source_type="upload",
        file_format=info.extension,
        file_size_bytes=info.size_bytes,
    )


def validate_batch_size(file_count: int) -> None:
    """Reject empty or oversized upload batches."""
    if file_count < 1:
        raise ValueError("At least one audio file is required.")
    if file_count > MAX_BATCH_FILES:
        raise ValueError("A maximum of five audio files can be analyzed at once.")


def decode_lyric_file(file_name: str, content: bytes) -> str:
    """Decode a lyric document and remove common timestamp and metadata lines."""
    import re

    extension = Path(file_name).suffix.lower()
    if extension not in SUPPORTED_LYRIC_EXTENSIONS:
        raise ValueError("Accurate lyrics must be TXT, LRC, MD, SRT or DOCX.")
    if not content:
        raise ValueError("Accurate lyric file is empty.")
    if len(content) > MAX_LYRIC_FILE_SIZE_BYTES:
        raise ValueError("Accurate lyric file exceeds the 2 MB limit.")

    if extension == ".docx":
        try:
            document = Document(BytesIO(content))
            decoded = "\n".join(paragraph.text for paragraph in document.paragraphs)
        except Exception as error:
            raise ValueError("Word lyric document could not be read.") from error
    else:
        decoded = None
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                decoded = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise ValueError("Accurate lyric file encoding is not supported.")

    lines: list[str] = []
    for line in decoded.splitlines():
        cleaned = re.sub(r"^(?:\[\d{1,2}:\d{2}(?:\.\d{1,3})?\])+", "", line).strip()
        cleaned = re.sub(
            r"^\d{1,2}:\d{2}:\d{2}[,.]\d{3}\s+-->\s+\d{1,2}:\d{2}:\d{2}[,.]\d{3}$",
            "",
            cleaned,
        ).strip()
        if re.fullmatch(r"\[(ar|ti|al|by|offset|length):.*\]", cleaned, re.IGNORECASE):
            continue
        if extension == ".srt" and cleaned.isdigit():
            continue
        if cleaned:
            lines.append(cleaned)
    lyric_text = "\n".join(lines).strip()
    if not lyric_text:
        raise ValueError("Accurate lyric file does not contain usable lyrics.")
    return lyric_text


def lyric_match_key(file_name: str) -> str:
    """Return a normalized filename stem for matching audio and lyric files."""
    return Path(Path(file_name).name).stem.strip().casefold()
