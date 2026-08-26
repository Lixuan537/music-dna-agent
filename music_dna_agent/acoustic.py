"""Real local waveform feature extraction for uploaded audio."""

from __future__ import annotations

import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from faster_whisper.audio import decode_audio

from music_dna_agent.analyzer import MusicDNA

SAMPLE_RATE = 16_000


@dataclass(frozen=True)
class AcousticFeatures:
    """Explainable measurements derived from decoded audio samples."""

    duration_seconds: float
    loudness_dbfs: float
    estimated_bpm: float
    silence_ratio: float
    spectral_centroid_hz: float
    spectral_flatness: float
    zero_crossing_rate: float
    clipping_ratio: float
    sound_profile: str
    profile_confidence: float

    def to_dict(self) -> dict[str, float | str]:
        return asdict(self)


def decode_uploaded_audio(audio_bytes: bytes, file_name: str) -> np.ndarray:
    """Decode supported audio bytes to a normalized 16 kHz mono waveform."""
    if not audio_bytes:
        raise ValueError("Audio file is empty.")
    suffix = Path(file_name).suffix.lower() or ".audio"
    temporary_path = ""
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temporary_file:
            temporary_file.write(audio_bytes)
            temporary_path = temporary_file.name
        waveform = decode_audio(temporary_path, sampling_rate=SAMPLE_RATE)
    finally:
        if temporary_path:
            Path(temporary_path).unlink(missing_ok=True)

    if waveform.size < SAMPLE_RATE // 2:
        raise ValueError("Audio must be at least 0.5 seconds long.")
    return np.asarray(waveform, dtype=np.float32)


def analyze_waveform(
    waveform: np.ndarray,
    file_name: str = "",
    sample_rate: int = SAMPLE_RATE,
) -> AcousticFeatures:
    """Measure waveform features and conservatively classify dry vocal audio."""
    samples = np.asarray(waveform, dtype=np.float32).flatten()
    if samples.size < sample_rate // 2:
        raise ValueError("Audio must be at least 0.5 seconds long.")

    samples = np.nan_to_num(samples)
    duration = samples.size / sample_rate
    rms = float(np.sqrt(np.mean(np.square(samples))) + 1e-12)
    loudness_dbfs = 20 * np.log10(rms)
    clipping_ratio = float(np.mean(np.abs(samples) >= 0.99))
    zero_crossing_rate = float(np.mean(np.signbit(samples[1:]) != np.signbit(samples[:-1])))

    frame_size = 2048
    hop_size = 512
    usable_size = max(frame_size, samples.size - ((samples.size - frame_size) % hop_size))
    padded = np.pad(samples, (0, max(0, usable_size - samples.size)))
    frames = np.lib.stride_tricks.sliding_window_view(padded, frame_size)[::hop_size]
    frame_rms = np.sqrt(np.mean(np.square(frames), axis=1) + 1e-12)
    peak_rms = float(np.max(frame_rms))
    silence_threshold = max(peak_rms * 0.03, 1e-5)
    silence_ratio = float(np.mean(frame_rms < silence_threshold))

    sampled_frames = frames[:: max(1, len(frames) // 160)]
    window = np.hanning(frame_size)
    spectrum = np.abs(np.fft.rfft(sampled_frames * window, axis=1)) + 1e-12
    frequencies = np.fft.rfftfreq(frame_size, 1 / sample_rate)
    centroid = np.sum(spectrum * frequencies, axis=1) / np.sum(spectrum, axis=1)
    spectral_centroid = float(np.median(centroid))
    flatness = np.exp(np.mean(np.log(spectrum), axis=1)) / np.mean(spectrum, axis=1)
    spectral_flatness = float(np.median(flatness))

    onset_strength = np.maximum(np.diff(frame_rms, prepend=frame_rms[0]), 0)
    onset_threshold = float(np.mean(onset_strength) + 1.5 * np.std(onset_strength))
    onset_count = int(np.sum(onset_strength > onset_threshold))
    estimated_bpm = onset_count / max(duration, 1.0) * 60
    while estimated_bpm > 180:
        estimated_bpm /= 2
    while 0 < estimated_bpm < 55:
        estimated_bpm *= 2

    normalized_name = Path(file_name).stem.lower()
    dry_vocal_name_hint = any(
        hint in normalized_name
        for hint in ("干声", "人声", "清唱", "vocal", "acapella", "a cappella")
    )
    # A mono mix with soft accompaniment can resemble a dry voice in simple spectral
    # statistics. Only make the strong dry-vocal claim when the user filename says so;
    # otherwise conservatively report mixed audio instead of inventing an a-cappella result.
    is_dry_vocal = dry_vocal_name_hint
    confidence = 0.88 if dry_vocal_name_hint else 0.72

    return AcousticFeatures(
        duration_seconds=round(duration, 2),
        loudness_dbfs=round(float(loudness_dbfs), 2),
        estimated_bpm=round(float(estimated_bpm), 1),
        silence_ratio=round(silence_ratio, 3),
        spectral_centroid_hz=round(spectral_centroid, 1),
        spectral_flatness=round(spectral_flatness, 3),
        zero_crossing_rate=round(zero_crossing_rate, 3),
        clipping_ratio=round(clipping_ratio, 4),
        sound_profile="dry_vocal" if is_dry_vocal else "mixed_or_instrumental",
        profile_confidence=confidence,
    )


def create_music_dna_from_audio(features: AcousticFeatures, has_lyrics: bool) -> MusicDNA:
    """Map measured features to cautious DNA statements without inventing instruments."""
    if features.sound_profile == "dry_vocal":
        genre = "Possible dry-vocal reference based on the file name; verify manually"
        vocal = "Lyrical content appears present; vocal character is uncertain"
        instrument = "No reliable accompaniment detected; no specific instrument is claimed"
    else:
        genre = "Mixed audio reference; genre requires human confirmation"
        vocal = (
            "Transcribable lyrical content detected; vocal character is uncertain"
            if has_lyrics
            else "Vocal presence and character are uncertain from the current analysis"
        )
        instrument = "Accompaniment may be present; specific instruments cannot be confirmed"

    overall_level = (
        "higher measured overall level"
        if features.loudness_dbfs > -16
        else "lower measured overall level"
    )
    spectral_balance = (
        "brighter measured spectral balance"
        if features.spectral_centroid_hz > 2200
        else "warmer measured spectral balance"
    )
    clipping_warning = (
        "Reduce clipping before production"
        if features.clipping_ratio > 0.005
        else "Avoid over-compression and preserve the measured dynamics"
    )
    return MusicDNA(
        genre=genre,
        emotion=(
            f"Acoustic profile: {overall_level}; {spectral_balance}. "
            "Emotional mood is uncertain from acoustic analysis alone"
        ),
        vocal=vocal,
        instrument=instrument,
        structure="Detailed section structure cannot be reliably confirmed",
        audience="Audience cannot be inferred reliably from waveform alone",
        negative_elements=clipping_warning,
    )


def analyze_audio_bytes(audio_bytes: bytes, file_name: str) -> tuple[np.ndarray, AcousticFeatures]:
    """Decode and analyze one uploaded audio file."""
    waveform = decode_uploaded_audio(audio_bytes, file_name)
    return waveform, analyze_waveform(waveform, file_name=file_name)
