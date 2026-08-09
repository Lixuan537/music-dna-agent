"""Tests for singing-oriented local transcription settings."""

from types import SimpleNamespace

import numpy as np

from music_dna_agent.transcription import transcribe_waveform


def test_transcription_biases_mandarin_song_context(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class FakeModel:
        def transcribe(self, waveform: np.ndarray, **kwargs: object):
            captured.update(kwargs)
            assert waveform.size == 16_000
            segments = [SimpleNamespace(text=" 月光 "), SimpleNamespace(text=" 回家 ")]
            info = SimpleNamespace(language="zh", language_probability=0.96)
            return segments, info

    monkeypatch.setattr("music_dna_agent.transcription.get_whisper_model", lambda _: FakeModel())
    result = transcribe_waveform(np.zeros(16_000, dtype=np.float32), model_size="small")

    assert result.text == "月光 回家"
    assert result.language_probability == 0.96
    assert captured["language"] == "zh"
    assert captured["vad_filter"] is False
    assert captured["condition_on_previous_text"] is True
    assert "中文歌曲歌词" in str(captured["initial_prompt"])
