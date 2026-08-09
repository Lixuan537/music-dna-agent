"""Tests for local audio upload validation and metadata handling."""

import io

import pytest
from docx import Document

from music_dna_agent.audio_uploads import (
    MAX_FILE_SIZE_BYTES,
    create_uploaded_song_reference,
    decode_lyric_file,
    inspect_audio_file,
    lyric_match_key,
    validate_batch_size,
)


def test_supported_audio_upload_becomes_song_reference() -> None:
    song = create_uploaded_song_reference("回到小村落.MP3", 5 * 1024 * 1024, "中文民谣")

    assert song.name == "回到小村落"
    assert song.file_format == "mp3"
    assert song.file_size_bytes == 5 * 1024 * 1024
    assert song.source_type == "upload"


def test_audio_metadata_does_not_keep_parent_path() -> None:
    info = inspect_audio_file("private/folder/demo.wav", 1024)

    assert info.file_name == "demo.wav"
    assert info.title == "demo"
    assert info.size_megabytes == pytest.approx(1024 / (1024 * 1024))


@pytest.mark.parametrize(
    ("file_name", "size_bytes", "message"),
    [
        ("demo.txt", 10, "Unsupported"),
        ("demo.mp3", 0, "empty"),
        ("demo.mp3", MAX_FILE_SIZE_BYTES + 1, "100 MB"),
    ],
)
def test_invalid_uploads_are_rejected(file_name: str, size_bytes: int, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        inspect_audio_file(file_name, size_bytes)


def test_upload_batch_must_contain_one_to_five_files() -> None:
    validate_batch_size(1)
    validate_batch_size(5)

    with pytest.raises(ValueError, match="At least one"):
        validate_batch_size(0)
    with pytest.raises(ValueError, match="maximum of five"):
        validate_batch_size(6)


def test_lrc_lyrics_are_decoded_without_timestamps_or_metadata() -> None:
    content = "[ar:测试歌手]\n[00:01.20]月光落在小路上\n[00:05.00]我沿着晚风回家".encode()

    assert decode_lyric_file("回家.lrc", content) == "月光落在小路上\n我沿着晚风回家"
    assert lyric_match_key("folder/回家.MP3") == lyric_match_key("回家.lrc")


def test_accurate_lyrics_reject_invalid_files() -> None:
    with pytest.raises(ValueError, match="TXT, LRC, MD, SRT or DOCX"):
        decode_lyric_file("lyrics.pdf", b"lyrics")
    with pytest.raises(ValueError, match="empty"):
        decode_lyric_file("lyrics.txt", b"")


def test_word_lyrics_are_extracted_from_paragraphs() -> None:
    document = Document()
    document.add_paragraph("月光落在旧屋檐")
    document.add_paragraph("我沿着晚风回家")
    output = io.BytesIO()
    document.save(output)

    assert decode_lyric_file("回家.docx", output.getvalue()) == (
        "月光落在旧屋檐\n我沿着晚风回家"
    )
