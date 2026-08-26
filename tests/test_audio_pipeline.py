"""Tests for the uploaded audio pipeline with a deterministic transcriber."""

import io
import wave
from typing import Optional

import numpy as np
import pytest

from music_dna_agent.audio_pipeline import analyze_uploaded_audio, reanalyze_with_accurate_lyrics
from music_dna_agent.transcription import LyricsTranscript


def _make_test_wav() -> bytes:
    sample_rate = 16_000
    time = np.arange(sample_rate) / sample_rate
    samples = (0.15 * np.sin(2 * np.pi * 220 * time) * 32767).astype(np.int16)
    output = io.BytesIO()
    with wave.open(output, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(samples.tobytes())
    return output.getvalue()


def test_audio_pipeline_returns_real_features_transcript_and_five_lyrics() -> None:
    def fake_transcriber(waveform: np.ndarray) -> LyricsTranscript:
        assert waveform.size >= 16_000
        return LyricsTranscript("故乡的月光照着回家的路", "zh", 0.98)

    result = analyze_uploaded_audio(_make_test_wav(), "测试干声.wav", fake_transcriber)

    assert result.features.duration_seconds == 1.0
    assert result.features.sound_profile == "dry_vocal"
    assert result.transcript.language == "zh"
    assert len(result.lyric_versions) == 5
    assert "No reliable accompaniment" in result.dna.instrument
    assert "Tempo: Estimated" in result.suno_prompt
    assert "vocal character is uncertain" in result.suno_prompt
    assert "clear lead vocal" not in result.suno_prompt
    assert "Negative:" not in result.suno_prompt
    assert "no harsh clipping" in result.negative_prompt
    assert result.lyric_source == "recognized"
    assert result.reference_lyrics == result.transcript.text


def test_accurate_uploaded_lyrics_take_priority_over_recognition() -> None:
    def inaccurate_transcriber(_: np.ndarray) -> LyricsTranscript:
        return LyricsTranscript("错误识别内容", "zh", 0.45)

    accurate = "月光落在回乡的小路\n母亲站在村口等我"
    result = analyze_uploaded_audio(
        _make_test_wav(),
        "回家.wav",
        inaccurate_transcriber,
        accurate_lyrics=accurate,
    )

    assert result.transcript.text == "错误识别内容"
    assert result.reference_lyrics == accurate
    assert result.lyric_source == "accurate_upload"
    assert "月光" in result.lyric_versions[0].verse


def test_reanalysis_reuses_audio_and_replaces_lyric_derived_outputs() -> None:
    result = analyze_uploaded_audio(
        _make_test_wav(),
        "完整歌曲.wav",
        lambda _: LyricsTranscript("错误歌词", "zh", 0.4),
    )

    updated = reanalyze_with_accurate_lyrics(result, "雨落在故乡的屋檐\n我终于回到你身边")

    assert updated.features is result.features
    assert updated.transcript is result.transcript
    assert updated.lyric_source == "accurate_upload"
    assert "雨落" in updated.lyric_versions[0].verse

    with pytest.raises(ValueError, match="empty"):
        reanalyze_with_accurate_lyrics(result, " ")


def test_audio_pipeline_reports_staged_progress() -> None:
    updates: list[tuple[int, str, Optional[float]]] = []

    analyze_uploaded_audio(
        _make_test_wav(),
        "歌曲.wav",
        lambda _: LyricsTranscript("准确歌词", "zh", 0.9),
        progress_callback=lambda percent, stage, estimate: updates.append(
            (percent, stage, estimate)
        ),
    )

    assert [stage for _, stage, _ in updates] == [
        "decoding",
        "acoustic",
        "transcribing",
        "lyrics",
        "prompt",
        "complete",
    ]
    assert updates[0][0] == 5
    assert updates[-1][0] == 100
    assert updates[1][2] is not None
