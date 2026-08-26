"""Tests for explainable waveform analysis and safe DNA mapping."""

import numpy as np

from music_dna_agent.acoustic import analyze_waveform, create_music_dna_from_audio


def test_dry_vocal_filename_never_invents_instruments() -> None:
    sample_rate = 16_000
    time = np.arange(sample_rate * 2) / sample_rate
    vocal_like_wave = (0.2 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)

    features = analyze_waveform(vocal_like_wave, file_name="我的干声.wav")
    dna = create_music_dna_from_audio(features, has_lyrics=True)

    assert features.sound_profile == "dry_vocal"
    assert "No reliable accompaniment" in dna.instrument
    assert "guitar" not in dna.instrument.lower()
    assert features.duration_seconds == 2.0


def test_silent_or_short_audio_is_rejected() -> None:
    short_wave = np.zeros(100, dtype=np.float32)

    try:
        analyze_waveform(short_wave)
    except ValueError as error:
        assert "0.5 seconds" in str(error)
    else:
        raise AssertionError("short audio should be rejected")


def test_mixed_audio_dna_stays_conservative() -> None:
    sample_rate = 16_000
    generator = np.random.default_rng(7)
    noisy_wave = generator.normal(0, 0.2, sample_rate).astype(np.float32)

    features = analyze_waveform(noisy_wave, file_name="demo.wav")
    dna = create_music_dna_from_audio(features, has_lyrics=False)

    assert "specific instruments cannot be confirmed" in dna.instrument
    assert "cannot be inferred" in dna.audience
    assert "vocal" in dna.vocal.lower()
    assert "uncertain" in dna.vocal.lower()
    assert "energetic" not in dna.emotion.lower()
    assert "bright emotional" not in dna.emotion.lower()
    assert "mood is uncertain" in dna.emotion.lower()
    assert "Verse" not in dna.structure
    assert "Chorus" not in dna.structure


def test_transcribed_text_does_not_invent_vocal_character() -> None:
    sample_rate = 16_000
    waveform = np.zeros(sample_rate, dtype=np.float32)
    features = analyze_waveform(waveform, file_name="mixed-song.wav")

    dna = create_music_dna_from_audio(features, has_lyrics=True)

    assert "Transcribable lyrical content" in dna.vocal
    assert "uncertain" in dna.vocal
    for unsupported_character in ("male", "female", "young", "warm", "raspy", "airy"):
        assert unsupported_character not in dna.vocal.lower()
