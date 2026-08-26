"""Smoke tests for the Streamlit application."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from cloud_gateway.api_models import LyricGenerationResult
from cloud_gateway.lyric_validation import LyricValidationIssue, validate_lyric_versions
from cloud_gateway.orchestrator import compile_suno_prompt
from cloud_gateway.providers import (
    FakeAudioUnderstandingProvider,
    FakeTextGenerationProvider,
)
from cloud_gateway.resolver import resolve_music_dna
from cloud_gateway.schemas import AudioProviderInput, LyricGenerationInput
from music_dna_agent.acoustic import AcousticFeatures
from music_dna_agent.ai_generation import AIOriginalResult
from music_dna_agent.ai_provider import AITextResult, AIUsage
from music_dna_agent.analyzer import AnalysisContext, MusicDNA, SongReference
from music_dna_agent.audio_pipeline import UploadedAudioAnalysis
from music_dna_agent.audio_preparation import AudioPreparationError, PreparedAudio
from music_dna_agent.cloud_client import CloudGatewayError
from music_dna_agent.cloud_job_store import CloudJobReference, CloudJobStore
from music_dna_agent.cloud_models import (
    AnalysisJob,
    DeepAnalysisResult,
    GatewayCapabilities,
    LyricGeneration,
    QuotaResponse,
)
from music_dna_agent.database import DATABASE_FILENAME
from music_dna_agent.installation_identity import InstallationIdentity
from music_dna_agent.lyric_versions import generate_five_lyric_versions
from music_dna_agent.prompt_optimizer import PromptOptimizationResult
from music_dna_agent.templates import create_template, get_template, list_templates
from music_dna_agent.transcription import LyricsTranscript

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
APP_TIMEOUT = 40


def _widget(widgets, label: str):
    return next(widget for widget in widgets if widget.label == label)


def _open_original_music(app: AppTest, language: str = "zh") -> AppTest:
    navigation_label = "Navigation / 导航"
    work_mode_label = "选择功能" if language == "zh" else "Choose a function"
    _widget(app.radio, navigation_label).set_value("analyze").run(timeout=APP_TIMEOUT)
    _widget(app.radio, work_mode_label).set_value("manual").run(timeout=APP_TIMEOUT)
    return app


def _template_payload(**overrides: object) -> dict[str, object]:
    result: dict[str, object] = {
        "version": 1,
        "song_count": 2,
        "reference_styles": ["City Pop", "J-Pop"],
        "target_age": "25–34",
        "usage": "短视频 Short video",
        "theme": "城市夜色与错过的爱情",
    }
    result.update(overrides)
    return result


def _audio_result(prompt: str) -> UploadedAudioAnalysis:
    return UploadedAudioAnalysis(
        file_name="quality-test.wav",
        features=AcousticFeatures(
            duration_seconds=30.0,
            loudness_dbfs=-14.0,
            estimated_bpm=118.0,
            silence_ratio=0.02,
            spectral_centroid_hz=2200.0,
            spectral_flatness=0.15,
            zero_crossing_rate=0.08,
            clipping_ratio=0.0,
            sound_profile="full_mix",
            profile_confidence=0.9,
        ),
        dna=MusicDNA(
            genre="City Pop",
            emotion="Nostalgic and bright",
            vocal="Young male vocal",
            instrument="Synth, bass and guitar",
            structure="Verse - Chorus - Bridge",
            audience="25–34",
            negative_elements="no harsh vocals",
        ),
        transcript=LyricsTranscript(text="", language="zh", language_probability=0.0),
        reference_lyrics="",
        lyric_source="recognized",
        lyric_versions=[],
        suno_prompt=prompt,
        negative_prompt="no harsh vocals",
    )


def _visible_text(app: AppTest) -> str:
    element_groups = (
        app.markdown,
        app.warning,
        app.error,
        app.caption,
        app.info,
        app.subheader,
    )
    return "\n".join(str(element.value) for group in element_groups for element in group)


def _seed_original_results(app: AppTest, prompts: list[str]) -> AppTest:
    app.session_state["ai_original_results"] = [
        AIOriginalResult(suno_prompt=prompt, negative_prompt="no harsh vocals", lyrics=[])
        for prompt in prompts
    ]
    app.session_state["ai_original_songs"] = [
        SongReference(f"Song {index}", "City Pop") for index in range(1, len(prompts) + 1)
    ]
    app.session_state["ai_original_context"] = AnalysisContext(
        "25–34",
        "短视频 Short video",
        "城市夜色",
    )
    return app.run(timeout=APP_TIMEOUT)


class _FakeIdentityStore:
    def __init__(self) -> None:
        self.identity = InstallationIdentity("fake-installation-uuid")

    def load_or_create(self) -> InstallationIdentity:
        return self.identity

    def save(self, identity: InstallationIdentity) -> None:
        self.identity = identity


class _FakeUICloudClient:
    def __init__(self) -> None:
        self.base_url = "http://gateway.test"
        self.identity_store = _FakeIdentityStore()
        self.register_calls = 0
        self.invalidate_calls = 0
        self.create_calls = 0
        self.last_duration_seconds = None
        self.last_prepared_audio = None
        self.expected_audio_bytes = b"local-test-audio"
        self.expected_prepared_name = "fixture.wav"
        self.lyric_create_calls = 0
        self.lyric_generation = None
        self.analysis_job = None
        audio = FakeAudioUnderstandingProvider()
        self.text_provider = FakeTextGenerationProvider()
        provider_result = audio.analyze(
            AudioProviderInput(audio_hash="0" * 64, duration_seconds=None)
        )
        dna = provider_result.music_dna
        lyric_dna = provider_result.lyric_dna
        resolved = resolve_music_dna(None, dna)
        self.result = DeepAnalysisResult(
            music_dna=dna,
            lyric_dna=lyric_dna,
            resolved_music_dna=resolved,
            suno_prompt=compile_suno_prompt(resolved),
            chinese_reference="Fake 中文参考",
            lyric_versions=[],
            is_fake=True,
            usage=provider_result.usage,
        )

    def register(self, invite_code: str) -> InstallationIdentity:
        assert invite_code == "fake-invite"
        self.register_calls += 1
        identity = InstallationIdentity(
            "fake-installation-uuid",
            "fake-installation-id",
            "opaque-test-token",
            self.base_url,
        )
        self.identity_store.identity = identity
        return identity

    def identity(self) -> InstallationIdentity:
        identity = self.identity_store.load_or_create()
        if identity.registered_for(self.base_url):
            return identity
        unregistered = InstallationIdentity(identity.installation_uuid, gateway_url=self.base_url)
        self.identity_store.save(unregistered)
        return unregistered

    def invalidate_registration(self) -> InstallationIdentity:
        self.invalidate_calls += 1
        identity = InstallationIdentity(
            self.identity_store.identity.installation_uuid,
            gateway_url=self.base_url,
        )
        self.identity_store.save(identity)
        return identity

    def get_quota(self) -> QuotaResponse:
        return QuotaResponse(
            limit=15,
            used=self.create_calls,
            reserved=0,
            remaining=15 - self.create_calls,
            reset_at=datetime.now().astimezone(),
        )

    def get_capabilities(self) -> GatewayCapabilities:
        return GatewayCapabilities(
            audio_provider="fake",
            audio_model="fake-audio-v1",
            is_fake=True,
            max_audio_size_bytes=10 * 1024 * 1024,
            max_audio_duration_seconds=10_800,
            supported_audio_formats=["wav", "mp3", "m4a"],
            audio_preprocessing_supported=False,
            lyrics_generation_supported=True,
            text_provider="fake_text",
            text_model="fake-text-v2",
        )

    def find_job_by_source_hash(self, source_audio_hash: str) -> AnalysisJob:
        if self.analysis_job and self.analysis_job.source_audio_hash == source_audio_hash:
            return self.analysis_job
        raise CloudGatewayError("JOB_NOT_FOUND", "No matching job.", 404)

    def create_analysis_job(
        self,
        *,
        prepared_audio: PreparedAudio,
        request_id: str,
        source_audio_hash: str | None = None,
        reference_lyrics: str = "",
    ) -> AnalysisJob:
        assert prepared_audio.audio_bytes == self.expected_audio_bytes
        assert prepared_audio.prepared_name == self.expected_prepared_name
        self.create_calls += 1
        self.last_duration_seconds = prepared_audio.duration_seconds
        self.last_prepared_audio = prepared_audio
        now = datetime.now().astimezone()
        self.analysis_job = AnalysisJob(
            id="fake-job-id",
            installation_id="fake-installation-id",
            request_id=request_id,
            source_audio_hash=source_audio_hash,
            audio_hash="0" * 64,
            status="completed",
            current_step="completed",
            file_size_bytes=prepared_audio.prepared_size_bytes,
            provider="fake",
            audio_model="fake-audio-v1",
            text_model=None,
            created_at=now,
            started_at=now,
            completed_at=now,
            latency_ms=1,
            pipeline_version="fake-v1",
            result=self.result,
        )
        return self.analysis_job

    def poll_job(self, job_id: str) -> AnalysisJob:
        raise AssertionError(f"Completed fake jobs must not be polled: {job_id}")

    def get_job(self, job_id: str) -> AnalysisJob:
        if not self.analysis_job or self.analysis_job.id != job_id:
            raise CloudGatewayError("JOB_NOT_FOUND", "No matching job.", 404)
        return self.analysis_job

    def get_latest_lyric_generation(self, job_id: str) -> LyricGeneration:
        if not self.lyric_generation or self.lyric_generation.analysis_job_id != job_id:
            raise CloudGatewayError("LYRIC_GENERATION_NOT_FOUND", "No lyrics found.", 404)
        return self.lyric_generation

    def create_lyric_generation(
        self,
        job_id: str,
        *,
        request_id: str,
        reference_lyrics: str = "",
        theme: str = "",
        language: str = "zh",
    ) -> LyricGeneration:
        self.lyric_create_calls += 1
        target_structure = list(self.result.lyric_dna.structure)
        provider_result = self.text_provider.generate_lyrics(
            LyricGenerationInput(
                music_dna=self.result.music_dna,
                resolved_music_dna=self.result.resolved_music_dna,
                lyric_dna=self.result.lyric_dna,
                professional_prompt=self.result.suno_prompt,
                target_structure=target_structure,
                reference_lyrics=reference_lyrics,
                theme=theme,
                language=language,
            )
        )
        issues = validate_lyric_versions(
            provider_result.lyrics,
            target_structure=target_structure,
            reference_lyrics=reference_lyrics,
        )
        now = datetime.now().astimezone()
        self.lyric_generation = LyricGeneration(
            id=f"fake-lyric-generation-{self.lyric_create_calls}",
            analysis_job_id=job_id,
            request_id=request_id,
            status="completed",
            provider=self.text_provider.name,
            model=self.text_provider.model,
            input_fingerprint="0" * 64,
            created_at=now,
            completed_at=now,
            result=LyricGenerationResult(
                lyrics=provider_result.lyrics,
                validation_issues=issues,
            ),
            usage=provider_result.usage,
        )
        return self.lyric_generation

    def get_lyric_generation(self, generation_id: str) -> LyricGeneration:
        if not self.lyric_generation or self.lyric_generation.id != generation_id:
            raise CloudGatewayError("LYRIC_GENERATION_NOT_FOUND", "No lyrics found.", 404)
        return self.lyric_generation

    def poll_lyric_generation(self, generation_id: str) -> LyricGeneration:
        return self.get_lyric_generation(generation_id)


class _RealUICloudClient(_FakeUICloudClient):
    def __init__(self) -> None:
        super().__init__()
        music_dna = self.result.music_dna.model_copy(
            update={"is_fake": False, "provider": "aliyun_bailian", "model": "qwen3.5-omni-plus"}
        )
        resolved = self.result.resolved_music_dna.model_copy(update={"music_dna": music_dna})
        self.result = self.result.model_copy(
            update={
                "music_dna": music_dna,
                "resolved_music_dna": resolved,
                "is_fake": False,
                "lyric_versions": [],
                "chinese_reference": "风格：Mandopop；氛围：温暖、深夜",
            }
        )
        self.register("fake-invite")

    def get_capabilities(self) -> GatewayCapabilities:
        return GatewayCapabilities(
            audio_provider="bailian",
            audio_model="qwen3.5-omni-plus",
            is_fake=False,
            max_audio_size_bytes=10 * 1024 * 1024,
            max_audio_duration_seconds=10_800,
            supported_audio_formats=["wav", "mp3", "m4a"],
            audio_preprocessing_supported=True,
            lyrics_generation_supported=False,
        )


class _AsyncRealUICloudClient(_RealUICloudClient):
    def __init__(self) -> None:
        super().__init__()
        self.status = "running"
        self.get_calls = 0
        self.poll_calls = 0
        self.find_calls = 0
        self.has_existing_job = False

    def _job(self, status: str) -> AnalysisJob:
        now = datetime.now().astimezone()
        return AnalysisJob(
            id="async-job-id",
            installation_id="fake-installation-id",
            request_id="stable-request-id",
            audio_hash="0" * 64,
            status=status,
            current_step=status,
            file_size_bytes=len(self.expected_audio_bytes),
            provider="bailian",
            audio_model="qwen3.5-omni-plus",
            created_at=now,
            started_at=now,
            completed_at=now if status == "completed" else None,
            pipeline_version="test-v1",
            result=self.result if status == "completed" else None,
        )

    def create_analysis_job(
        self,
        *,
        prepared_audio: PreparedAudio,
        request_id: str,
        source_audio_hash: str | None = None,
        reference_lyrics: str = "",
    ) -> AnalysisJob:
        self.create_calls += 1
        self.last_prepared_audio = prepared_audio
        self.has_existing_job = True
        return self._job("pending")

    def poll_job(self, job_id: str) -> AnalysisJob:
        assert job_id == "async-job-id"
        self.poll_calls += 1
        return self._job(self.status)

    def get_job(self, job_id: str) -> AnalysisJob:
        assert job_id == "async-job-id"
        self.get_calls += 1
        return self._job(self.status)

    def find_job_by_source_hash(self, source_audio_hash: str) -> AnalysisJob:
        self.find_calls += 1
        if not self.has_existing_job:
            raise CloudGatewayError("JOB_NOT_FOUND", "No matching job.", 404)
        return self._job(self.status)


class _LimitedRealUICloudClient(_RealUICloudClient):
    def get_capabilities(self) -> GatewayCapabilities:
        return GatewayCapabilities(
            audio_provider="bailian",
            audio_model="qwen3.5-omni-plus",
            is_fake=False,
            max_audio_size_bytes=10,
            max_audio_duration_seconds=60,
            supported_audio_formats=["wav", "mp3", "m4a"],
            audio_preprocessing_supported=True,
        )


class _UnavailableCapabilitiesClient(_RealUICloudClient):
    def get_capabilities(self) -> GatewayCapabilities:
        raise CloudGatewayError("GATEWAY_UNAVAILABLE", "safe unavailable", 503)


class _MismatchedGatewayClient(_FakeUICloudClient):
    def __init__(self) -> None:
        super().__init__()
        self.base_url = "https://api.musicdnaai.com"
        self.identity_store.identity = InstallationIdentity(
            "stable-installation-uuid",
            "local-installation-id",
            "local-opaque-token",
            "http://127.0.0.1:8765",
        )
        self.capabilities_calls = 0

    def get_capabilities(self) -> GatewayCapabilities:
        self.capabilities_calls += 1
        raise AssertionError("A token from another Gateway must not be sent.")


class _UnauthorizedCapabilitiesClient(_RealUICloudClient):
    def get_capabilities(self) -> GatewayCapabilities:
        raise CloudGatewayError("UNAUTHORIZED_INSTALLATION", "private response", 401)


class _UnauthorizedQuotaClient(_RealUICloudClient):
    def get_quota(self) -> QuotaResponse:
        raise CloudGatewayError("UNAUTHORIZED_INSTALLATION", "private response", 401)


def _select_online_provider(app: AppTest, provider: str) -> AppTest:
    _widget(app.selectbox, "AI 服务").set_value(provider).run(timeout=APP_TIMEOUT)
    label_prefix = "百炼 API Key" if provider == "aliyun_bailian" else "OpenAI API Key"
    next(widget for widget in app.text_input if widget.label.startswith(label_prefix)).set_value(
        f"fake-{provider}-key"
    ).run(timeout=APP_TIMEOUT)
    return app


@pytest.fixture(autouse=True)
def disable_fragment_timer(monkeypatch: pytest.MonkeyPatch) -> None:
    """AppTest cannot finish while a run-every fragment timer is active."""
    monkeypatch.setenv("MUSIC_DNA_DISABLE_AUTO_REFRESH", "1")


def test_dashboard_starts_without_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert app.title[0].value == "首页 Dashboard"
    assert app.metric[0].value == "0"
    assert app.button[0].label == "＋ 打开音乐工作台"
    assert app.selectbox[0].label == "语言 / Language"


def test_dashboard_button_opens_music_studio_and_navigation_survives_reruns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)

    _widget(app.button, "＋ 打开音乐工作台").click().run(timeout=APP_TIMEOUT)

    assert app.title[0].value == "音乐工作台 Music Studio"
    assert _widget(app.radio, "Navigation / 导航").value == "analyze"
    assert _widget(app.radio, "选择功能").value == "upload"

    _widget(app.radio, "选择功能").set_value("manual").run(timeout=APP_TIMEOUT)
    app.run(timeout=APP_TIMEOUT)

    assert app.title[0].value == "音乐工作台 Music Studio"
    assert _widget(app.radio, "Navigation / 导航").value == "analyze"
    assert _widget(app.radio, "选择功能").value == "manual"
    assert any(subheader.value == "模板" for subheader in app.subheader)
    assert any(button.label == "生成原创歌曲提示词" for button in app.button)


def test_language_switch_preserves_music_studio_and_original_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    _widget(app.button, "＋ 打开音乐工作台").click().run(timeout=APP_TIMEOUT)
    _widget(app.radio, "选择功能").set_value("manual").run(timeout=APP_TIMEOUT)

    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)

    assert app.title[0].value == "Music Studio 音乐工作台"
    assert _widget(app.radio, "Navigation / 导航").value == "analyze"
    assert _widget(app.radio, "Choose a function").value == "manual"
    assert any(subheader.value == "Templates" for subheader in app.subheader)
    assert any(button.label == "Generate Original Song Prompt" for button in app.button)

    _widget(app.radio, "Choose a function").set_value("upload").run(timeout=APP_TIMEOUT)
    assert _widget(app.radio, "Choose a function").value == "upload"
    assert any(button.label == "Start Song Analysis" for button in app.button)


def test_user_can_open_analysis_and_add_multiple_songs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)

    navigation = next(radio for radio in app.radio if radio.label == "Navigation / 导航")
    navigation.set_value("analyze").run(timeout=APP_TIMEOUT)
    input_method = next(radio for radio in app.radio if radio.label == "选择功能")
    assert input_method.value == "upload"
    assert any(button.label == "开始分析歌曲" for button in app.button)

    input_method.set_value("manual").run(timeout=APP_TIMEOUT)
    app.number_input[0].set_value(2).run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert app.title[0].value == "音乐工作台 Music Studio"
    assert len([widget for widget in app.text_input if widget.label == "歌曲项目名称"]) == 2
    assert len([widget for widget in app.text_input if widget.label == "希望的音乐风格"]) == 2
    assert app.button[-1].label == "生成原创歌曲提示词"

    names = [widget for widget in app.text_input if widget.label == "歌曲项目名称"]
    styles = [widget for widget in app.text_input if widget.label == "希望的音乐风格"]
    names[0].set_value("回到小村落")
    styles[0].set_value("中文民谣")
    names[1].set_value("向前走")
    styles[1].set_value("流行摇滚")
    app.text_area[0].set_value("故乡与成长")
    app.button[-1].click().run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert app.header[0].value == "原创歌曲生成结果"
    assert any("回到小村落" in expander.label for expander in app.expander)
    assert any("向前走" in expander.label for expander in app.expander)
    assert any("Suno Prompt" in subheader.value for subheader in app.subheader)
    assert any("禁止提示词" in subheader.value for subheader in app.subheader)
    assert any("两版完整歌词" in subheader.value for subheader in app.subheader)
    assert any(button.label == "重新生成两版歌词" for button in app.button)


def test_original_music_shows_explainable_prompt_quality_without_missing_fields(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    app.session_state["ai_original_results"] = [
        AIOriginalResult(
            suno_prompt=(
                "2000s City Pop, 118 BPM, young male vocal, synth / bass / guitar, "
                "nostalgic and bright"
            ),
            negative_prompt="no harsh vocals",
            lyrics=[],
        )
    ]
    app.session_state["ai_original_songs"] = [SongReference("城市夜色", "City Pop")]
    app.session_state["ai_original_context"] = AnalysisContext("25–34", "个人创作", "城市夜色")
    app.run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert not app.exception
    assert "Prompt 质量分析" in visible
    assert "已识别信息" in visible
    assert "✅ **风格**" in visible
    assert "2000s City Pop" in visible
    assert "118 BPM" in visible
    assert "young male vocal" in visible
    assert "synth / bass / guitar" in visible
    assert "可以增强" in visible
    assert "Missing" not in visible
    assert "缺少" not in visible


def test_analyze_music_uses_the_same_prompt_quality_component(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["audio_analyses"] = [
        _audio_result(
            "City Pop, 118 BPM, young male vocal, synth / bass / guitar, nostalgic and bright"
        )
    ]
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert not app.exception
    assert "Prompt 质量分析" in visible
    assert "✅ **节奏**" in visible
    assert "✅ **人声**" in visible
    assert "Missing" not in visible


def test_analyzed_music_displays_five_lyric_versions_across_rerun_and_language(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    reference_lyrics = "故乡的月光照着回家的路"
    result = replace(
        _audio_result("Tempo: Estimated 118 BPM"),
        transcript=LyricsTranscript(reference_lyrics, "zh", 0.92),
        reference_lyrics=reference_lyrics,
        lyric_versions=generate_five_lyric_versions(reference_lyrics),
    )
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["audio_analyses"] = [result]
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert any(subheader.value == "根据歌词主题生成的 5 个新版本" for subheader in app.subheader)
    assert all(
        any(expander.label == version.title for expander in app.expander)
        for version in result.lyric_versions
    )
    assert any("[Verse]" in code.value and "[Chorus]" in code.value for code in app.code)

    app.run(timeout=APP_TIMEOUT)
    assert all(
        any(expander.label == version.title for expander in app.expander)
        for version in result.lyric_versions
    )

    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)
    assert not app.exception
    assert any(
        subheader.value == "Five new lyric drafts generated from the lyric themes"
        for subheader in app.subheader
    )
    assert all(
        any(expander.label == version.title for expander in app.expander)
        for version in result.lyric_versions
    )


def test_analyzed_music_explains_when_lyric_versions_are_unavailable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["audio_analyses"] = [_audio_result("Tempo: Estimated 118 BPM")]
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert not app.exception
    assert "暂未生成歌词版本" in visible
    assert "上传、粘贴准确歌词后重新分析" in visible
    assert "None" not in visible

    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)
    assert "No lyric drafts are available" in _visible_text(app)


def test_empty_prompt_quality_is_safe_and_non_judgmental(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    app.session_state["ai_original_results"] = [
        AIOriginalResult(suno_prompt="", negative_prompt="", lyrics=[])
    ]
    app.session_state["ai_original_songs"] = [SongReference("空 Prompt 测试")]
    app.session_state["ai_original_context"] = AnalysisContext("25–34", "个人创作", "")
    app.run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert not app.exception
    assert "Prompt 质量分析" in visible
    assert "可以增强" in visible
    assert "风险提示" in visible
    assert "Prompt 目前为空" in visible
    assert "Missing" not in visible


def test_fake_cloud_ui_registers_shows_quota_and_only_runs_after_click(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    fake_client = _FakeUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: fake_client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    app.session_state["audio_analyses"] = [
        replace(_audio_result("Estimated 118 BPM"), file_name="fixture.wav")
    ]
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert fake_client.create_calls == 0
    assert any(expander.label == "AI 深度分析" for expander in app.expander)
    _widget(app.text_input, "测试邀请码").set_value("fake-invite").run(timeout=APP_TIMEOUT)
    _widget(app.button, "连接 AI 云端服务").click().run(timeout=APP_TIMEOUT)

    assert any(metric.label == "今日可用" for metric in app.metric)
    quota = next(metric for metric in app.metric if metric.label == "今日可用")
    assert quota.value == "15 / 15"
    assert fake_client.register_calls == 1
    assert fake_client.identity_store.identity.gateway_url == "http://gateway.test"
    assert app.session_state["cloud-invite-code"] == ""
    assert fake_client.create_calls == 0

    app.run(timeout=APP_TIMEOUT)
    assert fake_client.register_calls == 1
    assert not [widget for widget in app.text_input if widget.label == "测试邀请码"]

    _widget(app.button, "运行 Fake AI 深度分析").click().run(timeout=APP_TIMEOUT)
    assert fake_client.create_calls == 1
    assert fake_client.last_duration_seconds == 30.0
    assert "Fake AI Music DNA" in _visible_text(app)
    assert "Fake Suno Prompt" in _visible_text(app)
    assert "AI 五版完整歌词" in _visible_text(app)
    assert fake_client.text_provider.call_count == 0
    assert not [expander for expander in app.expander if "Fake" in expander.label]

    _widget(app.button, "生成 5 版 AI 完整歌词").click().run(timeout=APP_TIMEOUT)
    assert fake_client.lyric_create_calls == 1
    assert fake_client.text_provider.call_count == 1
    visible = _visible_text(app)
    assert all(
        title in visible
        for title in (
            "结构贴合版",
            "押韵工整版",
            "自然去 AI 感版",
            "副歌记忆点版",
            "艺术表达版",
        )
    )
    assert "reference_structure" not in visible

    app.run(timeout=APP_TIMEOUT)
    assert fake_client.create_calls == 1
    assert fake_client.lyric_create_calls == 1
    assert fake_client.text_provider.call_count == 1


def test_fake_cloud_result_coexists_with_existing_local_analysis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    fake_client = _FakeUICloudClient()
    fake_client.register("fake-invite")
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: fake_client)
    local_prompt = "Tempo: Estimated 118 BPM"
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    app.session_state["audio_analyses"] = [_audio_result(local_prompt)]
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    _widget(app.button, "运行 Fake AI 深度分析").click().run(timeout=APP_TIMEOUT)

    assert fake_client.create_calls == 1
    assert any(code.value == local_prompt for code in app.code)
    assert "Fake Suno Prompt" in _visible_text(app)
    assert "可直接用于 Suno" in _visible_text(app)
    assert (
        any(subheader.value == "根据歌词主题生成的 5 个新版本" for subheader in app.subheader)
        is False
    )
    assert app.session_state["audio_analyses"][0].suno_prompt == local_prompt


def test_release_onboarding_and_state_based_next_steps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(
        timeout=APP_TIMEOUT
    )

    visible = _visible_text(app)
    assert any(expander.label == "第一次使用？" for expander in app.expander)
    assert "先上传一首你喜欢的参考歌曲" in visible

    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    app.run(timeout=APP_TIMEOUT)
    assert "歌曲已准备好" in _visible_text(app)

    app.session_state["audio_analyses"] = [
        replace(_audio_result("Estimated 118 BPM"), file_name="fixture.wav")
    ]
    app.run(timeout=APP_TIMEOUT)
    assert "基础分析完成" in _visible_text(app)


def test_release_cloud_summary_prompt_hierarchy_and_unknown_values(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _RealUICloudClient()
    unknown_vocal = client.result.music_dna.vocal.model_copy(
        update={"value": None, "status": "unknown"}
    )
    unknown_instrumentation = client.result.music_dna.instrumentation.model_copy(
        update={"value": None, "status": "unknown"}
    )
    music_dna = client.result.music_dna.model_copy(
        update={"vocal": unknown_vocal, "instrumentation": unknown_instrumentation}
    )
    resolved = client.result.resolved_music_dna.model_copy(update={"music_dna": music_dna})
    client.result = client.result.model_copy(
        update={"music_dna": music_dna, "resolved_music_dna": resolved}
    )
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(
        timeout=APP_TIMEOUT
    )
    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert "这首歌是什么感觉？" in visible
    assert "可直接用于 Suno" in visible
    assert "复制 Suno 提示词" in visible
    assert "中文内容帮助你理解，不需要复制到 Suno" in visible
    summary_labels = [caption.value for caption in app.caption]
    assert "人声" not in summary_labels
    assert "乐器" not in summary_labels
    assert any(expander.label == "查看专业分析" for expander in app.expander)
    assert client.create_calls == 1


def test_release_five_lyric_names_localize_without_exposing_internal_ids(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _FakeUICloudClient()
    client.register("fake-invite")
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(
        timeout=APP_TIMEOUT
    )
    _widget(app.button, "运行 Fake AI 深度分析").click().run(timeout=APP_TIMEOUT)
    _widget(app.button, "生成 5 版 AI 完整歌词").click().run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert all(
        title in visible
        for title in (
            "结构贴合版",
            "押韵工整版",
            "自然去 AI 感版",
            "副歌记忆点版",
            "艺术表达版",
        )
    )
    assert "reference_structure" not in visible
    assert "rhyme_parallelism" not in visible
    assert any("[Verse" in code.value and "[Chorus" in code.value for code in app.code)

    _widget(app.selectbox, "语言 / Language").set_value("English").run(
        timeout=APP_TIMEOUT
    )
    english = _visible_text(app)
    assert all(
        title in english
        for title in (
            "Structure Match",
            "Rhyme & Parallelism",
            "Natural / Anti-AI",
            "Hook Focus",
            "Artistic",
        )
    )
    assert client.lyric_create_calls == 1
    assert client.text_provider.call_count == 1


def test_gateway_switch_preserves_uuid_and_shows_registration_without_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _MismatchedGatewayClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)

    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    identity = client.identity_store.identity
    assert identity.installation_uuid == "stable-installation-uuid"
    assert identity.installation_id == ""
    assert identity.token == ""
    assert identity.gateway_url == "https://api.musicdnaai.com"
    assert _widget(app.text_input, "测试邀请码")
    assert _widget(app.button, "连接 AI 云端服务").disabled
    assert client.capabilities_calls == 0
    assert client.register_calls == 0
    assert client.create_calls == 0
    assert client.text_provider.call_count == 0


@pytest.mark.parametrize(
    "client_type", [_UnauthorizedCapabilitiesClient, _UnauthorizedQuotaClient]
)
def test_unauthorized_cloud_connection_invalidates_registration_and_reconnects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    client_type,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = client_type()
    original_uuid = client.identity_store.identity.installation_uuid
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)

    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    identity = client.identity_store.identity
    assert identity.installation_uuid == original_uuid
    assert identity.installation_id == ""
    assert identity.token == ""
    assert identity.gateway_url == client.base_url
    assert client.invalidate_calls == 1
    assert "当前 AI 云端连接已失效，请重新输入邀请码连接" in visible
    assert "UNAUTHORIZED_INSTALLATION" in visible
    assert "private response" not in visible
    assert _widget(app.text_input, "测试邀请码")
    assert client.register_calls == 1  # Initial test setup registration only.
    assert client.create_calls == 0
    assert client.text_provider.call_count == 0


def test_production_identity_renders_real_capabilities_and_quota_without_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _RealUICloudClient()
    client.base_url = "https://api.musicdnaai.com"
    client.identity_store.identity = InstallationIdentity(
        "production-uuid",
        "production-id",
        "production-opaque-token",
        "https://api.musicdnaai.com/",
    )
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)

    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    quota = next(metric for metric in app.metric if metric.label == "今日可用")
    assert quota.value == "15 / 15"
    assert "当前为测试模式" not in _visible_text(app)
    assert not [widget for widget in app.text_input if widget.label == "测试邀请码"]
    assert client.create_calls == 0
    assert client.text_provider.call_count == 0


def test_fake_lyric_generation_running_disables_repeat_and_shows_validation_issues(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _FakeUICloudClient()
    client.register("fake-invite")
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)
    _widget(app.button, "运行 Fake AI 深度分析").click().run(timeout=APP_TIMEOUT)
    _widget(app.button, "生成 5 版 AI 完整歌词").click().run(timeout=APP_TIMEOUT)

    issue = LyricValidationIssue(
        code="TEST_STRUCTURE_WARNING",
        severity="warning",
        message="Test-only structure warning.",
    )
    result = client.lyric_generation.result.model_copy(
        update={"validation_issues": [issue]}
    )
    client.lyric_generation = client.lyric_generation.model_copy(
        update={"status": "running", "result": result}
    )
    app.session_state["cloud-lyric-generation"] = client.lyric_generation.model_dump()
    app.run(timeout=APP_TIMEOUT)

    assert _widget(app.button, "生成 5 版 AI 完整歌词").disabled
    assert client.text_provider.call_count == 1
    assert "TEST_STRUCTURE_WARNING" in _visible_text(app)


def test_fake_lyric_generation_recovers_in_new_app_without_second_text_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _FakeUICloudClient()
    client.register("fake-invite")
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    first = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    first.session_state["player_audio"] = b"local-test-audio"
    first.session_state["player_name"] = "fixture.wav"
    _widget(first.radio, "Navigation / 导航").set_value("analyze").run(
        timeout=APP_TIMEOUT
    )
    _widget(first.button, "运行 Fake AI 深度分析").click().run(timeout=APP_TIMEOUT)
    _widget(first.button, "生成 5 版 AI 完整歌词").click().run(timeout=APP_TIMEOUT)
    assert client.text_provider.call_count == 1

    restarted = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    restarted.session_state["player_audio"] = b"local-test-audio"
    restarted.session_state["player_name"] = "fixture.wav"
    _widget(restarted.radio, "Navigation / 导航").set_value("analyze").run(
        timeout=APP_TIMEOUT
    )

    visible = _visible_text(restarted)
    assert "结构贴合版" in visible
    assert "艺术表达版" in visible
    assert any("[Verse" in code.value for code in restarted.code)
    assert client.lyric_create_calls == 1
    assert client.text_provider.call_count == 1


def test_real_cloud_mode_shows_consent_readable_dna_prompt_and_no_fake_lyrics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _RealUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert client.create_calls == 0
    assert any(expander.label == "AI 深度分析" for expander in app.expander)
    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert client.create_calls == 1
    assert "Fake Cloud" not in visible
    assert "这首歌是什么感觉？" in visible
    assert any(subheader.value == "可直接用于 Suno" for subheader in app.subheader)
    assert "中文完整参考" in visible
    assert any("Create a" in code.value for code in app.code)
    assert not any(subheader.value == "5 版 Fake 完整歌词" for subheader in app.subheader)
    app.run(timeout=APP_TIMEOUT)
    assert client.create_calls == 1


def test_running_cloud_job_survives_rerun_language_switch_and_completes_without_repost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _AsyncRealUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)

    assert client.create_calls == 1
    assert client.poll_calls == 1
    assert app.session_state["cloud-active-analysis-job"]["job_id"] == "async-job-id"
    assert app.session_state["cloud-active-analysis-job"]["status"] == "running"
    assert _widget(app.button, "开始 AI 深度分析").disabled
    assert "AI 分析仍在云端处理中" in _visible_text(app)

    app.run(timeout=APP_TIMEOUT)
    _widget(app.selectbox, "语言 / Language").set_value("English").run(
        timeout=APP_TIMEOUT
    )
    assert client.create_calls == 1
    assert client.get_calls >= 2
    assert _widget(app.button, "Start AI Deep Analysis").disabled

    client.status = "completed"
    app.run(timeout=APP_TIMEOUT)

    assert client.create_calls == 1
    assert "What does this song feel like?" in _visible_text(app)
    assert app.session_state["cloud-active-analysis-job"]["status"] == "completed"


def test_temporary_get_timeout_preserves_active_job_and_prevents_duplicate_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _AsyncRealUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)
    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)

    def timeout_get(_job_id: str) -> AnalysisJob:
        raise CloudGatewayError("GATEWAY_TIMEOUT", "secret transport details")

    monkeypatch.setattr(client, "get_job", timeout_get)
    app.run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert client.create_calls == 1
    assert app.session_state["cloud-active-analysis-job"]["status"] == "running"
    assert _widget(app.button, "开始 AI 深度分析").disabled
    assert "暂时无法获取云端任务状态" in visible
    assert "secret transport details" not in visible


def test_running_job_does_not_repeat_audio_preparation_or_quota_consumption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _AsyncRealUICloudClient()
    preparation_calls = 0

    @contextmanager
    def fake_prepare(**_kwargs):
        nonlocal preparation_calls
        preparation_calls += 1
        yield PreparedAudio(
            original_name="fixture.flac",
            original_size_bytes=32,
            original_format="flac",
            audio_bytes=b"local-test-audio",
            prepared_name="fixture-ai-analysis.mp3",
            prepared_size_bytes=len(b"local-test-audio"),
            prepared_format="mp3",
            sha256="0" * 64,
            bitrate_kbps=128,
            duration_seconds=30,
            was_transcoded=True,
            reason="unsupported_format",
        )

    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    monkeypatch.setattr("music_dna_agent.ui.prepare_audio_for_cloud", fake_prepare)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"original-unsupported-private-audio"
    app.session_state["player_name"] = "fixture.flac"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)
    app.run(timeout=APP_TIMEOUT)
    app.run(timeout=APP_TIMEOUT)

    assert preparation_calls == 1
    assert client.create_calls == 1
    assert client.get_quota().used == 1


def test_completed_job_recovers_from_local_store_after_desktop_restart_without_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    original_client = _AsyncRealUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: original_client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"same-original-audio"
    app.session_state["player_name"] = "same-song.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)
    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)
    assert original_client.create_calls == 1
    assert (tmp_path / "cloud_jobs.json").exists()

    recovered_client = _AsyncRealUICloudClient()
    recovered_client.status = "completed"
    recovered_client.has_existing_job = True
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: recovered_client)
    reopened = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    reopened.session_state["player_audio"] = b"same-original-audio"
    reopened.session_state["player_name"] = "same-song.wav"
    _widget(reopened.radio, "Navigation / 导航").set_value("analyze").run(timeout=80)

    assert recovered_client.create_calls == 0
    assert recovered_client.find_calls == 0
    assert recovered_client.get_calls == 1
    assert "这首歌是什么感觉？" in _visible_text(reopened)
    assert "歌词 DNA" in _visible_text(reopened)
    assert _widget(reopened.button, "开始 AI 深度分析").disabled


def test_gateway_source_fallback_rebuilds_missing_local_reference_without_post(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _AsyncRealUICloudClient()
    client.status = "completed"
    client.has_existing_job = True
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"gateway-fallback-audio"
    app.session_state["player_name"] = "fallback.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert client.find_calls == 1
    assert client.create_calls == 0
    assert (tmp_path / "cloud_jobs.json").exists()
    assert app.session_state["cloud-active-analysis-job"]["status"] == "completed"
    assert "这首歌是什么感觉？" in _visible_text(app)
    assert "歌词 DNA" in _visible_text(app)


def test_running_job_recovers_after_restart_without_preparation_or_provider_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _AsyncRealUICloudClient()
    client.has_existing_job = True
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    source_hash = sha256(b"running-recovery-audio").hexdigest()

    CloudJobStore(tmp_path / "cloud_jobs.json").save(
        CloudJobReference(
            source_audio_hash=source_hash,
            job_id="async-job-id",
            request_id="stable-request-id",
            status="running",
            created_at="2026-08-25T10:00:00+08:00",
            updated_at="2026-08-25T10:01:00+08:00",
        )
    )

    def forbidden_prepare(**_kwargs):
        raise AssertionError("Recovery must not run AudioPreparation.")

    monkeypatch.setattr("music_dna_agent.ui.prepare_audio_for_cloud", forbidden_prepare)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"running-recovery-audio"
    app.session_state["player_name"] = "running.flac"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert client.create_calls == 0
    assert client.poll_calls == 0
    assert client.get_calls == 1
    assert _widget(app.button, "开始 AI 深度分析").disabled
    assert "AI 分析仍在云端处理中" in _visible_text(app)


def test_failed_job_recovers_safely_and_does_not_retry_without_click(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _AsyncRealUICloudClient()
    client.status = "failed"
    client.has_existing_job = True
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    source_hash = sha256(b"failed-recovery-audio").hexdigest()
    CloudJobStore(tmp_path / "cloud_jobs.json").save(
        CloudJobReference(
            source_audio_hash=source_hash,
            job_id="async-job-id",
            request_id="stable-request-id",
            status="failed",
            created_at="2026-08-25T10:00:00+08:00",
            updated_at="2026-08-25T10:01:00+08:00",
        )
    )
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"failed-recovery-audio"
    app.session_state["player_name"] = "failed.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert client.create_calls == 0
    assert client.get_calls == 1
    assert "JOB_FAILED" in _visible_text(app)
    assert _widget(app.button, "开始 AI 深度分析").disabled is False


def test_cloud_preflight_offers_local_optimization_for_oversized_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _LimitedRealUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"audio-larger-than-limit"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert "将生成临时分析副本" in visible
    assert "原始音频不会被修改" in visible
    assert _widget(app.button, "开始 AI 深度分析").disabled is False
    assert client.create_calls == 0


@pytest.mark.parametrize("extension", ["flac", "ogg"])
def test_local_formats_unsupported_by_cloud_offer_automatic_preparation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, extension: str
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _RealUICloudClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-format-audio"
    app.session_state["player_name"] = f"fixture.{extension}"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert "将生成临时分析副本" in _visible_text(app)
    assert _widget(app.button, "开始 AI 深度分析").disabled is False
    assert client.create_calls == 0


def test_cloud_ui_sends_only_prepared_audio_after_one_click(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _LimitedRealUICloudClient()
    optimized = b"ID3-optimized"
    client.expected_audio_bytes = optimized
    client.expected_prepared_name = "fixture-ai-analysis.mp3"

    @contextmanager
    def fake_prepare(**_kwargs):
        yield PreparedAudio(
            original_name="fixture.wav",
            original_size_bytes=100,
            original_format="wav",
            audio_bytes=optimized,
            prepared_name="fixture-ai-analysis.mp3",
            prepared_size_bytes=len(optimized),
            prepared_format="mp3",
            sha256="0" * 64,
            bitrate_kbps=128,
            duration_seconds=30,
            was_transcoded=True,
            reason="too_large",
        )

    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    monkeypatch.setattr("music_dna_agent.ui.prepare_audio_for_cloud", fake_prepare)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"original-large-private-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)

    assert client.create_calls == 1
    assert client.last_prepared_audio.audio_bytes == optimized
    assert client.last_prepared_audio.audio_bytes != b"original-large-private-audio"


def test_cloud_audio_preparation_failure_is_safe_and_does_not_create_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _LimitedRealUICloudClient()

    @contextmanager
    def failing_prepare(**_kwargs):
        raise AudioPreparationError("AUDIO_PREPARATION_FAILED", "private/internal/path")
        yield

    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    monkeypatch.setattr("music_dna_agent.ui.prepare_audio_for_cloud", failing_prepare)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"original-large-private-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    _widget(app.button, "开始 AI 深度分析").click().run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert client.create_calls == 0
    assert "AUDIO_PREPARATION_FAILED" in visible
    assert "private/internal/path" not in visible


def test_capabilities_failure_disables_cloud_job_without_unbound_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    client = _UnavailableCapabilitiesClient()
    monkeypatch.setattr("music_dna_agent.ui._cloud_client", lambda: client)
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    app.session_state["player_audio"] = b"local-test-audio"
    app.session_state["player_name"] = "fixture.wav"
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert "GATEWAY_UNAVAILABLE" in _visible_text(app)
    assert _widget(app.button, "开始 AI 深度分析").disabled
    assert client.create_calls == 0


def test_prompt_quality_renders_in_english_without_changing_original_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    app.session_state["ai_original_results"] = [
        AIOriginalResult(
            suno_prompt="City Pop, 118 BPM, female vocal, synth, nostalgic",
            negative_prompt="",
            lyrics=[],
        )
    ]
    app.session_state["ai_original_songs"] = [SongReference("Night Drive")]
    app.session_state["ai_original_context"] = AnalysisContext("25–34", "Personal", "Night")
    app.run(timeout=APP_TIMEOUT)
    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert not app.exception
    assert _widget(app.radio, "Choose a function").value == "manual"
    assert "Prompt Quality Analysis" in visible
    assert "Recognized information" in visible
    assert "✅ **Style**" in visible
    assert "Can be enhanced" in visible
    assert "Missing" not in visible


def test_language_can_switch_to_english(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)

    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert app.title[0].value == "Dashboard 首页"
    assert app.button[0].label == "＋ Open Music Studio"


def test_original_page_without_templates_renders_and_analysis_is_unchanged(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT)
    _widget(app.radio, "Navigation / 导航").set_value("analyze").run(timeout=APP_TIMEOUT)

    assert _widget(app.radio, "选择功能").value == "upload"
    assert any(button.label == "开始分析歌曲" for button in app.button)

    _open_original_music(app)
    assert not app.exception
    assert _widget(app.selectbox, "选择模板").options == ["请选择模板"]
    assert _widget(app.button, "应用模板").disabled
    assert any("还没有模板" in caption.value for caption in app.caption)


def test_original_ai_provider_defaults_local_and_conditionally_shows_credentials(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))

    provider = _widget(app.selectbox, "AI 服务")
    assert provider.value == "local"
    assert not any("API Key" in widget.label for widget in app.text_input)
    assert any("不创建在线 Client" in caption.value for caption in app.caption)

    provider.set_value("aliyun_bailian").run(timeout=APP_TIMEOUT)
    assert any(widget.label.startswith("百炼 API Key") for widget in app.text_input)
    assert not any(widget.label.startswith("OpenAI API Key") for widget in app.text_input)
    assert _widget(app.selectbox, "Qwen 模型").value == "qwen3.7-plus"
    assert any("以百炼控制台为准" in caption.value for caption in app.caption)

    _widget(app.selectbox, "AI 服务").set_value("openai").run(timeout=APP_TIMEOUT)
    assert any(widget.label.startswith("OpenAI API Key") for widget in app.text_input)
    assert not any(widget.label.startswith("百炼 API Key") for widget in app.text_input)
    assert _widget(app.selectbox, "OpenAI 模型").value == "gpt-5.6-terra"


def test_provider_and_model_switches_clear_results_and_survive_language_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    app.session_state["ai_original_results"] = ["stale"]
    _widget(app.selectbox, "AI 服务").set_value("openai").run(timeout=APP_TIMEOUT)
    assert app.session_state["ai_original_results"] == []

    _widget(app.text_input, "OpenAI API Key（仅保留在当前运行内存）").set_value("fake-openai-key")
    app.session_state["ai_original_results"] = ["stale"]
    _widget(app.selectbox, "OpenAI 模型").set_value("gpt-5.6-luna").run(timeout=APP_TIMEOUT)
    assert app.session_state["ai_original_results"] == []

    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)
    assert _widget(app.selectbox, "AI service").value == "openai"
    assert _widget(app.selectbox, "OpenAI model").value == "gpt-5.6-luna"
    assert app.session_state["openai-api-key"] == "fake-openai-key"


def test_bailian_initial_and_regenerate_use_same_runtime_config_without_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    calls: list[tuple[str, str, str | None, str]] = []
    package = (
        '{"suno_prompt":"Style: city pop, BPM: 96",'
        '"negative_prompt":"no harsh vocals",'
        '"lyrics":['
        '{"title":"夜色","lyrics":"[Verse]\\n灯光"},'
        '{"title":"错过","lyrics":"[Verse]\\n晚风"}]}'
    )

    def fake_generate_text(config, prompt: str) -> AITextResult:
        calls.append((config.provider, config.model, config.base_url, prompt))
        return AITextResult(
            package,
            AIUsage(10, 20, 30, config.provider, config.model),
        )

    monkeypatch.setattr("music_dna_agent.ai_generation.generate_text", fake_generate_text)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.selectbox, "AI 服务").set_value("aliyun_bailian").run(timeout=APP_TIMEOUT)
    next(widget for widget in app.text_input if widget.label.startswith("百炼 API Key")).set_value(
        "fake-bailian-key"
    ).run(timeout=APP_TIMEOUT)
    _widget(app.text_input, "歌曲项目名称").set_value("城市夜色")
    _widget(app.text_input, "希望的音乐风格").set_value("City Pop")
    _widget(app.button, "生成原创歌曲提示词").click().run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert len(calls) == 1
    assert calls[0][:3] == (
        "aliyun_bailian",
        "qwen3.7-plus",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    )
    assert "Project: 城市夜色" in calls[0][3]
    _widget(app.button, "重新生成两版歌词").click().run(timeout=APP_TIMEOUT)
    assert len(calls) == 2
    assert calls[1][:3] == calls[0][:3]
    assert "Create two clearly different drafts" in calls[1][3]


def test_local_prompt_optimization_is_visible_disabled_and_never_calls_provider(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))

    def fail_optimize(*_args: object) -> PromptOptimizationResult:
        raise AssertionError("local mode must not optimize")

    monkeypatch.setattr("music_dna_agent.ui.optimize_prompt", fail_optimize)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _seed_original_results(app, ["City Pop, 118 BPM, male vocal, synth, nostalgic"])

    button = _widget(app.button, "AI 优化 Prompt")
    assert button.disabled
    assert any("AI 优化需要选择" in caption.value for caption in app.caption)


@pytest.mark.parametrize("provider", ["aliyun_bailian", "openai"])
def test_online_prompt_optimization_without_key_is_disabled(
    provider: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.selectbox, "AI 服务").set_value(provider).run(timeout=APP_TIMEOUT)
    _seed_original_results(app, ["City Pop, 118 BPM, male vocal, synth, nostalgic"])

    assert _widget(app.button, "AI 优化 Prompt").disabled
    assert any("请先填写" in caption.value for caption in app.caption)


@pytest.mark.parametrize("provider", ["aliyun_bailian", "openai"])
def test_online_prompt_optimization_calls_once_and_survives_reruns(
    provider: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    calls: list[tuple[object, object]] = []
    optimized = PromptOptimizationResult(
        optimized_prompt_en=(
            "Polished 2000s City Pop at 118 BPM, young male vocal, warm synths, "
            "melodic bass, rising chorus energy and a wide nostalgic mix"
        ),
        explanation_zh="保留城市流行方向，强化副歌动态和空间感。",
        changes=("强化副歌动态", "增加宽广混音空间"),
    )

    def fake_optimize(config: object, context: object) -> PromptOptimizationResult:
        calls.append((config, context))
        return optimized

    monkeypatch.setattr("music_dna_agent.ui.optimize_prompt", fake_optimize)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _select_online_provider(app, provider)
    source_prompt = "City Pop, 118 BPM, young male vocal, synth, nostalgic"
    _seed_original_results(app, [source_prompt])
    _widget(app.button, "AI 优化 Prompt").click().run(timeout=APP_TIMEOUT)

    assert len(calls) == 1
    assert source_prompt in [code.value for code in app.code]
    assert optimized.optimized_prompt_en in [code.value for code in app.code]
    visible = _visible_text(app)
    assert optimized.explanation_zh in visible
    assert all(change in visible for change in optimized.changes)
    assert "不用于复制到 Suno" in visible

    app.run(timeout=APP_TIMEOUT)
    assert len(calls) == 1
    _widget(app.button, "AI 优化 Prompt").click().run(timeout=APP_TIMEOUT)
    assert len(calls) == 2


def test_multiple_original_prompt_optimizations_are_isolated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    calls = 0

    def fake_optimize(_config: object, context: object) -> PromptOptimizationResult:
        nonlocal calls
        calls += 1
        source = context.original_prompt  # type: ignore[attr-defined]
        return PromptOptimizationResult(
            optimized_prompt_en=f"Polished {source}",
            explanation_zh=f"优化第 {calls} 首歌曲的音乐表达。",
            changes=(f"优化结果 {calls}",),
        )

    monkeypatch.setattr("music_dna_agent.ui.optimize_prompt", fake_optimize)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _select_online_provider(app, "aliyun_bailian")
    prompts = [
        "City Pop, 118 BPM, male vocal, synth, nostalgic",
        "J-Pop, 132 BPM, female vocal, guitar, bright",
    ]
    _seed_original_results(app, prompts)
    buttons = [button for button in app.button if button.label == "AI 优化 Prompt"]
    buttons[1].click().run(timeout=APP_TIMEOUT)

    stored = app.session_state["original-prompt-optimizations"]
    assert calls == 1
    assert 0 not in stored
    assert stored[1]["source_prompt"] == prompts[1]
    assert f"Polished {prompts[1]}" in [code.value for code in app.code]


def test_regeneration_and_new_batch_invalidate_prompt_optimization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    optimized = PromptOptimizationResult(
        "Polished City Pop, 118 BPM, male vocal, synth, nostalgic",
        "优化原有城市流行方向。",
        ("增加制作质感",),
    )
    monkeypatch.setattr("music_dna_agent.ui.optimize_prompt", lambda *_args: optimized)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _select_online_provider(app, "aliyun_bailian")
    _seed_original_results(app, ["City Pop, 118 BPM, male vocal, synth, nostalgic"])
    _widget(app.button, "AI 优化 Prompt").click().run(timeout=APP_TIMEOUT)
    assert app.session_state["original-prompt-optimizations"]

    replacement = AIOriginalResult(
        "J-Pop, 128 BPM, female vocal, guitar, uplifting",
        "no harsh vocals",
        [],
    )
    monkeypatch.setattr(
        "music_dna_agent.ui.generate_original_with_ai",
        lambda *_args, **_kwargs: replacement,
    )
    _widget(app.button, "重新生成两版歌词").click().run(timeout=APP_TIMEOUT)
    assert app.session_state["original-prompt-optimizations"] == {}
    assert optimized.optimized_prompt_en not in [code.value for code in app.code]

    app.session_state["original-prompt-optimizations"] = {
        0: {"source_prompt": "stale", "result": optimized}
    }
    next(widget for widget in app.text_input if widget.label == "歌曲项目名称").set_value(
        "New Song"
    )
    monkeypatch.setattr(
        "music_dna_agent.ui.generate_original_with_ai",
        lambda *_args, **_kwargs: replacement,
    )
    _widget(app.button, "生成原创歌曲提示词").click().run(timeout=APP_TIMEOUT)
    assert app.session_state["original-prompt-optimizations"] == {}


def test_optimization_survives_language_change_and_provider_switch_without_new_call(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    calls = 0
    optimized = PromptOptimizationResult(
        "Polished City Pop, 118 BPM, male vocal, synth, nostalgic",
        "优化城市流行的动态和制作方向。",
        ("强化动态",),
    )

    def fake_optimize(*_args: object) -> PromptOptimizationResult:
        nonlocal calls
        calls += 1
        return optimized

    monkeypatch.setattr("music_dna_agent.ui.optimize_prompt", fake_optimize)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _select_online_provider(app, "openai")
    _seed_original_results(app, ["City Pop, 118 BPM, male vocal, synth, nostalgic"])
    _widget(app.button, "AI 优化 Prompt").click().run(timeout=APP_TIMEOUT)

    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)
    assert calls == 1
    assert optimized.optimized_prompt_en in [code.value for code in app.code]
    assert "Chinese Reference (not for pasting into Suno)" in _visible_text(app)

    _widget(app.selectbox, "OpenAI model").set_value("gpt-5.6-luna").run(timeout=APP_TIMEOUT)
    assert calls == 1
    assert app.session_state["original-prompt-optimizations"]


def test_failed_optimization_preserves_original_and_previous_success_without_secret(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    secret = "must-never-appear-in-error"
    calls = 0
    optimized = PromptOptimizationResult(
        "Polished City Pop, 118 BPM, male vocal, synth, nostalgic",
        "优化城市流行的制作方向。",
        ("增加空间感",),
    )

    def sometimes_fails(*_args: object) -> PromptOptimizationResult:
        nonlocal calls
        calls += 1
        if calls == 1:
            return optimized
        raise RuntimeError(f"provider failure with {secret}")

    monkeypatch.setattr("music_dna_agent.ui.optimize_prompt", sometimes_fails)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _select_online_provider(app, "aliyun_bailian")
    source = "City Pop, 118 BPM, male vocal, synth, nostalgic"
    _seed_original_results(app, [source])
    _widget(app.button, "AI 优化 Prompt").click().run(timeout=APP_TIMEOUT)
    _widget(app.button, "AI 优化 Prompt").click().run(timeout=APP_TIMEOUT)

    visible = _visible_text(app)
    assert calls == 2
    assert source in [code.value for code in app.code]
    assert optimized.optimized_prompt_en in [code.value for code in app.code]
    assert "下面仍保留上一次成功结果" in visible
    assert secret not in visible


def test_user_can_save_template_and_new_app_instance_reads_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.number_input, "原创歌曲方案数量").set_value(2).run(timeout=APP_TIMEOUT)

    styles = [widget for widget in app.text_input if widget.label == "希望的音乐风格"]
    styles[0].set_value("City Pop")
    styles[1].set_value("J-Pop")
    _widget(app.selectbox, "目标年龄").set_value("25–34")
    _widget(app.selectbox, "歌曲用途").set_value("短视频 Short video")
    _widget(app.text_area, "创作主题").set_value("城市夜色")
    _widget(app.text_input, "模板名称").set_value("City Pop")
    _widget(app.button, "保存为新模板").click().run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert "City Pop" in _widget(app.selectbox, "选择模板").options
    assert any("已创建模板：City Pop" in success.value for success in app.success)

    reopened = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    assert "City Pop" in _widget(reopened.selectbox, "选择模板").options
    templates = list_templates(database_path=tmp_path / DATABASE_FILENAME)
    assert templates[0].payload.reference_styles == ("City Pop", "J-Pop")


def test_applying_template_fills_settings_and_clears_names_and_results(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    template = create_template(
        "City Pop",
        _template_payload(),
        database_path=tmp_path / DATABASE_FILENAME,
    )
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.selectbox, "AI 服务").set_value("aliyun_bailian").run(timeout=APP_TIMEOUT)
    next(widget for widget in app.text_input if widget.label.startswith("百炼 API Key")).set_value(
        "fake-bailian-key"
    ).run(timeout=APP_TIMEOUT)
    _widget(app.text_input, "歌曲项目名称").set_value("旧歌名")
    app.session_state["ai_original_results"] = ["stale-result"]
    app.session_state["ai_original_songs"] = []
    app.session_state["original-prompt-optimizations"] = {
        0: {"source_prompt": "stale-prompt", "result": "stale-optimization"}
    }
    _widget(app.selectbox, "选择模板").set_value(template.id).run(timeout=APP_TIMEOUT)
    _widget(app.button, "应用模板").click().run(timeout=APP_TIMEOUT)

    assert not app.exception
    assert _widget(app.number_input, "原创歌曲方案数量").value == 2
    assert [widget.value for widget in app.text_input if widget.label == "希望的音乐风格"] == [
        "City Pop",
        "J-Pop",
    ]
    assert all(not widget.value for widget in app.text_input if widget.label == "歌曲项目名称")
    assert _widget(app.selectbox, "目标年龄").value == "25–34"
    assert _widget(app.selectbox, "歌曲用途").value == "短视频 Short video"
    assert _widget(app.text_area, "创作主题").value == "城市夜色与错过的爱情"
    assert app.session_state["ai_original_results"] == []
    assert app.session_state["original-prompt-optimizations"] == {}
    assert app.session_state["ai-provider"] == "aliyun_bailian"
    assert app.session_state["bailian-model"] == "qwen3.7-plus"
    assert app.session_state["bailian-api-key"] == "fake-bailian-key"
    assert not any(header.value == "原创歌曲生成结果" for header in app.header)
    assert any("当前模板: City Pop" in caption.value for caption in app.caption)


def test_user_can_update_selected_template_from_current_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    template = create_template(
        "City Pop",
        _template_payload(song_count=1, reference_styles=["City Pop"]),
        database_path=tmp_path / DATABASE_FILENAME,
    )
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.selectbox, "选择模板").set_value(template.id).run(timeout=APP_TIMEOUT)
    _widget(app.button, "应用模板").click().run(timeout=APP_TIMEOUT)
    _widget(app.text_input, "希望的音乐风格").set_value("Jazz City Pop")
    _widget(app.text_area, "创作主题").set_value("雨夜重逢")
    _widget(app.button, "用当前设置更新").click().run(timeout=APP_TIMEOUT)

    updated = get_template(template.id, tmp_path / DATABASE_FILENAME)
    assert not app.exception
    assert updated is not None
    assert updated.payload.reference_styles == ("Jazz City Pop",)
    assert updated.payload.theme == "雨夜重逢"
    assert len(list_templates(database_path=tmp_path / DATABASE_FILENAME)) == 1


def test_delete_requires_confirmation_and_preserves_other_templates(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    database_path = tmp_path / DATABASE_FILENAME
    first = create_template("City Pop", _template_payload(), database_path=database_path)
    create_template("J-Pop", _template_payload(), database_path=database_path)
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.selectbox, "选择模板").set_value(first.id).run(timeout=APP_TIMEOUT)
    _widget(app.button, "应用模板").click().run(timeout=APP_TIMEOUT)
    _widget(app.button, "删除当前模板").click().run(timeout=APP_TIMEOUT)

    assert len(list_templates(database_path=database_path)) == 2
    assert any(button.label == "确认删除" for button in app.button)
    _widget(app.button, "确认删除").click().run(timeout=APP_TIMEOUT)

    remaining = list_templates(database_path=database_path)
    assert [template.name for template in remaining] == ["J-Pop"]
    assert "J-Pop" in _widget(app.selectbox, "选择模板").options
    assert not any("当前模板:" in caption.value for caption in app.caption)


def test_template_controls_render_in_english_without_losing_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    template = create_template(
        "Jazz",
        _template_payload(song_count=1, reference_styles=["Jazz"]),
        database_path=tmp_path / DATABASE_FILENAME,
    )
    app = _open_original_music(AppTest.from_file(APP_PATH).run(timeout=APP_TIMEOUT))
    _widget(app.selectbox, "选择模板").set_value(template.id).run(timeout=APP_TIMEOUT)
    _widget(app.selectbox, "语言 / Language").set_value("English").run(timeout=APP_TIMEOUT)
    _open_original_music(app, language="en")

    assert not app.exception
    assert _widget(app.selectbox, "Select template").value == template.id
    assert any(button.label == "Apply Template" for button in app.button)
    assert any(expander.label == "Template Management" for expander in app.expander)
