"""Bilingual Streamlit interface for Music DNA Agent."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from music_dna_agent.ai_generation import (
    AILyricDraft,
    AIOriginalResult,
    generate_original_with_ai,
)
from music_dna_agent.analyzer import AnalysisContext, MusicDNA, SongReference, analyze_song
from music_dna_agent.audio_pipeline import UploadedAudioAnalysis, reanalyze_with_accurate_lyrics
from music_dna_agent.audio_uploads import (
    MAX_BATCH_FILES,
    decode_lyric_file,
    inspect_audio_file,
    lyric_match_key,
)
from music_dna_agent.database import count_projects, initialize_database
from music_dna_agent.generator import evaluate_suno_prompt, generate_suno_prompt
from music_dna_agent.jobs import JOB_MANAGER
from music_dna_agent.lyric_versions import generate_five_lyric_versions

TextMap = dict[str, dict[str, str]]

TEXT: TextMap = {
    "zh": {
        "caption": "本地音乐创作辅助工具 · V0.2 测试版",
        "dashboard": "首页 Dashboard",
        "analyze": "音乐工作台 Music Studio",
        "guide": "操作指南 Quick Guide",
        "guide_body": (
            "**中文操作**\n\n"
            "1. 选择“分析音乐”，上传歌曲；可选粘贴或上传准确歌词。\n"
            "2. 点击“分析上传音乐”，进度条会自动更新；此时可以切换页面。\n"
            "3. 分析完成后查看 DNA、Suno Prompt、禁止提示词和歌词。\n"
            "4. 如歌词不准，在结果底部修正并点击“根据准确歌词重新分析”。\n\n"
            "**English Guide**\n\n"
            "1. Choose Analyze Music and upload audio; accurate lyrics are optional.\n"
            "2. Click Analyze Uploaded Music. Progress updates automatically; "
            "you may switch pages.\n"
            "3. Review DNA, Suno Prompt, Negative Prompt and lyric drafts.\n"
            "4. Correct lyrics at the bottom and choose Re-analyze Based on Accurate Lyrics."
        ),
        "dashboard_intro": "分析真实音频，或把创作想法变成可执行的歌曲方案。",
        "start_here": "第一次使用？从这里开始 / First time? Start here",
        "start_steps": (
            "**① 选择任务**：有参考歌曲就选“分析音乐”；从零创作就选“原创音乐”。\n\n"
            "**② 提交内容**：上传音频后点击蓝色分析按钮；原创音乐请填写主题和风格。\n\n"
            "**③ 复制到 Suno**：Style Prompt 与禁止提示词必须复制到两个不同区域。"
        ),
        "project_count": "项目数量",
        "new_project": "＋ 打开音乐工作台",
        "history": "历史项目",
        "history_empty": "还没有保存的项目。历史保存功能将在后续阶段开放。",
        "data_info": "本地数据说明",
        "data_body": "音频和分析数据仅在这台电脑处理，不会上传到云端。",
        "work_mode": "选择功能",
        "upload_mode": "分析音乐",
        "manual_mode": "原创音乐",
        "upload_intro": "拖入本地歌曲，自动分析波形、识别歌词并生成 5 版新歌词。",
        "original_intro": "填写原创歌曲想法，生成音乐 DNA、Suno Prompt 和歌词方向。",
        "upload_audio": "拖动歌曲到这里，或点击选择文件",
        "upload_help": "支持 MP3、WAV、M4A、FLAC、OGG；每个文件不超过 100MB。",
        "upload_accurate_lyrics": "上传准确歌词",
        "accurate_lyrics_help": "支持 TXT、LRC。多首歌曲请让歌词文件与音频文件同名。",
        "paste_accurate_lyrics": "粘贴准确歌词（单首歌曲可直接使用）",
        "paste_accurate_placeholder": "可以直接从剪贴板粘贴完整歌词；上传文件时可留空。",
        "accurate_lyrics_priority": "已匹配准确歌词，生成内容将优先参考这份歌词。",
        "accurate_lyrics_unmatched": "以下歌词文件未找到同名音频，将不会用于本次分析：",
        "generation_source": "歌词生成参考来源",
        "source_accurate": "上传的准确歌词",
        "source_recognized": "本地识别歌词",
        "upload_empty": "请先拖入或选择至少一个音频文件。",
        "upload_too_many": "一次最多分析 5 个音频文件。",
        "model_note": (
            "首次识别歌词会下载本地 Whisper small 模型（约数百 MB），之后可离线使用。"
            "演唱转写比普通讲话更难，识别文字可作为创作参考。"
        ),
        "file_info": "本地文件",
        "analyze_upload": "分析上传音乐",
        "analyzing": "正在读取波形并识别歌词，Intel Mac 可能需要几分钟……",
        "analysis_error": "分析失败",
        "audio_results": "真实音频分析结果",
        "confidence": "置信度",
        "audio_suno_prompt": "Suno Style Prompt（不要混入下方禁止提示词）",
        "prompt_quality": "Prompt 完整度",
        "prompt_quality_help": "检查节奏、声线、编曲、动态和制作信息是否齐全。",
        "audio_negative_prompt": "禁止提示词（请复制到 Suno 的 Exclude/禁止区域）",
        "transcript": "识别歌词（本地 Whisper）",
        "transcript_empty": "没有识别出清晰歌词，因此暂时不能生成歌词版本。",
        "five_lyrics": "根据歌词主题生成的 5 个新版本",
        "correct_after_analysis": "确认或修正准确歌词",
        "correct_after_help": "可直接粘贴，也可上传新歌词文件；重新分析不会再次识别音频。",
        "reanalyze_accurate": "根据准确歌词重新分析",
        "reanalyze_success": "已根据准确歌词重新生成分析结果。",
        "background_started": "后台分析已经开始，可以切换页面或使用原创音乐功能。",
        "background_status": "后台分析任务",
        "job_queued": "等待开始",
        "job_running": "正在后台分析",
        "job_complete": "分析完成",
        "job_failed": "分析失败",
        "refresh_job": "刷新分析进度",
        "progress_percent": "完成进度",
        "elapsed_time": "已用时间",
        "remaining_time": "预计剩余",
        "stage_decoding": "正在读取和解码音频",
        "stage_acoustic": "正在分析声音特征",
        "stage_transcribing": "正在识别歌曲歌词（通常最耗时）",
        "stage_lyrics": "正在整理歌词和主题",
        "stage_prompt": "正在生成提示词和歌词版本",
        "stage_complete": "分析完成，正在加载结果",
        "stage_failed": "分析失败",
        "persistent_player": "后台播放器",
        "copy_lyric": "歌词草案（代码框右上角可复制）",
        "song_count": "原创歌曲方案数量",
        "song": "原创歌曲",
        "song_name": "歌曲项目名称",
        "song_name_placeholder": "例如：回到小村落",
        "style": "希望的音乐风格",
        "style_placeholder": "例如：中文民谣、流行摇滚",
        "shared_goal": "原创歌曲目标",
        "target_age": "目标年龄",
        "usage": "歌曲用途",
        "theme": "创作主题",
        "theme_placeholder": "例如：回到故乡后的温暖与怀念",
        "generate_original": "生成原创歌曲提示词",
        "ai_settings": "AI 模型设置",
        "api_key": "OpenAI API Key（仅保留在当前运行内存）",
        "api_key_help": "不写入数据库。留空时使用本地规则备用生成。",
        "model": "AI 模型",
        "ai_note": "填写 Key 后，原创表单文字会在点击生成时发送给 OpenAI；音频不会发送。",
        "local_fallback": "未填写 API Key，本次使用本地备用生成；填写 Key 可获得 AI 深度生成。",
        "ai_error": "AI 生成失败",
        "negative_prompt": "禁止提示词 Negative Prompt",
        "two_lyrics": "两版完整歌词",
        "regenerate": "重新生成两版歌词",
        "missing_name": "请填写每个原创歌曲项目的名称。",
        "original_results": "原创歌曲生成结果",
        "result": "结果",
        "suno_prompt": "Suno Prompt（点击代码框右上角复制）",
        "lyrics_direction": "中文歌词方向",
        "verse": "主歌 Verse",
        "chorus": "副歌 Chorus",
        "bridge": "桥段 Bridge",
        "local_note": "所有分析均在本机进行，原音频不会保存到数据库。",
    },
    "en": {
        "caption": "Local music creation assistant · V0.2 beta",
        "dashboard": "Dashboard 首页",
        "analyze": "Music Studio 音乐工作台",
        "guide": "Quick Guide 操作指南",
        "guide_body": (
            "**中文操作**\n\n"
            "1. 选择“分析音乐”，上传歌曲；可选粘贴或上传准确歌词。\n"
            "2. 点击“分析上传音乐”，进度条会自动更新；此时可以切换页面。\n"
            "3. 分析完成后查看 DNA、Suno Prompt、禁止提示词和歌词。\n"
            "4. 如歌词不准，在结果底部修正并重新分析。\n\n"
            "**English Guide**\n\n"
            "1. Choose Analyze Music and upload audio; accurate lyrics are optional.\n"
            "2. Click Analyze Uploaded Music. Progress updates automatically; "
            "you may switch pages.\n"
            "3. Review DNA, Suno Prompt, Negative Prompt and lyric drafts.\n"
            "4. Correct lyrics at the bottom and choose Re-analyze Based on Accurate Lyrics."
        ),
        "dashboard_intro": "Analyze real audio or turn an idea into a practical song concept.",
        "start_here": "First time? Start here / 第一次使用？从这里开始",
        "start_steps": (
            "**1. Choose a task:** use Analyze Music for a reference track, or Original Music "
            "to start from an idea.\n\n"
            "**2. Submit:** upload audio and click the blue Analyze button, or describe the "
            "theme and style.\n\n"
            "**3. Copy to Suno:** keep the Style Prompt and Negative Prompt in separate fields."
        ),
        "project_count": "Projects",
        "new_project": "＋ Open Music Studio",
        "history": "Project History",
        "history_empty": "No saved projects yet. History saving will arrive later.",
        "data_info": "Local Data",
        "data_body": "Audio and results are processed only on this computer.",
        "work_mode": "Choose a function",
        "upload_mode": "Analyze Music",
        "manual_mode": "Original Music",
        "upload_intro": (
            "Drop local songs to measure audio, transcribe lyrics and create 5 new drafts."
        ),
        "original_intro": (
            "Describe an original song to generate DNA, a Suno Prompt and lyric direction."
        ),
        "upload_audio": "Drop songs here or select files",
        "upload_help": "MP3, WAV, M4A, FLAC or OGG; maximum 100 MB per file.",
        "upload_accurate_lyrics": "Upload Accurate Lyrics",
        "accurate_lyrics_help": "TXT or LRC. For multiple songs, use the same filename stem.",
        "paste_accurate_lyrics": "Paste Accurate Lyrics (best for one song)",
        "paste_accurate_placeholder": "Paste complete lyrics here, or leave blank when uploading.",
        "accurate_lyrics_priority": "Accurate lyrics matched and will be used first.",
        "accurate_lyrics_unmatched": "These lyric files did not match an audio file:",
        "generation_source": "Lyric generation reference",
        "source_accurate": "uploaded accurate lyrics",
        "source_recognized": "locally recognized lyrics",
        "upload_empty": "Please drop or select at least one audio file.",
        "upload_too_many": "A maximum of five audio files can be analyzed at once.",
        "model_note": (
            "The first lyric transcription downloads a local Whisper small model "
            "(several hundred MB). "
            "Singing is harder than speech, so treat the transcript as a creative reference."
        ),
        "file_info": "Local file",
        "analyze_upload": "Analyze Uploaded Music",
        "analyzing": (
            "Reading the waveform and transcribing lyrics; Intel Macs may need a few minutes…"
        ),
        "analysis_error": "Analysis failed",
        "audio_results": "Real Audio Analysis",
        "confidence": "Confidence",
        "audio_suno_prompt": "Suno Style Prompt (keep the Negative Prompt separate)",
        "prompt_quality": "Prompt completeness",
        "prompt_quality_help": "Checks tempo, vocal, arrangement, dynamics and production detail.",
        "audio_negative_prompt": "Negative Prompt (paste into Suno Exclude/Negative)",
        "transcript": "Recognized lyrics (local Whisper)",
        "transcript_empty": (
            "No clear lyrics were recognized, so lyric drafts cannot be generated yet."
        ),
        "five_lyrics": "Five new lyric drafts generated from the lyric themes",
        "correct_after_analysis": "Confirm or correct accurate lyrics",
        "correct_after_help": "Paste text or upload a new file; audio is not transcribed again.",
        "reanalyze_accurate": "Re-analyze Based on Accurate Lyrics",
        "reanalyze_success": "Results regenerated from the accurate lyrics.",
        "background_started": "Background analysis started. You may switch pages.",
        "background_status": "Background analysis job",
        "job_queued": "Queued",
        "job_running": "Analyzing in background",
        "job_complete": "Complete",
        "job_failed": "Failed",
        "refresh_job": "Refresh analysis status",
        "progress_percent": "Progress",
        "elapsed_time": "Elapsed",
        "remaining_time": "Estimated remaining",
        "stage_decoding": "Reading and decoding audio",
        "stage_acoustic": "Analyzing acoustic features",
        "stage_transcribing": "Recognizing sung lyrics (usually the longest step)",
        "stage_lyrics": "Organizing lyrics and themes",
        "stage_prompt": "Generating prompts and lyric drafts",
        "stage_complete": "Analysis complete; loading results",
        "stage_failed": "Analysis failed",
        "persistent_player": "Background player",
        "copy_lyric": "Lyric draft (use the code-box copy icon)",
        "song_count": "Number of original song concepts",
        "song": "Original Song",
        "song_name": "Song project name",
        "song_name_placeholder": "Example: Back to the Village",
        "style": "Desired music style",
        "style_placeholder": "Example: Chinese folk, pop rock",
        "shared_goal": "Original Song Goal",
        "target_age": "Target age",
        "usage": "Song usage",
        "theme": "Theme",
        "theme_placeholder": "Example: Warm memories of returning home",
        "generate_original": "Generate Original Song Prompt",
        "ai_settings": "AI Model Settings",
        "api_key": "OpenAI API Key (kept only in runtime memory)",
        "api_key_help": "Never saved to the database. Leave blank for local fallback generation.",
        "model": "AI model",
        "ai_note": (
            "With a Key, original-song form text is sent to OpenAI only after Generate is clicked. "
            "Audio is never sent."
        ),
        "local_fallback": "No API Key: using local fallback. Add a Key for deeper AI generation.",
        "ai_error": "AI generation failed",
        "negative_prompt": "Negative Prompt 禁止提示词",
        "two_lyrics": "Two Complete Lyric Drafts",
        "regenerate": "Regenerate Two Lyrics",
        "missing_name": "Please name every original song project.",
        "original_results": "Original Song Results",
        "result": "Result",
        "suno_prompt": "Suno Prompt (use the copy icon in the code box)",
        "lyrics_direction": "Chinese Lyric Direction",
        "verse": "Verse 主歌",
        "chorus": "Chorus 副歌",
        "bridge": "Bridge 桥段",
        "local_note": "Analysis stays local; original audio is not saved to the database.",
    },
}

DNA_LABELS = {
    "genre": "曲风 Genre",
    "emotion": "情绪 Emotion",
    "vocal": "人声 Vocal",
    "instrument": "伴奏判断 Accompaniment",
    "structure": "结构 Structure",
    "audience": "听众 Audience",
    "negative_elements": "风险与避免元素 Risks / Negative",
}


def _initialize_state() -> None:
    defaults = {
        "language": "中文",
        "page": "dashboard",
        "audio_analyses": [],
        "ai_original_results": [],
        "ai_original_songs": [],
        "ai_original_context": None,
        "analysis_job_id": "",
        "loaded_analysis_job_id": "",
        "player_audio": None,
        "player_name": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _render_sidebar(text: dict[str, str]) -> None:
    with st.sidebar:
        st.title("🎵 Music DNA Agent")
        st.caption(text["caption"])
        selected_page = st.radio(
            "Navigation / 导航",
            options=["dashboard", "analyze"],
            format_func=lambda page: text[page],
            index=0 if st.session_state.page == "dashboard" else 1,
        )
        st.session_state.page = selected_page
        with st.expander(text["guide"], expanded=True):
            st.markdown(text["guide_body"])
        if st.session_state.player_audio:
            st.subheader(text["persistent_player"])
            st.caption(st.session_state.player_name)
            st.audio(st.session_state.player_audio)
        job_id = st.session_state.analysis_job_id
        if job_id:
            job = JOB_MANAGER.get(job_id)
            if job:
                st.caption(
                    f"{text['background_status']}: "
                    f"{text[f'job_{job.status}']} · {job.live_percent()}%"
                )
        st.caption("🔒 " + text["local_note"])


def _format_duration(seconds: int) -> str:
    minutes, remaining_seconds = divmod(max(0, seconds), 60)
    return f"{minutes:02d}:{remaining_seconds:02d}"


def _render_live_job_progress(text: dict[str, str]) -> None:
    """Poll a background job and automatically publish its result to the full app."""
    job_id = st.session_state.analysis_job_id
    if not job_id:
        return
    job = JOB_MANAGER.get(job_id)
    if not job:
        st.error(f"{text['background_status']}: {text['job_failed']}")
        return

    percent = job.live_percent()
    stage = text.get(f"stage_{job.stage}", text[f"job_{job.status}"])
    st.progress(percent, text=f"{text['progress_percent']}: {percent}% · {stage}")
    st.caption(
        f"{job.current_file or job.file_names[0]} · "
        f"{text['elapsed_time']}: {_format_duration(job.elapsed_seconds())} · "
        f"{text['remaining_time']}: {_format_duration(job.remaining_seconds())}"
    )
    if job.status == "failed":
        st.error(f"{text['analysis_error']}: {job.error}")
    elif (
        job.status == "complete"
        and st.session_state.loaded_analysis_job_id != job_id
    ):
        st.session_state.audio_analyses = job.results
        st.session_state.loaded_analysis_job_id = job_id
        st.rerun()


if os.environ.get("MUSIC_DNA_DISABLE_AUTO_REFRESH") != "1":
    _render_live_job_progress = st.fragment(run_every=1.0)(_render_live_job_progress)


def _render_dashboard(text: dict[str, str], database_path: Path) -> None:
    st.title(text["dashboard"])
    st.write(text["dashboard_intro"])
    with st.container(border=True):
        st.subheader(text["start_here"])
        st.markdown(text["start_steps"])
    metric_column, action_column = st.columns([1, 2])
    with metric_column:
        st.metric(text["project_count"], count_projects(database_path))
    with action_column:
        if st.button(text["new_project"], type="primary", use_container_width=True):
            st.session_state.page = "analyze"
            st.rerun()
    st.subheader(text["history"])
    st.info(text["history_empty"])
    with st.expander(text["data_info"]):
        st.write(text["data_body"])
        st.code(str(database_path), language=None)


def _render_dna(dna: MusicDNA) -> None:
    for key, value in dna.to_dict().items():
        st.markdown(f"**{DNA_LABELS[key]}**")
        st.write(value)


def _render_prompt_quality(prompt: str, text: dict[str, str]) -> None:
    report = evaluate_suno_prompt(prompt)
    st.progress(report.score, text=f"{text['prompt_quality']}: {report.score}/100")
    st.caption(text["prompt_quality_help"])
    if report.missing_fields:
        st.warning("Missing / 缺少: " + ", ".join(report.missing_fields))
    for warning in report.warnings:
        st.warning(warning)


def _render_audio_result(
    result: UploadedAudioAnalysis,
    result_index: int,
    text: dict[str, str],
) -> None:
    _render_dna(result.dna)
    st.subheader(text["audio_suno_prompt"])
    st.code(result.suno_prompt, language=None, wrap_lines=True)
    _render_prompt_quality(result.suno_prompt, text)
    st.subheader(text["audio_negative_prompt"])
    st.code(result.negative_prompt, language=None, wrap_lines=True)
    st.subheader(text["transcript"])
    if result.transcript.text:
        st.text_area(
            text["transcript"],
            value=result.transcript.text,
            height=180,
            key=f"transcript-{result.file_name}",
        )
        st.caption(
            f"Language: {result.transcript.language} · "
            f"{text['confidence']}: {result.transcript.language_probability:.0%}"
        )
    else:
        st.warning(text["transcript_empty"])

    source_label = (
        text["source_accurate"]
        if result.lyric_source == "accurate_upload"
        else text["source_recognized"]
    )
    if result.reference_lyrics:
        st.success(f"{text['generation_source']}: {source_label}")
        st.subheader(text["five_lyrics"])
        for version in result.lyric_versions:
            with st.expander(version.title):
                st.caption(version.creative_direction)
                lyric_text = (
                    f"[Verse]\n{version.verse}\n\n[Chorus]\n{version.chorus}\n\n"
                    f"[Bridge]\n{version.bridge}"
                )
                st.code(lyric_text, language=None, wrap_lines=True)

    st.subheader(text["correct_after_analysis"])
    st.caption(text["correct_after_help"])
    corrected_lyrics = st.text_area(
        text["source_accurate"],
        value=result.reference_lyrics or result.transcript.text,
        height=200,
        key=f"corrected-lyrics-{result_index}-{result.file_name}",
    )
    replacement_file = st.file_uploader(
        text["upload_accurate_lyrics"],
        type=["txt", "lrc", "md", "srt", "docx"],
        key=f"replacement-lyrics-{result_index}-{result.file_name}",
    )
    if st.button(text["reanalyze_accurate"], key=f"reanalyze-accurate-{result_index}"):
        try:
            confirmed_lyrics = (
                decode_lyric_file(replacement_file.name, replacement_file.getvalue())
                if replacement_file
                else corrected_lyrics
            )
            updated = reanalyze_with_accurate_lyrics(result, confirmed_lyrics)
            analyses = list(st.session_state.audio_analyses)
            analyses[result_index] = updated
            st.session_state.audio_analyses = analyses
            st.success(text["reanalyze_success"])
            st.rerun()
        except ValueError as error:
            st.error(str(error))


def _render_upload_analysis(text: dict[str, str]) -> None:
    st.info(text["upload_intro"])
    st.warning(text["model_note"])
    uploaded_files = st.file_uploader(
        text["upload_audio"],
        type=["mp3", "wav", "m4a", "flac", "ogg"],
        accept_multiple_files=True,
        help=text["upload_help"],
    )
    accurate_lyric_files = st.file_uploader(
        text["upload_accurate_lyrics"],
        type=["txt", "lrc", "md", "srt", "docx"],
        accept_multiple_files=True,
        help=text["accurate_lyrics_help"],
        key="accurate-lyric-files",
    )
    pasted_accurate_lyrics = st.text_area(
        text["paste_accurate_lyrics"],
        placeholder=text["paste_accurate_placeholder"],
        key="pasted-accurate-lyrics",
    )
    if len(uploaded_files) > MAX_BATCH_FILES:
        st.error(text["upload_too_many"])
    for uploaded_file in uploaded_files[:MAX_BATCH_FILES]:
        info = inspect_audio_file(uploaded_file.name, uploaded_file.size)
        st.caption(
            f"{text['file_info']}: {info.file_name} · "
            f"{info.extension.upper()} · {info.size_megabytes:.1f} MB"
        )
        st.audio(uploaded_file)

    if st.button(text["analyze_upload"], type="primary", use_container_width=True):
        if not uploaded_files:
            st.error(text["upload_empty"])
        elif len(uploaded_files) <= MAX_BATCH_FILES:
            lyric_files_by_key: dict[str, str] = {}
            lyric_file_names_by_key: dict[str, str] = {}
            for lyric_file in accurate_lyric_files:
                try:
                    match_key = lyric_match_key(lyric_file.name)
                    lyric_files_by_key[match_key] = decode_lyric_file(
                        lyric_file.name,
                        lyric_file.getvalue(),
                    )
                    lyric_file_names_by_key[match_key] = lyric_file.name
                except ValueError as error:
                    st.error(f"{lyric_file.name}: {error}")
            analysis_inputs: list[tuple[bytes, str, str]] = []
            matched_lyric_keys: set[str] = set()
            for uploaded_file in uploaded_files:
                try:
                    audio_key = lyric_match_key(uploaded_file.name)
                    accurate_lyrics = lyric_files_by_key.get(audio_key, "")
                    if (
                        not accurate_lyrics
                        and len(uploaded_files) == len(accurate_lyric_files) == 1
                        and lyric_files_by_key
                    ):
                        only_key, accurate_lyrics = next(iter(lyric_files_by_key.items()))
                        matched_lyric_keys.add(only_key)
                    elif accurate_lyrics:
                        matched_lyric_keys.add(audio_key)
                    if pasted_accurate_lyrics.strip() and len(uploaded_files) == 1:
                        accurate_lyrics = pasted_accurate_lyrics.strip()
                    analysis_inputs.append(
                        (uploaded_file.getvalue(), uploaded_file.name, accurate_lyrics)
                    )
                    if accurate_lyrics:
                        st.success(f"{uploaded_file.name}: {text['accurate_lyrics_priority']}")
                except Exception as error:  # Streamlit must surface local decoder/model failures.
                    st.error(f"{uploaded_file.name} · {text['analysis_error']}: {error}")
            unmatched_names = [
                lyric_file_names_by_key[key]
                for key in lyric_files_by_key.keys() - matched_lyric_keys
            ]
            if unmatched_names:
                st.warning(f"{text['accurate_lyrics_unmatched']} {', '.join(unmatched_names)}")
            if analysis_inputs:
                st.session_state.analysis_job_id = JOB_MANAGER.submit(analysis_inputs)
                st.session_state.player_audio = analysis_inputs[0][0]
                st.session_state.player_name = analysis_inputs[0][1]
                st.success(text["background_started"])
                st.rerun()

    analyses = st.session_state.audio_analyses
    if analyses:
        st.divider()
        st.header(text["audio_results"])
        for index, result in enumerate(analyses, start=1):
            with st.expander(f"{index}. {result.file_name}", expanded=index == 1):
                _render_audio_result(result, index - 1, text)


def _build_local_original(
    song: SongReference,
    context: AnalysisContext,
    previous_lyrics: list[AILyricDraft] | None = None,
) -> AIOriginalResult:
    """Provide a deterministic fallback when no external API key is supplied."""
    dna = analyze_song(song, context)
    versions = generate_five_lyric_versions(context.theme or song.name)
    start_index = 2 if previous_lyrics else 0
    selected_versions = versions[start_index : start_index + 2]
    drafts = [
        AILyricDraft(
            title=version.title,
            lyrics=(
                f"[Verse]\n{version.verse}\n\n[Chorus]\n{version.chorus}\n\n"
                f"[Bridge]\n{version.bridge}"
            ),
        )
        for version in selected_versions
    ]
    return AIOriginalResult(
        suno_prompt=generate_suno_prompt(dna),
        negative_prompt=dna.negative_elements,
        lyrics=drafts,
    )


def _render_original_music(text: dict[str, str]) -> None:
    st.info(text["original_intro"])
    with st.expander(text["ai_settings"], expanded=True):
        st.caption(text["ai_note"])
        api_key = st.text_input(
            text["api_key"],
            value=os.environ.get("OPENAI_API_KEY", ""),
            type="password",
            help=text["api_key_help"],
        )
        model = st.selectbox(
            text["model"],
            ["gpt-5.6-terra", "gpt-5.6-luna"],
        )
    if not api_key:
        st.warning(text["local_fallback"])
    song_count = int(st.number_input(text["song_count"], min_value=1, max_value=5, value=1))
    with st.form("original-music-form"):
        songs: list[SongReference] = []
        for index in range(song_count):
            st.subheader(f"{text['song']} {index + 1}")
            name_column, style_column = st.columns(2)
            with name_column:
                song_name = st.text_input(
                    text["song_name"],
                    placeholder=text["song_name_placeholder"],
                    key=f"song-name-{index}",
                )
            with style_column:
                reference_style = st.text_input(
                    text["style"],
                    placeholder=text["style_placeholder"],
                    key=f"song-style-{index}",
                )
            songs.append(SongReference(name=song_name, style=reference_style))
        st.subheader(text["shared_goal"])
        age_column, usage_column = st.columns(2)
        with age_column:
            target_age = st.selectbox(text["target_age"], ["18–24", "25–34", "35–44", "45+"])
        with usage_column:
            usage = st.selectbox(
                text["usage"],
                ["个人创作 Personal", "短视频 Short video", "现场表演 Live", "商业项目 Commercial"],
            )
        theme = st.text_area(text["theme"], placeholder=text["theme_placeholder"])
        submitted = st.form_submit_button(
            text["generate_original"],
            type="primary",
            use_container_width=True,
        )

    if submitted:
        if any(not song.name.strip() for song in songs):
            st.error(text["missing_name"])
        else:
            context = AnalysisContext(target_age=target_age, usage=usage, theme=theme)
            generated_results: list[AIOriginalResult] = []
            for song in songs:
                try:
                    with st.spinner(f"{song.name}: AI thinking…"):
                        generated_results.append(
                            generate_original_with_ai(api_key, model, song, context)
                            if api_key
                            else _build_local_original(song, context)
                        )
                except Exception as error:
                    st.error(f"{song.name} · {text['ai_error']}: {error}")
            st.session_state.ai_original_results = generated_results
            st.session_state.ai_original_songs = songs
            st.session_state.ai_original_context = context

    results: list[AIOriginalResult] = st.session_state.ai_original_results
    saved_songs: list[SongReference] = st.session_state.ai_original_songs
    saved_context: AnalysisContext | None = st.session_state.ai_original_context
    if results and len(results) == len(saved_songs):
        st.divider()
        st.header(text["original_results"])
        for index, (song, result) in enumerate(zip(saved_songs, results), start=1):
            with st.expander(f"{index}. {song.name} · {text['result']}", expanded=index == 1):
                st.subheader(text["suno_prompt"])
                st.code(result.suno_prompt, language=None, wrap_lines=True)
                _render_prompt_quality(result.suno_prompt, text)
                st.subheader(text["negative_prompt"])
                st.code(result.negative_prompt, language=None, wrap_lines=True)
                st.subheader(text["two_lyrics"])
                for draft in result.lyrics:
                    st.markdown(f"**{draft.title}**")
                    st.code(draft.lyrics, language=None, wrap_lines=True)
                if st.button(text["regenerate"], key=f"regenerate-{index}") and saved_context:
                    try:
                        with st.spinner("AI thinking…"):
                            replacement = (
                                generate_original_with_ai(
                                    api_key,
                                    model,
                                    song,
                                    saved_context,
                                    previous_lyrics=result.lyrics,
                                )
                                if api_key
                                else _build_local_original(
                                    song,
                                    saved_context,
                                    previous_lyrics=result.lyrics,
                                )
                            )
                        updated_results = list(results)
                        updated_results[index - 1] = replacement
                        st.session_state.ai_original_results = updated_results
                        st.rerun()
                    except Exception as error:
                        st.error(f"{text['ai_error']}: {error}")


def _render_analysis(text: dict[str, str]) -> None:
    st.title(text["analyze"])
    with st.expander(text["start_here"], expanded=False):
        st.markdown(text["start_steps"])
    work_mode = st.radio(
        text["work_mode"],
        options=["upload", "manual"],
        format_func=lambda mode: text[f"{mode}_mode"],
        horizontal=True,
    )
    if work_mode == "upload":
        _render_upload_analysis(text)
    else:
        _render_original_music(text)


def render_app() -> None:
    """Render the bilingual application shell and active page."""
    st.set_page_config(
        page_title="Music DNA Agent",
        page_icon="🎵",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    _initialize_state()
    selected_language = st.sidebar.selectbox(
        "语言 / Language",
        ["中文", "English"],
        index=0 if st.session_state.language == "中文" else 1,
    )
    st.session_state.language = selected_language
    text = TEXT["zh" if selected_language == "中文" else "en"]
    database_path = initialize_database()
    _render_sidebar(text)
    _render_live_job_progress(text)
    if st.session_state.page == "analyze":
        _render_analysis(text)
    else:
        _render_dashboard(text, database_path)
