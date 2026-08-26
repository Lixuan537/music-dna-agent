"""Bilingual Streamlit interface for Music DNA Agent."""

from __future__ import annotations

import os
import uuid
from contextlib import nullcontext
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import streamlit as st

from cloud_gateway.prompt_compiler import compile_professional_suno_prompt
from music_dna_agent.ai_generation import (
    AILyricDraft,
    AIOriginalResult,
    generate_original_with_ai,
)
from music_dna_agent.ai_provider import (
    ALIYUN_BAILIAN_PROVIDER,
    LOCAL_PROVIDER,
    OPENAI_PROVIDER,
    AIProviderConfig,
    list_model_profiles,
    resolve_bailian_base_url,
)
from music_dna_agent.analyzer import AnalysisContext, MusicDNA, SongReference, analyze_song
from music_dna_agent.audio_pipeline import UploadedAudioAnalysis, reanalyze_with_accurate_lyrics
from music_dna_agent.audio_preparation import (
    AudioPreparationError,
    PreparedAudio,
    needs_cloud_preparation,
    prepare_audio_for_cloud,
)
from music_dna_agent.audio_uploads import (
    MAX_BATCH_FILES,
    decode_lyric_file,
    inspect_audio_file,
    lyric_match_key,
)
from music_dna_agent.cloud_client import CloudClient, CloudGatewayError
from music_dna_agent.cloud_job_store import CloudJobReference, CloudJobStore
from music_dna_agent.cloud_models import AnalysisJob, DeepAnalysisResult, LyricGeneration
from music_dna_agent.database import count_projects, initialize_database
from music_dna_agent.generator import generate_suno_prompt
from music_dna_agent.installation_identity import InstallationIdentityStore
from music_dna_agent.jobs import JOB_MANAGER
from music_dna_agent.lyric_versions import generate_five_lyric_versions
from music_dna_agent.prompt_optimizer import (
    PromptOptimizationContext,
    PromptOptimizationResult,
    optimize_prompt,
)
from music_dna_agent.prompt_quality import analyze_prompt_quality
from music_dna_agent.release_config import gateway_url
from music_dna_agent.templates import (
    MusicTemplate,
    OriginalMusicTemplatePayload,
    create_template,
    delete_template,
    list_templates,
    update_template,
)

TextMap = dict[str, dict[str, str]]

TEXT: TextMap = {
    "zh": {
        "caption": "本地音乐创作辅助工具 · V0.3 Beta 1",
        "dashboard": "首页 Dashboard",
        "analyze": "音乐工作台 Music Studio",
        "guide": "第一次使用？",
        "guide_body": (
            "1. 上传一首参考歌曲\n"
            "2. 点击“开始分析歌曲”\n"
            "3. 查看歌曲特点\n"
            "4. 运行“AI 深度分析”\n"
            "5. 复制 Suno 提示词\n"
            "6. 想写类似感觉的新歌，再生成 5 版原创歌词\n\n"
            "不懂 BPM、编曲、乐器也没关系，软件会帮你整理。"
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
        "upload_intro": (
            "拖入一首你喜欢的歌曲，我们会分析它的曲风、人声、乐器、"
            "结构、情绪和制作特点。"
        ),
        "upload_section": "1  上传参考歌曲",
        "accurate_lyrics_option": "我有准确歌词（可选）",
        "accurate_lyrics_note": (
            "有准确歌词时，歌词结构和后续原创歌词会更准确；"
            "没有也可以继续分析。"
        ),
        "analysis_section": "2  开始分析",
        "analysis_help": "通常需要一些时间。分析过程中可以继续浏览其他页面。",
        "original_intro": "填写原创歌曲想法，生成音乐 DNA、Suno Prompt 和歌词方向。",
        "templates": "模板",
        "template_select": "选择模板",
        "template_none_option": "请选择模板",
        "template_apply": "应用模板",
        "template_current": "当前模板",
        "template_empty": "还没有模板，可以在下方保存第一个。",
        "template_manage": "模板管理",
        "template_name": "模板名称",
        "template_name_placeholder": "例如：City Pop",
        "template_create": "保存为新模板",
        "template_update": "用当前设置更新",
        "template_delete": "删除当前模板",
        "template_delete_confirm": "确定删除模板“{name}”吗？其他模板不受影响。",
        "template_confirm": "确认删除",
        "template_cancel": "取消",
        "template_applied": "已应用模板：{name}",
        "template_created": "已创建模板：{name}",
        "template_updated": "已更新模板：{name}",
        "template_deleted": "已删除模板：{name}",
        "template_select_first": "请先选择一个模板。",
        "template_not_found": "模板已不存在，请重新选择。",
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
        "analyze_upload": "开始分析歌曲",
        "analyzing": "正在读取波形并识别歌词，Intel Mac 可能需要几分钟……",
        "analysis_error": "分析失败",
        "audio_results": "真实音频分析结果",
        "confidence": "置信度",
        "audio_suno_prompt": "Suno Style Prompt（不要混入下方禁止提示词）",
        "prompt_quality": "Prompt 质量分析",
        "prompt_recognized": "已识别信息",
        "prompt_suggestions": "可以增强",
        "prompt_risks": "风险提示",
        "audio_negative_prompt": "禁止提示词（请复制到 Suno 的 Exclude/禁止区域）",
        "transcript": "识别歌词（本地 Whisper）",
        "transcript_empty": "没有识别出清晰歌词，因此暂时不能生成歌词版本。",
        "lyrics_unavailable": (
            "暂未生成歌词版本。当前没有获得可用的参考歌词。"
            "你可以上传、粘贴准确歌词后重新分析，以生成 5 版原创歌词。"
        ),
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
        "cloud_title": "AI 深度分析",
        "cloud_fake": "当前为测试模式，不会发送到真实 AI 服务。",
        "cloud_consent": (
            "进一步理解歌曲的演唱、编曲、氛围和制作方式，"
            "并生成可直接用于 Suno 的创作提示词。只有你主动点击后才会开始。"
        ),
        "cloud_invite": "测试邀请码",
        "cloud_connect": "连接 AI 云端服务",
        "cloud_connected": "AI 云端连接成功。",
        "cloud_quota": "今日可用",
        "cloud_button": "运行 Fake AI 深度分析",
        "cloud_real_button": "开始 AI 深度分析",
        "cloud_need_audio": "请先选择一首音频。",
        "cloud_result": "Fake AI Music DNA",
        "cloud_real_result": "这首歌是什么感觉？",
        "cloud_prompt": "Fake Suno Prompt",
        "cloud_real_prompt": "Professional Suno Prompt",
        "cloud_chinese_reference": "中文完整参考",
        "cloud_professional_analysis": "查看专业分析",
        "cloud_suno_ready": "可直接用于 Suno",
        "cloud_suno_help": (
            "已经根据参考歌曲的曲风、人声、乐器、结构、动态和制作方式整理，"
            "可以直接粘贴到 Suno 的 Styles 区域。"
        ),
        "cloud_copy_prompt": "复制 Suno 提示词",
        "cloud_copy_hint": "点击代码框右上角的复制图标。",
        "cloud_why_prompt": "为什么这样写？",
        "cloud_chinese_not_copy": "中文内容帮助你理解，不需要复制到 Suno。",
        "cloud_unknown": "未能可靠确认",
        "cloud_structure": "歌曲结构",
        "cloud_lyric_dna": "歌词 DNA",
        "cloud_lyrics": "5 版 Fake 完整歌词",
        "cloud_ai_lyrics": "AI 五版完整歌词",
        "cloud_lyrics_description": ("将使用当前 Music DNA、歌词结构和参考歌词生成五版原创歌词。"),
        "cloud_lyrics_theme": "可选新主题",
        "cloud_generate_lyrics": "生成 5 版 AI 完整歌词",
        "cloud_regenerate_lyrics": "重新生成 5 版 AI 完整歌词",
        "cloud_lyrics_generating": "AI 正在根据歌曲结构创作五版完整歌词…",
        "cloud_lyrics_refresh": "刷新歌词生成状态",
        "cloud_lyrics_failed": "AI 歌词生成失败",
        "cloud_lyrics_issues": "结构检查发现 {count} 个问题",
        "cloud_lyrics_structure": "结构",
        "cloud_copy_lyrics": "复制完整歌词",
        "cloud_copy_lyrics_hint": "点击歌词代码框右上角的复制图标，可直接粘贴到 Suno。",
        "cloud_section_help": "Verse / 主歌 · Chorus / 副歌 · Bridge / 桥段",
        "cloud_error": "AI 分析服务暂时不可用",
        "cloud_error_body": "本地歌曲不会受到影响，请稍后重新连接后再试。",
        "cloud_auth_error": "AI 云端连接已失效",
        "cloud_auth_error_body": "当前 AI 云端连接已失效，请重新输入邀请码连接。",
        "cloud_timeout_error_body": "连接 AI 云端服务超时，请稍后再试。",
        "cloud_unavailable_error_body": "暂时无法连接 AI 云端服务，请检查网络后再试。",
        "cloud_invalid_response_body": "AI 云端服务返回了无法识别的数据，本次不会提交音频。",
        "cloud_error_details": "高级详情",
        "cloud_error_code": "错误代码",
        "cloud_too_large": (
            "音频文件超过云端 AI 分析大小限制。\n\n"
            "当前文件：{current:.1f} MB\n\n云端上限：约 {limit:.1f} MB\n\n"
            "你可以压缩音频、导出较低码率版本，或裁剪测试片段后重新上传。"
        ),
        "cloud_unsupported_format": ("当前文件可进行本地分析，但暂不支持云端 AI 深度分析。"),
        "cloud_supported_formats": "AI 深度分析支持：{formats}",
        "cloud_capabilities_error": "无法获取云端分析能力，本次不会提交音频。",
        "cloud_will_prepare": (
            "当前音频需要为 AI 深度分析进行本地优化。软件将生成临时分析副本，原始音频不会被修改。"
        ),
        "cloud_preparing": "正在为 AI 深度分析优化音频…",
        "cloud_prepared": "音频已准备完成，正在进行 AI 深度分析…",
        "cloud_analyzing": "正在进行 AI 深度分析…",
        "cloud_uploading": "正在提交 AI 分析任务…",
        "cloud_running": "AI 正在分析歌曲，这通常需要几十秒，请不要重复提交。",
        "cloud_still_running": "AI 分析仍在云端处理中。你可以刷新状态，完成后结果会显示。",
        "cloud_refresh": "刷新 AI 分析状态",
        "cloud_status_unavailable": "暂时无法获取云端任务状态，请稍后刷新同一任务。",
        "cloud_recovered_completed": "已找到这首歌曲之前的 AI 分析结果。",
        "cloud_preparation_failed": "音频自动优化组件暂时不可用。",
        "next_no_song": "先上传一首你喜欢的参考歌曲。",
        "next_uploaded": "歌曲已准备好，下一步点击『开始分析歌曲』。",
        "next_local_done": (
            "基础分析完成。想进一步了解人声、编曲和氛围，可以运行 AI 深度分析。"
        ),
        "next_ai_done": "分析完成。你现在可以复制 Suno 提示词，或者继续生成 5 版原创歌词。",
        "next_lyrics_done": (
            "创作完成。选择最喜欢的一版，复制歌词和 Suno 提示词即可开始生成歌曲。"
        ),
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
        "ai_provider": "AI 服务",
        "provider_local": "本地生成（免费 / 不调用外部 API）",
        "provider_bailian": "阿里云百炼 / Qwen",
        "provider_openai": "OpenAI",
        "local_fallback": "使用本地规则生成，不创建在线 Client，不发送任何数据。",
        "bailian_api_key": "百炼 API Key（仅保留在当前运行内存）",
        "openai_api_key": "OpenAI API Key（仅保留在当前运行内存）",
        "api_key_help": "仅在点击生成时使用，不写入数据库、模板或日志。",
        "qwen_model": "Qwen 模型",
        "openai_model": "OpenAI 模型",
        "bailian_quota_note": "你的百炼账户可能包含免费额度，实际余额和有效期以百炼控制台为准。",
        "online_text_note": "只有点击生成时才会发送原创音乐文本字段；不发送音频或文件。",
        "missing_api_key": "请输入所选 AI 服务的 API Key。",
        "optimize_prompt": "AI 优化 Prompt",
        "optimize_requires_online": "AI 优化需要选择阿里云百炼 / Qwen 或 OpenAI。",
        "optimize_requires_key": "请先填写所选 AI 服务的 API Key。",
        "optimized_prompt": "优化后的 Suno Prompt",
        "optimization_explanation": "中文参考（不用于复制到 Suno）",
        "optimization_changes": "本次优化",
        "optimized_by": "由 {model} 优化",
        "optimization_failed": "AI Prompt 优化失败，原始 Prompt 已保留。",
        "optimization_failed_previous": "本次优化失败，下面仍保留上一次成功结果。",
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
        "caption": "Local music creation assistant · V0.3 Beta 1",
        "dashboard": "Dashboard 首页",
        "analyze": "Music Studio 音乐工作台",
        "guide": "First time?",
        "guide_body": (
            "1. Upload a reference song\n"
            "2. Click Start Song Analysis\n"
            "3. Review the song characteristics\n"
            "4. Run AI Deep Analysis\n"
            "5. Copy the Suno Prompt\n"
            "6. Generate five original lyric versions for a new song with a similar feel\n\n"
            "You do not need to understand BPM, arrangement or instruments. The app organizes "
            "them for you."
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
            "Drop in a song you like. We will analyze its style, vocal, instruments, structure, "
            "emotion and production character."
        ),
        "upload_section": "1  Upload a Reference Song",
        "accurate_lyrics_option": "I have accurate lyrics (optional)",
        "accurate_lyrics_note": (
            "Accurate lyrics improve structure analysis and later original lyrics. You can "
            "continue without them."
        ),
        "analysis_section": "2  Start Analysis",
        "analysis_help": (
            "This usually takes some time. You can continue browsing other pages while it runs."
        ),
        "original_intro": (
            "Describe an original song to generate DNA, a Suno Prompt and lyric direction."
        ),
        "templates": "Templates",
        "template_select": "Select template",
        "template_none_option": "Choose a template",
        "template_apply": "Apply Template",
        "template_current": "Current template",
        "template_empty": "No templates yet. Save your first one below.",
        "template_manage": "Template Management",
        "template_name": "Template name",
        "template_name_placeholder": "Example: City Pop",
        "template_create": "Save as New Template",
        "template_update": "Update with Current Settings",
        "template_delete": "Delete Current Template",
        "template_delete_confirm": (
            'Delete template "{name}"? Your other templates will not be affected.'
        ),
        "template_confirm": "Confirm Delete",
        "template_cancel": "Cancel",
        "template_applied": "Template applied: {name}",
        "template_created": "Template created: {name}",
        "template_updated": "Template updated: {name}",
        "template_deleted": "Template deleted: {name}",
        "template_select_first": "Please select a template first.",
        "template_not_found": "This template no longer exists. Please select another.",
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
        "analyze_upload": "Start Song Analysis",
        "analyzing": (
            "Reading the waveform and transcribing lyrics; Intel Macs may need a few minutes…"
        ),
        "analysis_error": "Analysis failed",
        "audio_results": "Real Audio Analysis",
        "confidence": "Confidence",
        "audio_suno_prompt": "Suno Style Prompt (keep the Negative Prompt separate)",
        "prompt_quality": "Prompt Quality Analysis",
        "prompt_recognized": "Recognized information",
        "prompt_suggestions": "Can be enhanced",
        "prompt_risks": "Risk notices",
        "audio_negative_prompt": "Negative Prompt (paste into Suno Exclude/Negative)",
        "transcript": "Recognized lyrics (local Whisper)",
        "transcript_empty": (
            "No clear lyrics were recognized, so lyric drafts cannot be generated yet."
        ),
        "lyrics_unavailable": (
            "No lyric drafts are available because no usable reference lyrics were found. "
            "Upload or paste accurate lyrics and re-analyze to generate five original drafts."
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
        "cloud_title": "AI Deep Analysis",
        "cloud_fake": "Test mode is active. No real AI service receives the audio.",
        "cloud_consent": (
            "Understand the song's vocal, arrangement, atmosphere and production in more detail, "
            "then create a Suno-ready Prompt. It starts only after you click."
        ),
        "cloud_invite": "Test invite code",
        "cloud_connect": "Connect AI Cloud",
        "cloud_connected": "AI Cloud connected.",
        "cloud_quota": "Available today",
        "cloud_button": "Run Fake AI Deep Analysis",
        "cloud_real_button": "Start AI Deep Analysis",
        "cloud_need_audio": "Select one audio file first.",
        "cloud_result": "Fake AI Music DNA",
        "cloud_real_result": "What does this song feel like?",
        "cloud_prompt": "Fake Suno Prompt",
        "cloud_real_prompt": "Professional Suno Prompt",
        "cloud_chinese_reference": "Complete Chinese Reference",
        "cloud_professional_analysis": "View Professional Analysis",
        "cloud_suno_ready": "Ready for Suno",
        "cloud_suno_help": (
            "Organized from the reference song's style, vocal, instruments, structure, dynamics "
            "and production. Paste it directly into Suno's Styles field."
        ),
        "cloud_copy_prompt": "Copy Suno Prompt",
        "cloud_copy_hint": "Use the copy icon in the top-right corner of the code box.",
        "cloud_why_prompt": "Why is it written this way?",
        "cloud_chinese_not_copy": (
            "The Chinese reference helps you understand the Prompt and does not need to be "
            "copied into Suno."
        ),
        "cloud_unknown": "Not reliably determined",
        "cloud_structure": "Song Structure",
        "cloud_lyric_dna": "Lyric DNA",
        "cloud_lyrics": "Five Complete Fake Lyric Versions",
        "cloud_ai_lyrics": "Five Complete AI Lyric Versions",
        "cloud_lyrics_description": (
            "Use the current Music DNA, lyric structure, and reference lyrics to create five "
            "original full lyric versions."
        ),
        "cloud_lyrics_theme": "Optional new theme",
        "cloud_generate_lyrics": "Generate 5 Complete AI Lyrics",
        "cloud_regenerate_lyrics": "Regenerate 5 Complete AI Lyrics",
        "cloud_lyrics_generating": "AI is creating five full lyrics from the song structure…",
        "cloud_lyrics_refresh": "Refresh lyric generation status",
        "cloud_lyrics_failed": "AI lyric generation failed",
        "cloud_lyrics_issues": "Structure checks found {count} issues",
        "cloud_lyrics_structure": "Structure",
        "cloud_copy_lyrics": "Copy Complete Lyrics",
        "cloud_copy_lyrics_hint": (
            "Use the copy icon in the top-right corner of the lyric code box, then paste into Suno."
        ),
        "cloud_section_help": "Verse / 主歌 · Chorus / 副歌 · Bridge / 桥段",
        "cloud_error": "AI analysis service is temporarily unavailable",
        "cloud_error_body": "Your local song is unaffected. Please reconnect and try again later.",
        "cloud_auth_error": "AI cloud connection expired",
        "cloud_auth_error_body": (
            "This AI cloud connection is no longer valid. Enter the invite code to reconnect."
        ),
        "cloud_timeout_error_body": "The AI cloud connection timed out. Please try again later.",
        "cloud_unavailable_error_body": (
            "The AI cloud service cannot be reached. Check your network and try again."
        ),
        "cloud_invalid_response_body": (
            "The AI cloud service returned unrecognized data. No audio will be submitted."
        ),
        "cloud_error_details": "Advanced details",
        "cloud_error_code": "Error code",
        "cloud_too_large": (
            "The audio file exceeds the cloud AI analysis size limit.\n\n"
            "Current file: {current:.1f} MB\n\nCloud limit: about {limit:.1f} MB\n\n"
            "Compress the audio, export a lower-bitrate version, or upload a shorter test clip."
        ),
        "cloud_unsupported_format": (
            "This file can still be analyzed locally, but its format is not currently supported "
            "for cloud AI deep analysis."
        ),
        "cloud_supported_formats": "AI deep analysis supports: {formats}",
        "cloud_capabilities_error": (
            "Cloud analysis capabilities are unavailable, so no audio will be submitted."
        ),
        "cloud_will_prepare": (
            "This audio needs local optimization for AI deep analysis. The app will create a "
            "temporary analysis copy; the original audio will not be modified."
        ),
        "cloud_preparing": "Optimizing audio for AI deep analysis…",
        "cloud_prepared": "Audio is ready. Starting AI deep analysis…",
        "cloud_analyzing": "Running AI deep analysis…",
        "cloud_uploading": "Submitting the AI analysis job…",
        "cloud_running": "AI is analyzing the song. This can take some time; do not resubmit.",
        "cloud_still_running": (
            "AI analysis is still running in the cloud. Refresh its status to show the result "
            "when ready."
        ),
        "cloud_refresh": "Refresh AI analysis status",
        "cloud_status_unavailable": (
            "The cloud job status is temporarily unavailable. Refresh the same job later."
        ),
        "cloud_recovered_completed": "A previous AI analysis result was found for this song.",
        "cloud_preparation_failed": "The automatic audio optimization component is unavailable.",
        "next_no_song": "Upload a reference song you like first.",
        "next_uploaded": "Your song is ready. Next, click Start Song Analysis.",
        "next_local_done": (
            "Basic analysis is complete. Run AI Deep Analysis to understand the vocal, "
            "arrangement and atmosphere in more detail."
        ),
        "next_ai_done": (
            "Analysis is complete. Copy the Suno Prompt or continue with five original lyrics."
        ),
        "next_lyrics_done": (
            "Creation is complete. Choose a favorite version, then copy the lyrics and Suno "
            "Prompt to start generating your song."
        ),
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
        "ai_provider": "AI service",
        "provider_local": "Local generation (free / no external API)",
        "provider_bailian": "Alibaba Cloud Model Studio / Qwen",
        "provider_openai": "OpenAI",
        "local_fallback": "Uses local rules without creating an online client or sending data.",
        "bailian_api_key": "Bailian API Key (kept only in runtime memory)",
        "openai_api_key": "OpenAI API Key (kept only in runtime memory)",
        "api_key_help": "Used only after Generate; never saved to the database, templates or logs.",
        "qwen_model": "Qwen model",
        "openai_model": "OpenAI model",
        "bailian_quota_note": (
            "Your Bailian account may include free quota. Check the Bailian console for the "
            "current balance and expiry."
        ),
        "online_text_note": (
            "Only original-music text fields are sent after Generate is clicked; audio and files "
            "are never sent."
        ),
        "missing_api_key": "Enter the API Key for the selected AI service.",
        "optimize_prompt": "AI Optimize Prompt",
        "optimize_requires_online": (
            "AI optimization requires Alibaba Cloud Model Studio / Qwen or OpenAI."
        ),
        "optimize_requires_key": "Enter the API Key for the selected AI service first.",
        "optimized_prompt": "Optimized Suno Prompt",
        "optimization_explanation": "Chinese Reference (not for pasting into Suno)",
        "optimization_changes": "What Changed",
        "optimized_by": "Optimized by {model}",
        "optimization_failed": "AI Prompt optimization failed. The original Prompt is safe.",
        "optimization_failed_previous": (
            "This optimization failed. The previous successful result is still shown below."
        ),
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

UI_DISPLAY_LABELS = {
    "zh": {
        "genre": "曲风（Genre）",
        "tempo": "速度（Tempo）",
        "vocal": "人声（Vocal）",
        "instrumentation": "乐器与职责（Instrumentation）",
        "groove": "节奏与律动（Groove）",
        "mood": "情绪（Mood）",
        "atmosphere": "整体氛围（Atmosphere）",
        "arrangement": "编曲结构（Arrangement）",
        "dynamics": "动态（Dynamics）",
        "production": "制作特点（Production）",
        "hook": "记忆点（Hook）",
        "cultural_regional_influence": "地方 / 民族音乐影响",
    },
    "en": {
        "genre": "Genre",
        "tempo": "Tempo",
        "vocal": "Vocal",
        "instrumentation": "Instrumentation & Roles",
        "groove": "Groove",
        "mood": "Mood",
        "atmosphere": "Atmosphere",
        "arrangement": "Arrangement",
        "dynamics": "Dynamics",
        "production": "Production",
        "hook": "Hook",
        "cultural_regional_influence": "Cultural / Regional Influence",
    },
}

UI_TERMINOLOGY_ZH = {
    "bright": "明亮",
    "clear": "清晰",
    "polished": "精致、经过良好处理",
    "mid-to-high": "中高音区",
    "confident": "自信、有支撑",
    "rhythmic": "节奏明确",
    "layered backing harmonies": "多层和声",
    "four-on-the-floor": "四拍落地律动",
    "syncopated": "切分",
    "build-up": "蓄力推进",
    "breakdown": "收束 / 对比段",
}

LYRIC_VERSION_UI = {
    "zh": {
        "reference_structure": (
            "① 结构贴合",
            "结构贴合版",
            "重点参考原曲的段落安排、歌词密度和情绪推进，但重新创作内容。",
        ),
        "rhyme_parallelism": (
            "② 押韵工整",
            "押韵工整版",
            "加强尾韵、对仗和句式整齐度，更强调中文歌词的节奏感。",
        ),
        "natural_anti_ai": (
            "③ 自然去 AI",
            "自然去 AI 感版",
            "减少套路化意象和刻意煽情，让表达更像真实创作者写出的歌词。",
        ),
        "hook_focus": (
            "④ 副歌记忆点",
            "副歌记忆点版",
            "重点强化标题、Hook 和副歌重复性，更适合短视频传播和快速记忆。",
        ),
        "artistic": (
            "⑤ 艺术表达",
            "艺术表达版",
            "允许更自由的结构和意象表达，强调画面、留白和个人创作感。",
        ),
    },
    "en": {
        "reference_structure": (
            "1 Structure Match",
            "Structure Match",
            "Follows the reference section order, lyric density and emotional progression while "
            "creating entirely new content.",
        ),
        "rhyme_parallelism": (
            "2 Rhyme & Parallelism",
            "Rhyme & Parallelism",
            "Strengthens natural rhyme, paired lines and rhythmic sentence structure.",
        ),
        "natural_anti_ai": (
            "3 Natural / Anti-AI",
            "Natural / Anti-AI",
            "Uses concrete, human details and reduces formulaic imagery or forced emotion.",
        ),
        "hook_focus": (
            "4 Hook Focus",
            "Hook Focus",
            "Strengthens the title, hook and memorable chorus repetition.",
        ),
        "artistic": (
            "5 Artistic",
            "Artistic",
            "Uses imagery, restraint and personal expression while remaining singable.",
        ),
    },
}

PROMPT_CATEGORY_LABELS = {
    "zh": {
        "style": "风格",
        "tempo": "节奏",
        "vocal": "人声",
        "instrumentation": "乐器",
        "mood": "情绪",
        "arrangement": "编曲",
        "dynamics": "动态",
        "production": "制作",
    },
    "en": {
        "style": "Style",
        "tempo": "Tempo",
        "vocal": "Vocal",
        "instrumentation": "Instrumentation",
        "mood": "Mood",
        "arrangement": "Arrangement",
        "dynamics": "Dynamics",
        "production": "Production",
    },
}

PROMPT_SUGGESTIONS_ZH = {
    "Add a clearer genre or era direction.": "增加更明确的曲风或年代声音特征。",
    "Add a tempo direction or approximate BPM.": "增加节奏方向或大致 BPM。",
    "Add a vocal type or performance character.": "增加人声类型或演唱质感。",
    "Add a few defining instruments or textures.": "增加几种标志性乐器或音色。",
    "Add a clearer emotional direction.": "增加更明确的情绪方向。",
    "Add a song-section or arrangement direction.": "增加歌曲段落或编曲走向。",
    "Add an energy build or climax dynamic.": "增加能量递进或高潮动态变化。",
    "Add production, mix, or spatial direction.": "增加制作质感、混音或空间方向。",
}

PROMPT_WARNINGS_ZH = {
    "The prompt is empty; start with one musical direction.": (
        "Prompt 目前为空，可以先从一个音乐方向开始。"
    ),
    "Keep negative items in Suno's separate Negative Prompt box.": (
        "检测到 Negative Prompt 内容，建议放在 Suno 独立的禁止提示词区域。"
    ),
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
        "work-mode": "upload",
        "audio_analyses": [],
        "ai_original_results": [],
        "ai_original_songs": [],
        "ai_original_context": None,
        "analysis_job_id": "",
        "loaded_analysis_job_id": "",
        "player_audio": None,
        "player_name": "",
        "original-song-count": 1,
        "original-target-age": "18–24",
        "original-usage": "个人创作 Personal",
        "original-theme": "",
        "template-selection-id": 0,
        "active-template-id": 0,
        "active-template-name": "",
        "template-name": "",
        "template-delete-confirm-id": 0,
        "template-notice": "",
        "pending-template-selection-id": None,
        "pending-template-name": None,
        "ai-provider": LOCAL_PROVIDER,
        "bailian-api-key": "",
        "bailian-model": "qwen3.7-plus",
        "openai-api-key": os.environ.get("OPENAI_API_KEY", ""),
        "openai-model": "gpt-5.6-terra",
        "original-prompt-optimizations": {},
        "cloud-analysis-result": None,
        "cloud-analysis-job-id": "",
        "cloud-analysis-request-id": "",
        "cloud-active-analysis-job": None,
        "cloud-job-lookup-audio-hash": "",
        "cloud-invite-code": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _sync_navigation_page(navigation_key: str) -> None:
    st.session_state.page = st.session_state[navigation_key]


def _sync_work_mode(work_mode_key: str) -> None:
    st.session_state["work-mode"] = st.session_state[work_mode_key]


def _open_music_studio() -> None:
    st.session_state.page = "analyze"
    st.session_state.pop("navigation-page-zh", None)
    st.session_state.pop("navigation-page-en", None)


def _render_sidebar(text: dict[str, str]) -> None:
    with st.sidebar:
        st.title("🎵 Music DNA Agent")
        st.caption(text["caption"])
        navigation_key = (
            "navigation-page-zh" if st.session_state.language == "中文" else "navigation-page-en"
        )
        st.session_state[navigation_key] = st.session_state.page
        st.radio(
            "Navigation / 导航",
            options=["dashboard", "analyze"],
            format_func=lambda page: text[page],
            index=0 if st.session_state.page == "dashboard" else 1,
            key=navigation_key,
            on_change=_sync_navigation_page,
            args=(navigation_key,),
        )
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
    elif job.status == "complete" and st.session_state.loaded_analysis_job_id != job_id:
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
        st.button(
            text["new_project"],
            type="primary",
            use_container_width=True,
            on_click=_open_music_studio,
        )
    st.subheader(text["history"])
    st.info(text["history_empty"])
    with st.expander(text["data_info"]):
        st.write(text["data_body"])
        st.code(str(database_path), language=None)


def _render_dna(dna: MusicDNA) -> None:
    for key, value in dna.to_dict().items():
        st.markdown(f"**{DNA_LABELS[key]}**")
        st.write(value)


def _render_prompt_quality_analysis(prompt: str, text: dict[str, str]) -> None:
    """Render one shared, non-judgmental analysis for audio and original prompts."""
    analysis = analyze_prompt_quality(prompt)
    language = "zh" if text is TEXT["zh"] else "en"
    st.markdown(f"**{text['prompt_quality']}**")

    recognized_items = [
        (field_name, getattr(analysis.recognized, field_name))
        for field_name in PROMPT_CATEGORY_LABELS[language]
        if getattr(analysis.recognized, field_name)
    ]
    if recognized_items:
        st.markdown(f"**{text['prompt_recognized']}**")
        for field_name, evidence in recognized_items:
            label = PROMPT_CATEGORY_LABELS[language][field_name]
            st.markdown(f"✅ **{label}**  \n{' / '.join(evidence)}")

    if analysis.suggestions:
        st.markdown(f"⚠️ **{text['prompt_suggestions']}**")
        for suggestion in analysis.suggestions:
            displayed = (
                PROMPT_SUGGESTIONS_ZH.get(suggestion, suggestion)
                if language == "zh"
                else suggestion
            )
            st.markdown(f"- {displayed}")

    if analysis.warnings:
        st.markdown(f"⚠️ **{text['prompt_risks']}**")
        for warning in analysis.warnings:
            displayed = PROMPT_WARNINGS_ZH.get(warning, warning) if language == "zh" else warning
            st.warning(displayed)


def _app_data_root() -> Path:
    return Path(
        os.environ.get(
            "MUSIC_DNA_AGENT_DATA_DIR",
            Path.home() / "Library" / "Application Support" / "MusicDNAgent",
        )
    )


def _cloud_client() -> CloudClient:
    data_root = _app_data_root()
    return CloudClient(
        gateway_url(),
        InstallationIdentityStore(data_root / "cloud_installation.json"),
    )


def _cloud_job_store() -> CloudJobStore:
    return CloudJobStore(_app_data_root() / "cloud_jobs.json")


def _ui_language(text: dict[str, str]) -> str:
    return "zh" if text is TEXT["zh"] else "en"


def _display_value(value: object, language: str) -> object:
    if language != "zh" or not isinstance(value, str):
        return value
    displayed = value
    for source, translated in UI_TERMINOLOGY_ZH.items():
        displayed = displayed.replace(source, translated).replace(source.title(), translated)
    return displayed


def _known_music_value(result: DeepAnalysisResult, name: str) -> object | None:
    inferred = getattr(result.music_dna, name)
    if inferred.status == "unknown" or inferred.value in (None, "", []):
        return None
    return inferred.value


def _render_safe_cloud_error(code: str, text: dict[str, str], *, warning: bool = False) -> None:
    renderer = st.warning if warning else st.error
    title = text["cloud_auth_error"] if code == "UNAUTHORIZED_INSTALLATION" else text["cloud_error"]
    body_key = {
        "UNAUTHORIZED_INSTALLATION": "cloud_auth_error_body",
        "GATEWAY_TIMEOUT": "cloud_timeout_error_body",
        "GATEWAY_UNAVAILABLE": "cloud_unavailable_error_body",
        "INVALID_RESPONSE": "cloud_invalid_response_body",
        "CLOUD_CAPABILITIES_UNAVAILABLE": "cloud_capabilities_error",
    }.get(code, "cloud_error_body")
    renderer(f"**{title}**\n\n{text[body_key]}")
    with st.expander(text["cloud_error_details"], expanded=False):
        st.caption(f"{text['cloud_error_code']}: {code}")


def _render_cloud_registration(client: CloudClient, text: dict[str, str]) -> None:
    invite = st.text_input(text["cloud_invite"], type="password", key="cloud-invite-code")
    if st.button(text["cloud_connect"], disabled=not invite.strip(), key="cloud-connect"):
        try:
            client.register(invite.strip())
            st.session_state.pop("cloud-invite-code", None)
            st.success(text["cloud_connected"])
            st.rerun()
        except CloudGatewayError as error:
            _render_safe_cloud_error(error.code, text)


def _render_music_summary(result: DeepAnalysisResult, text: dict[str, str]) -> None:
    language = _ui_language(text)
    summary_items: list[tuple[str, object]] = []
    for name in ("genre", "vocal", "mood", "atmosphere", "instrumentation"):
        value = _known_music_value(result, name)
        if value is not None:
            summary_items.append((UI_DISPLAY_LABELS[language][name], value))
    tempo = None
    if result.resolved_music_dna and result.resolved_music_dna.tempo.resolved_bpm:
        tempo = f"{result.resolved_music_dna.tempo.resolved_bpm:g} BPM"
    else:
        tempo = _known_music_value(result, "tempo")
    if tempo is not None:
        summary_items.insert(1, (UI_DISPLAY_LABELS[language]["tempo"], tempo))
    if not summary_items:
        return
    columns = st.columns(2)
    for index, (label, value) in enumerate(summary_items):
        with columns[index % 2]:
            with st.container(border=True):
                st.caption(label)
                displayed = _display_value(value, language)
                summary = (
                    " · ".join(str(item) for item in displayed)
                    if isinstance(displayed, list)
                    else displayed
                )
                st.write(summary)


def _render_professional_analysis(result: DeepAnalysisResult, text: dict[str, str]) -> None:
    language = _ui_language(text)
    with st.expander(text["cloud_professional_analysis"], expanded=False):
        for name in (
            "genre",
            "vocal",
            "instrumentation",
            "groove",
            "mood",
            "atmosphere",
            "arrangement",
            "dynamics",
            "production",
            "hook",
            "cultural_regional_influence",
        ):
            value = _known_music_value(result, name)
            if value is None:
                continue
            st.markdown(f"**{UI_DISPLAY_LABELS[language][name]}**")
            st.write(_display_value(value, language))
        st.markdown(f"**{text['cloud_structure']}**")
        for section in result.music_dna.sections:
            timing = (
                f"{section.approximate_start:.1f}s–{section.approximate_end:.1f}s"
                if section.approximate_start is not None
                and section.approximate_end is not None
                else text["cloud_unknown"]
            )
            st.write(
                f"{section.section_type} · {timing} · "
                f"{section.energy or text['cloud_unknown']}"
            )
        st.markdown(f"**{text['cloud_lyric_dna']}**")
        for name in (
            "language",
            "structure",
            "line_design",
            "rhyme",
            "parallelism",
            "hook",
            "emotional_arc",
        ):
            value = getattr(result.lyric_dna, name)
            if value not in (None, "", []):
                st.markdown(f"**{name.replace('_', ' ').title()}**")
                st.write(value)


def _render_full_lyric_versions(versions, text: dict[str, str]) -> None:
    if not versions:
        return
    language = _ui_language(text)
    labels = [LYRIC_VERSION_UI[language][version.version_type][0] for version in versions]
    for tab, version in zip(st.tabs(labels), versions):
        _, display_name, description = LYRIC_VERSION_UI[language][version.version_type]
        with tab:
            st.subheader(version.title)
            st.markdown(f"**{display_name}**")
            st.caption(description)
            st.markdown(f"**{text['cloud_lyrics_structure']}**")
            st.write(" → ".join(version.structure_summary))
            st.caption(text["cloud_section_help"])
            st.markdown(f"**{text['cloud_copy_lyrics']}**")
            st.code(version.render_lyrics(), language=None, wrap_lines=True)
            st.caption(text["cloud_copy_lyrics_hint"])


def _render_cloud_result(result: DeepAnalysisResult, text: dict[str, str]) -> None:
    if result.is_fake:
        st.warning(text["cloud_fake"])
    st.subheader(text["cloud_result"] if result.is_fake else text["cloud_real_result"])
    _render_music_summary(result, text)
    _render_professional_analysis(result, text)
    professional = (
        compile_professional_suno_prompt(result.resolved_music_dna)
        if result.resolved_music_dna is not None
        else None
    )
    displayed_prompt = professional.prompt_en if professional else result.suno_prompt
    displayed_reference = professional.reference_zh if professional else result.chinese_reference
    with st.container(border=True):
        st.subheader(text["cloud_suno_ready"])
        st.markdown(f"**{text['cloud_prompt'] if result.is_fake else text['cloud_real_prompt']}**")
        st.caption(text["cloud_suno_help"])
        st.markdown(f"**{text['cloud_copy_prompt']}**")
        st.code(displayed_prompt, language=None, wrap_lines=True)
        st.caption(text["cloud_copy_hint"])
        with st.expander(text["cloud_why_prompt"], expanded=False):
            st.subheader(text["cloud_chinese_reference"])
            st.info(text["cloud_chinese_not_copy"])
            st.write(displayed_reference)
    if result.lyric_versions:
        st.subheader(text["cloud_lyrics"])
        _render_full_lyric_versions(result.lyric_versions, text)


def _render_lyric_generation_result(generation, text: dict[str, str]) -> None:
    if not generation.result:
        return
    issues = generation.result.validation_issues
    if issues:
        st.warning(text["cloud_lyrics_issues"].format(count=len(issues)))
        for issue in issues:
            st.caption(f"{issue.code}: {issue.message}")
    if generation.result.lyrics:
        _render_full_lyric_versions(generation.result.lyrics, text)


def _render_cloud_lyric_generation(
    client: CloudClient,
    *,
    analysis_job_id: str,
    reference_lyrics: str,
    capabilities,
    text: dict[str, str],
) -> None:
    if not capabilities or not capabilities.lyrics_generation_supported:
        return
    state_job_id = st.session_state.get("cloud-lyric-generation-job-id")
    if state_job_id != analysis_job_id:
        st.session_state["cloud-lyric-generation-job-id"] = analysis_job_id
        st.session_state["cloud-lyric-generation"] = None
        st.session_state["cloud-lyric-generation-looked-up"] = False
    generation_data = st.session_state.get("cloud-lyric-generation")
    if not generation_data and not st.session_state.get("cloud-lyric-generation-looked-up"):
        st.session_state["cloud-lyric-generation-looked-up"] = True
        try:
            generation = client.get_latest_lyric_generation(analysis_job_id)
            generation_data = generation.model_dump()
            st.session_state["cloud-lyric-generation"] = generation_data
        except CloudGatewayError as error:
            if error.code != "LYRIC_GENERATION_NOT_FOUND":
                _render_safe_cloud_error(error.code, text)
    generation = None
    if generation_data:
        generation = LyricGeneration.model_validate(generation_data)
    st.subheader(text["cloud_ai_lyrics"])
    st.caption(text["cloud_lyrics_description"])
    theme = st.text_input(
        text["cloud_lyrics_theme"],
        key=f"cloud-lyric-theme-{analysis_job_id}",
    )
    running = bool(generation and generation.status in {"pending", "running"})
    if running:
        st.info(text["cloud_lyrics_generating"])
        if st.button(text["cloud_lyrics_refresh"], key=f"cloud-lyric-refresh-{analysis_job_id}"):
            try:
                refreshed = client.get_lyric_generation(generation.id)
                st.session_state["cloud-lyric-generation"] = refreshed.model_dump()
                st.rerun()
            except CloudGatewayError as error:
                _render_safe_cloud_error(error.code, text)
    button_label = (
        text["cloud_regenerate_lyrics"]
        if generation and generation.status == "completed"
        else text["cloud_generate_lyrics"]
    )
    if st.button(
        button_label,
        disabled=running,
        key=f"cloud-lyric-generate-{analysis_job_id}",
    ):
        try:
            created = client.create_lyric_generation(
                analysis_job_id,
                request_id=str(uuid.uuid4()),
                reference_lyrics=reference_lyrics,
                theme=theme.strip(),
                language=("zh" if st.session_state.get("language", "中文") == "中文" else "en"),
            )
            st.session_state["cloud-lyric-generation"] = created.model_dump()
            if created.status in {"pending", "running"}:
                created = client.poll_lyric_generation(created.id)
                st.session_state["cloud-lyric-generation"] = created.model_dump()
            st.rerun()
        except CloudGatewayError as error:
            st.error(text["cloud_lyrics_failed"])
            with st.expander(text["cloud_error_details"], expanded=False):
                st.caption(f"{text['cloud_error_code']}: {error.code}")
    if generation:
        if generation.status == "failed":
            st.error(f"{text['cloud_lyrics_failed']} [{generation.error_type or 'FAILED'}]")
        _render_lyric_generation_result(generation, text)


def _remember_cloud_job(job: AnalysisJob, *, audio_hash: str, request_id: str) -> None:
    st.session_state["cloud-analysis-job-id"] = job.id
    st.session_state["cloud-analysis-request-id"] = request_id
    st.session_state["cloud-active-analysis-job"] = {
        "audio_hash": audio_hash,
        "job_id": job.id,
        "request_id": request_id,
        "created_at": job.created_at.isoformat(),
        "status": job.status,
    }
    _cloud_job_store().save(
        CloudJobReference(
            source_audio_hash=audio_hash,
            job_id=job.id,
            request_id=request_id,
            status=job.status,
            created_at=job.created_at.isoformat(),
            updated_at=datetime.now().astimezone().isoformat(),
        )
    )


def _accept_cloud_job_result(job: AnalysisJob, *, audio_hash: str, request_id: str) -> None:
    _remember_cloud_job(job, audio_hash=audio_hash, request_id=request_id)
    if job.status == "completed" and job.result:
        st.session_state["cloud-analysis-result"] = job.result.model_dump()


def _render_cloud_analysis(uploaded_files: list[object], text: dict[str, str]) -> None:
    with st.expander(text["cloud_title"], expanded=False):
        st.caption(text["cloud_consent"])
        client = _cloud_client()
        identity = client.identity()
        capabilities = None
        matching_analysis = None
        if not identity.token:
            _render_cloud_registration(client, text)
        else:
            quota = None
            try:
                capabilities = client.get_capabilities()
                quota = client.get_quota()
                st.metric(text["cloud_quota"], f"{quota.remaining} / {quota.limit}")
                if capabilities.is_fake:
                    st.warning(text["cloud_fake"])
            except CloudGatewayError as error:
                if error.code == "UNAUTHORIZED_INSTALLATION":
                    client.invalidate_registration()
                    st.session_state["cloud-invite-code"] = ""
                    _render_safe_cloud_error(error.code, text)
                    _render_cloud_registration(client, text)
                else:
                    safe_code = (
                        error.code
                        if error.code
                        in {"GATEWAY_TIMEOUT", "GATEWAY_UNAVAILABLE", "INVALID_RESPONSE"}
                        else "CLOUD_CAPABILITIES_UNAVAILABLE"
                    )
                    _render_safe_cloud_error(safe_code, text)
            audio_bytes = (
                uploaded_files[0].getvalue()
                if uploaded_files
                else st.session_state.get("player_audio")
            )
            source_name = (
                uploaded_files[0].name
                if uploaded_files
                else st.session_state.get("player_name") or "audio.mp3"
            )
            matching_analysis = next(
                (
                    analysis
                    for analysis in st.session_state.audio_analyses
                    if analysis.file_name == source_name
                ),
                None,
            )
            duration_seconds = (
                matching_analysis.features.duration_seconds if matching_analysis else None
            )
            preflight_error = None
            preparation_needed = False
            if capabilities and audio_bytes:
                supported_formats = {item.lower() for item in capabilities.supported_audio_formats}
                suffix = Path(source_name).suffix.lower().removeprefix(".")
                st.caption(
                    text["cloud_supported_formats"].format(
                        formats=", ".join(item.upper() for item in sorted(supported_formats))
                    )
                )
                preparation_needed, _ = needs_cloud_preparation(
                    audio_size_bytes=len(audio_bytes),
                    file_name=source_name,
                    max_audio_size_bytes=capabilities.max_audio_size_bytes,
                    supported_audio_formats=capabilities.supported_audio_formats,
                )
                can_prepare = (
                    not capabilities.is_fake and capabilities.audio_preprocessing_supported
                )
                if preparation_needed and can_prepare:
                    st.info(text["cloud_will_prepare"])
                elif suffix not in supported_formats:
                    preflight_error = "UNSUPPORTED_AUDIO_FORMAT"
                    st.warning(text["cloud_unsupported_format"])
                    with st.expander(text["cloud_error_details"], expanded=False):
                        st.caption(f"{text['cloud_error_code']}: {preflight_error}")
                elif len(audio_bytes) > capabilities.max_audio_size_bytes:
                    preflight_error = "AUDIO_TOO_LARGE"
                    st.error(
                        text["cloud_too_large"].format(
                            current=len(audio_bytes) / 1_000_000,
                            limit=capabilities.max_audio_size_bytes / 1_000_000,
                        )
                    )
                    with st.expander(text["cloud_error_details"], expanded=False):
                        st.caption(f"{text['cloud_error_code']}: {preflight_error}")
                elif (
                    duration_seconds is not None
                    and duration_seconds > capabilities.max_audio_duration_seconds
                ):
                    preflight_error = "AUDIO_TOO_LONG"
                    _render_safe_cloud_error(preflight_error, text)
            current_audio_hash = sha256(audio_bytes).hexdigest() if audio_bytes else ""
            active_job = st.session_state.get("cloud-active-analysis-job")
            if active_job and active_job.get("audio_hash") != current_audio_hash:
                st.session_state["cloud-active-analysis-job"] = None
                st.session_state["cloud-analysis-result"] = None
                st.session_state["cloud-analysis-job-id"] = ""
                st.session_state["cloud-analysis-request-id"] = ""
                active_job = None

            if current_audio_hash and active_job is None:
                local_reference = _cloud_job_store().get(current_audio_hash)
                if local_reference:
                    active_job = {
                        "audio_hash": local_reference.source_audio_hash,
                        "job_id": local_reference.job_id,
                        "request_id": local_reference.request_id,
                        "created_at": local_reference.created_at,
                        "status": local_reference.status,
                    }
                    st.session_state["cloud-active-analysis-job"] = active_job
                elif (
                    capabilities
                    and st.session_state.get("cloud-job-lookup-audio-hash") != current_audio_hash
                ):
                    st.session_state["cloud-job-lookup-audio-hash"] = current_audio_hash
                    try:
                        recovered_job = client.find_job_by_source_hash(current_audio_hash)
                        _accept_cloud_job_result(
                            recovered_job,
                            audio_hash=current_audio_hash,
                            request_id=recovered_job.request_id,
                        )
                        active_job = st.session_state["cloud-active-analysis-job"]
                    except CloudGatewayError as error:
                        if error.code != "JOB_NOT_FOUND":
                            st.warning(text["cloud_status_unavailable"])

            active_job_running = bool(
                active_job and active_job.get("status") in {"pending", "running"}
            )
            active_job_needs_fetch = bool(
                active_job
                and (
                    active_job.get("status") in {"pending", "running"}
                    or st.session_state.get("cloud-analysis-result") is None
                )
            )
            if active_job_needs_fetch:
                try:
                    existing_job = client.get_job(str(active_job["job_id"]))
                    _accept_cloud_job_result(
                        existing_job,
                        audio_hash=current_audio_hash,
                        request_id=str(active_job["request_id"]),
                    )
                    active_job = st.session_state["cloud-active-analysis-job"]
                    active_job_running = existing_job.status in {"pending", "running"}
                    if existing_job.status == "failed":
                        _render_safe_cloud_error(
                            existing_job.error_type or "JOB_FAILED", text
                        )
                except CloudGatewayError as error:
                    if error.code == "JOB_NOT_FOUND":
                        _cloud_job_store().remove(current_audio_hash)
                        st.session_state["cloud-active-analysis-job"] = None
                        active_job = None
                        active_job_running = False
                    else:
                        st.warning(text["cloud_status_unavailable"])
                if active_job_running:
                    st.info(text["cloud_still_running"])
                    if st.button(text["cloud_refresh"], key="cloud-refresh-job"):
                        st.rerun()
            active_job_completed = bool(
                active_job
                and active_job.get("status") == "completed"
                and st.session_state.get("cloud-analysis-result") is not None
            )
            if active_job_completed:
                st.success(text["cloud_recovered_completed"])
            can_run = (
                bool(audio_bytes)
                and capabilities is not None
                and quota is not None
                and quota.remaining > 0
                and preflight_error is None
                and not active_job_running
                and not active_job_completed
            )
            if not audio_bytes:
                st.info(text["cloud_need_audio"])
            button_label = text["cloud_real_button"]
            if capabilities and capabilities.is_fake:
                button_label = text["cloud_button"]
            if st.button(button_label, disabled=not can_run, key="cloud-analyze"):
                request_id = str(uuid.uuid4())
                st.session_state["cloud-analysis-request-id"] = request_id
                st.session_state["cloud-analysis-result"] = None
                try:
                    preparation = nullcontext(
                        PreparedAudio.direct(audio_bytes, source_name, duration_seconds)
                    )
                    if capabilities and not capabilities.is_fake:
                        preparation = prepare_audio_for_cloud(
                            audio_bytes=audio_bytes,
                            file_name=source_name,
                            max_audio_size_bytes=capabilities.max_audio_size_bytes,
                            supported_audio_formats=capabilities.supported_audio_formats,
                            duration_seconds=duration_seconds,
                        )
                    status = st.status(
                        text["cloud_preparing"] if preparation_needed else text["cloud_analyzing"],
                        expanded=True,
                    )
                    with preparation as prepared_audio:
                        if prepared_audio.was_transcoded:
                            status.update(label=text["cloud_prepared"], state="running")
                        else:
                            status.update(label=text["cloud_uploading"], state="running")
                        job = client.create_analysis_job(
                            prepared_audio=prepared_audio,
                            request_id=request_id,
                            source_audio_hash=current_audio_hash,
                            reference_lyrics=(
                                matching_analysis.reference_lyrics if matching_analysis else ""
                            ),
                        )
                        _remember_cloud_job(
                            job,
                            audio_hash=current_audio_hash,
                            request_id=request_id,
                        )
                        if job.status in {"pending", "running"}:
                            status.update(label=text["cloud_running"], state="running")
                            job = client.poll_job(job.id)
                        _accept_cloud_job_result(
                            job,
                            audio_hash=current_audio_hash,
                            request_id=request_id,
                        )
                        if job.status == "failed":
                            _render_safe_cloud_error(job.error_type or "JOB_FAILED", text)
                        elif job.status in {"pending", "running"}:
                            status.update(label=text["cloud_still_running"], state="running")
                        else:
                            status.update(state="complete")
                    st.rerun()
                except AudioPreparationError as error:
                    st.error(text["cloud_preparation_failed"])
                    with st.expander(text["cloud_error_details"], expanded=False):
                        st.caption(f"{text['cloud_error_code']}: {error.code}")
                except CloudGatewayError as error:
                    active_job = st.session_state.get("cloud-active-analysis-job")
                    if active_job and active_job.get("status") in {"pending", "running"}:
                        st.warning(text["cloud_status_unavailable"])
                        with st.expander(text["cloud_error_details"], expanded=False):
                            st.caption(f"{text['cloud_error_code']}: {error.code}")
                    else:
                        _render_safe_cloud_error(error.code, text)
        stored_result = st.session_state.get("cloud-analysis-result")
        if stored_result:
            deep_result = DeepAnalysisResult.model_validate(stored_result)
            _render_cloud_result(deep_result, text)
            active_job = st.session_state.get("cloud-active-analysis-job") or {}
            analysis_job_id = active_job.get("job_id") or st.session_state.get(
                "cloud-analysis-job-id"
            )
            if analysis_job_id:
                _render_cloud_lyric_generation(
                    client,
                    analysis_job_id=analysis_job_id,
                    reference_lyrics=(
                        matching_analysis.reference_lyrics if matching_analysis else ""
                    ),
                    capabilities=capabilities,
                    text=text,
                )


def _render_audio_result(
    result: UploadedAudioAnalysis,
    result_index: int,
    text: dict[str, str],
) -> None:
    _render_dna(result.dna)
    st.subheader(text["audio_suno_prompt"])
    st.code(result.suno_prompt, language=None, wrap_lines=True)
    _render_prompt_quality_analysis(result.suno_prompt, text)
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
    if result.lyric_versions:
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
    else:
        st.info(text["lyrics_unavailable"])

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


def _render_next_step(uploaded_files: list[object], text: dict[str, str]) -> None:
    generation_data = st.session_state.get("cloud-lyric-generation") or {}
    if generation_data.get("status") == "completed":
        message = text["next_lyrics_done"]
    elif st.session_state.get("cloud-analysis-result"):
        message = text["next_ai_done"]
    elif st.session_state.audio_analyses:
        message = text["next_local_done"]
    elif uploaded_files or st.session_state.get("player_audio"):
        message = text["next_uploaded"]
    else:
        message = text["next_no_song"]
    st.info(message)


def _render_upload_analysis(text: dict[str, str]) -> None:
    st.header(text["upload_section"])
    st.info(text["upload_intro"])
    uploaded_files = st.file_uploader(
        text["upload_audio"],
        type=["mp3", "wav", "m4a", "flac", "ogg"],
        accept_multiple_files=True,
        help=text["upload_help"],
    )
    with st.expander(text["accurate_lyrics_option"], expanded=False):
        st.caption(text["accurate_lyrics_note"])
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
        st.caption(text["model_note"])
    if len(uploaded_files) > MAX_BATCH_FILES:
        st.error(text["upload_too_many"])
    for uploaded_file in uploaded_files[:MAX_BATCH_FILES]:
        info = inspect_audio_file(uploaded_file.name, uploaded_file.size)
        st.caption(
            f"{text['file_info']}: {info.file_name} · "
            f"{info.extension.upper()} · {info.size_megabytes:.1f} MB"
        )
        st.audio(uploaded_file)

    _render_next_step(uploaded_files, text)
    st.header(text["analysis_section"])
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
    st.caption(text["analysis_help"])

    _render_cloud_analysis(uploaded_files[:1], text)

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


def _clear_original_results(*, clear_optimizations: bool = True) -> None:
    """Remove generated content that belongs to a previous original-music configuration."""
    st.session_state.ai_original_results = []
    st.session_state.ai_original_songs = []
    st.session_state.ai_original_context = None
    if clear_optimizations:
        st.session_state["original-prompt-optimizations"] = {}


def _online_provider_config(provider: str) -> AIProviderConfig | None:
    """Build runtime-only online configuration; local mode never creates a client."""
    if provider == ALIYUN_BAILIAN_PROVIDER:
        api_key = str(st.session_state["bailian-api-key"])
        model = str(st.session_state["bailian-model"])
        base_url = resolve_bailian_base_url()
    elif provider == OPENAI_PROVIDER:
        api_key = str(st.session_state["openai-api-key"])
        model = str(st.session_state["openai-model"])
        base_url = None
    else:
        return None
    if not api_key.strip():
        return None
    return AIProviderConfig(provider=provider, api_key=api_key, base_url=base_url, model=model)


def _provider_label(provider: str, text: dict[str, str]) -> str:
    return {
        LOCAL_PROVIDER: text["provider_local"],
        ALIYUN_BAILIAN_PROVIDER: text["provider_bailian"],
        OPENAI_PROVIDER: text["provider_openai"],
    }[provider]


def _sync_ai_selection(canonical_key: str, widget_key: str) -> None:
    """Keep translated widgets synchronized with their language-neutral value."""
    st.session_state[canonical_key] = st.session_state[widget_key]
    _clear_original_results(clear_optimizations=False)


def _sync_runtime_secret(canonical_key: str, widget_key: str) -> None:
    """Keep a credential in runtime Session State without persisting it elsewhere."""
    st.session_state[canonical_key] = st.session_state[widget_key]


def _render_ai_settings(text: dict[str, str]) -> tuple[str, AIProviderConfig | None]:
    with st.expander(text["ai_settings"], expanded=True):
        language = "zh" if text is TEXT["zh"] else "en"
        provider_widget_key = f"ai-provider-{language}"
        st.session_state[provider_widget_key] = st.session_state["ai-provider"]
        provider = st.selectbox(
            text["ai_provider"],
            [LOCAL_PROVIDER, ALIYUN_BAILIAN_PROVIDER, OPENAI_PROVIDER],
            format_func=lambda value: _provider_label(value, text),
            key=provider_widget_key,
            on_change=_sync_ai_selection,
            args=("ai-provider", provider_widget_key),
        )
        if provider == LOCAL_PROVIDER:
            st.caption(text["local_fallback"])
            return provider, None
        st.caption(text["online_text_note"])
        if provider == ALIYUN_BAILIAN_PROVIDER:
            key_widget_key = f"bailian-api-key-{language}"
            st.session_state[key_widget_key] = st.session_state["bailian-api-key"]
            st.text_input(
                text["bailian_api_key"],
                type="password",
                key=key_widget_key,
                help=text["api_key_help"],
                on_change=_sync_runtime_secret,
                args=("bailian-api-key", key_widget_key),
            )
            qwen_profiles = [
                profile
                for profile in list_model_profiles(ALIYUN_BAILIAN_PROVIDER)
                if profile.model == "qwen3.7-plus"
            ]
            model_widget_key = f"bailian-model-{language}"
            st.session_state[model_widget_key] = st.session_state["bailian-model"]
            st.selectbox(
                text["qwen_model"],
                [profile.model for profile in qwen_profiles],
                format_func=lambda model: next(
                    profile.display_name for profile in qwen_profiles if profile.model == model
                ),
                key=model_widget_key,
                on_change=_sync_ai_selection,
                args=("bailian-model", model_widget_key),
            )
            st.caption(text["bailian_quota_note"])
        else:
            key_widget_key = f"openai-api-key-{language}"
            st.session_state[key_widget_key] = st.session_state["openai-api-key"]
            st.text_input(
                text["openai_api_key"],
                type="password",
                key=key_widget_key,
                help=text["api_key_help"],
                on_change=_sync_runtime_secret,
                args=("openai-api-key", key_widget_key),
            )
            openai_profiles = list_model_profiles(OPENAI_PROVIDER)
            model_widget_key = f"openai-model-{language}"
            st.session_state[model_widget_key] = st.session_state["openai-model"]
            st.selectbox(
                text["openai_model"],
                [profile.model for profile in openai_profiles],
                format_func=lambda model: next(
                    profile.display_name for profile in openai_profiles if profile.model == model
                ),
                key=model_widget_key,
                on_change=_sync_ai_selection,
                args=("openai-model", model_widget_key),
            )
        return provider, _online_provider_config(provider)


def _model_display_name(provider: str, model: str) -> str:
    profiles = list_model_profiles(provider)  # type: ignore[arg-type]
    return next(
        (profile.display_name for profile in profiles if profile.model == model),
        model,
    )


def _render_original_prompt_optimization(
    *,
    result_index: int,
    result: AIOriginalResult,
    song: SongReference,
    context: AnalysisContext,
    provider: str,
    provider_config: AIProviderConfig | None,
    text: dict[str, str],
) -> None:
    """Render one original-song optimization without replacing its source Prompt."""
    optimizations: dict[int, dict[str, object]] = st.session_state["original-prompt-optimizations"]
    stored = optimizations.get(result_index)
    if stored and stored.get("source_prompt") != result.suno_prompt:
        optimizations.pop(result_index, None)
        stored = None

    unavailable_message = ""
    if provider == LOCAL_PROVIDER:
        unavailable_message = text["optimize_requires_online"]
    elif provider_config is None:
        unavailable_message = text["optimize_requires_key"]

    clicked = st.button(
        text["optimize_prompt"],
        key=f"optimize-original-prompt-{result_index}",
        disabled=bool(unavailable_message),
    )
    if unavailable_message:
        st.caption(unavailable_message)

    if clicked and provider_config is not None:
        try:
            optimization = optimize_prompt(
                provider_config,
                PromptOptimizationContext(
                    source_type="original_music",
                    original_prompt=result.suno_prompt,
                    quality_analysis=analyze_prompt_quality(result.suno_prompt),
                    reference_style=song.style,
                    theme=context.theme,
                    target_age=context.target_age,
                    usage=context.usage,
                    song_name=song.name,
                ),
            )
            optimizations[result_index] = {
                "source_prompt": result.suno_prompt,
                "result": optimization,
                "provider": provider_config.provider,
                "model": provider_config.model,
            }
            st.rerun()
        except Exception:
            message_key = "optimization_failed_previous" if stored else "optimization_failed"
            st.error(text[message_key])

    stored = optimizations.get(result_index)
    if not stored or stored.get("source_prompt") != result.suno_prompt:
        return
    optimization = stored.get("result")
    if not isinstance(optimization, PromptOptimizationResult):
        return
    stored_provider = str(stored.get("provider", ""))
    stored_model = str(stored.get("model", ""))
    st.caption(
        text["optimized_by"].format(
            model=_model_display_name(stored_provider, stored_model),
        )
    )
    st.subheader(text["optimized_prompt"])
    st.code(optimization.optimized_prompt_en, language=None, wrap_lines=True)
    st.subheader(text["optimization_explanation"])
    st.write(optimization.explanation_zh)
    st.subheader(text["optimization_changes"])
    for change in optimization.changes:
        st.markdown(f"- {change}")


def _current_template_payload() -> OriginalMusicTemplatePayload:
    """Read only reusable original-music settings from stable widget state."""
    song_count = int(st.session_state["original-song-count"])
    return OriginalMusicTemplatePayload(
        version=1,
        song_count=song_count,
        reference_styles=tuple(
            str(st.session_state.get(f"song-style-{index}", "")) for index in range(song_count)
        ),
        target_age=str(st.session_state["original-target-age"]),
        usage=str(st.session_state["original-usage"]),
        theme=str(st.session_state["original-theme"]),
    )


def _apply_original_template(template: MusicTemplate) -> None:
    """Apply reusable settings while clearing names, stale styles and generated results."""
    payload = template.payload
    st.session_state["original-song-count"] = payload.song_count
    st.session_state["original-target-age"] = payload.target_age
    st.session_state["original-usage"] = payload.usage
    st.session_state["original-theme"] = payload.theme
    for index in range(5):
        st.session_state[f"song-name-{index}"] = ""
        st.session_state[f"song-style-{index}"] = (
            payload.reference_styles[index] if index < payload.song_count else ""
        )
    st.session_state["active-template-id"] = template.id
    st.session_state["active-template-name"] = template.name
    st.session_state["template-name"] = template.name
    st.session_state["template-delete-confirm-id"] = 0
    _clear_original_results()


def _set_template_notice(message: str) -> None:
    st.session_state["template-notice"] = message


def _remember_template_selection(picker_key: str, names_by_id: dict[int, str]) -> None:
    selected_id = int(st.session_state[picker_key])
    st.session_state["template-selection-id"] = selected_id
    st.session_state["template-name"] = names_by_id.get(selected_id, "")
    st.session_state["template-delete-confirm-id"] = 0


def _render_original_templates(text: dict[str, str]) -> None:
    """Render the compact original-music template picker and management controls."""
    templates = list_templates()
    templates_by_id = {template.id: template for template in templates}
    pending_selection = st.session_state.pop("pending-template-selection-id", None)
    if pending_selection is not None:
        st.session_state["template-selection-id"] = pending_selection
        st.session_state.pop("template-picker-zh", None)
        st.session_state.pop("template-picker-en", None)
    pending_name = st.session_state.pop("pending-template-name", None)
    if pending_name is not None:
        st.session_state["template-name"] = pending_name
    if st.session_state["template-selection-id"] not in {0, *templates_by_id}:
        st.session_state["template-selection-id"] = 0
    if st.session_state["active-template-id"] not in templates_by_id:
        st.session_state["active-template-id"] = 0
        st.session_state["active-template-name"] = ""

    st.subheader(text["templates"])
    if not templates:
        st.caption(text["template_empty"])

    picker_column, apply_column = st.columns([3, 1])
    template_ids = [0, *templates_by_id]
    picker_key = "template-picker-zh" if text is TEXT["zh"] else "template-picker-en"
    with picker_column:
        selected_id = st.selectbox(
            text["template_select"],
            options=template_ids,
            format_func=lambda template_id: (
                templates_by_id[template_id].name
                if template_id in templates_by_id
                else text["template_none_option"]
            ),
            index=template_ids.index(st.session_state["template-selection-id"]),
            key=picker_key,
            on_change=_remember_template_selection,
            args=(picker_key, {item.id: item.name for item in templates}),
        )
    with apply_column:
        st.write("")
        if st.button(
            text["template_apply"],
            disabled=selected_id == 0,
            use_container_width=True,
        ):
            selected_template = templates_by_id.get(selected_id)
            if selected_template:
                _apply_original_template(selected_template)
                _set_template_notice(text["template_applied"].format(name=selected_template.name))
                st.rerun()
            else:
                st.error(text["template_not_found"])

    if st.session_state["active-template-name"]:
        st.caption(f"{text['template_current']}: {st.session_state['active-template-name']}")
    notice = st.session_state.pop("template-notice", "")
    if notice:
        st.success(notice)

    with st.expander(text["template_manage"], expanded=False):
        template_name = st.text_input(
            text["template_name"],
            placeholder=text["template_name_placeholder"],
            key="template-name",
        )
        create_column, update_column, delete_column = st.columns(3)
        with create_column:
            if st.button(text["template_create"], use_container_width=True):
                try:
                    created = create_template(template_name, _current_template_payload())
                    st.session_state["pending-template-selection-id"] = created.id
                    st.session_state["active-template-id"] = created.id
                    st.session_state["active-template-name"] = created.name
                    _set_template_notice(text["template_created"].format(name=created.name))
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        with update_column:
            if st.button(
                text["template_update"],
                disabled=selected_id == 0,
                use_container_width=True,
            ):
                try:
                    selected_template = templates_by_id.get(selected_id)
                    if not selected_template:
                        raise ValueError(text["template_not_found"])
                    updated = update_template(
                        selected_id,
                        template_name or selected_template.name,
                        _current_template_payload(),
                    )
                    if not updated:
                        raise ValueError(text["template_not_found"])
                    st.session_state["active-template-id"] = updated.id
                    st.session_state["active-template-name"] = updated.name
                    st.session_state["pending-template-name"] = updated.name
                    _clear_original_results()
                    _set_template_notice(text["template_updated"].format(name=updated.name))
                    st.rerun()
                except ValueError as error:
                    st.error(str(error))
        with delete_column:
            if st.button(
                text["template_delete"],
                disabled=selected_id == 0,
                use_container_width=True,
            ):
                st.session_state["template-delete-confirm-id"] = selected_id
                st.rerun()

        confirm_id = int(st.session_state["template-delete-confirm-id"])
        template_to_delete = templates_by_id.get(confirm_id)
        if template_to_delete:
            st.warning(text["template_delete_confirm"].format(name=template_to_delete.name))
            confirm_column, cancel_column = st.columns(2)
            with confirm_column:
                if st.button(text["template_confirm"], type="primary"):
                    deleted = delete_template(confirm_id)
                    if deleted:
                        if st.session_state["active-template-id"] == confirm_id:
                            st.session_state["active-template-id"] = 0
                            st.session_state["active-template-name"] = ""
                        st.session_state["pending-template-selection-id"] = 0
                        st.session_state["pending-template-name"] = ""
                        st.session_state["template-delete-confirm-id"] = 0
                        _set_template_notice(
                            text["template_deleted"].format(name=template_to_delete.name)
                        )
                        st.rerun()
                    else:
                        st.error(text["template_not_found"])
            with cancel_column:
                if st.button(text["template_cancel"]):
                    st.session_state["template-delete-confirm-id"] = 0
                    st.rerun()


def _render_original_music(text: dict[str, str]) -> None:
    st.info(text["original_intro"])
    _render_original_templates(text)
    provider, provider_config = _render_ai_settings(text)
    song_count = int(
        st.number_input(
            text["song_count"],
            min_value=1,
            max_value=5,
            key="original-song-count",
        )
    )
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
        target_age = st.selectbox(
            text["target_age"],
            ["18–24", "25–34", "35–44", "45+"],
            key="original-target-age",
        )
    with usage_column:
        usage = st.selectbox(
            text["usage"],
            ["个人创作 Personal", "短视频 Short video", "现场表演 Live", "商业项目 Commercial"],
            key="original-usage",
        )
    theme = st.text_area(
        text["theme"],
        placeholder=text["theme_placeholder"],
        key="original-theme",
    )
    submitted = st.button(
        text["generate_original"],
        type="primary",
        use_container_width=True,
    )

    if submitted:
        if any(not song.name.strip() for song in songs):
            st.error(text["missing_name"])
        elif provider != LOCAL_PROVIDER and provider_config is None:
            st.error(text["missing_api_key"])
        else:
            context = AnalysisContext(target_age=target_age, usage=usage, theme=theme)
            st.session_state["original-prompt-optimizations"] = {}
            generated_results: list[AIOriginalResult] = []
            for song in songs:
                try:
                    with st.spinner(f"{song.name}: AI thinking…"):
                        generated_results.append(
                            generate_original_with_ai(provider_config, song, context)
                            if provider_config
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
                _render_prompt_quality_analysis(result.suno_prompt, text)
                _render_original_prompt_optimization(
                    result_index=index - 1,
                    result=result,
                    song=song,
                    context=saved_context,
                    provider=provider,
                    provider_config=provider_config,
                    text=text,
                )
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
                                    provider_config,
                                    song,
                                    saved_context,
                                    previous_lyrics=result.lyrics,
                                )
                                if provider_config
                                else _build_local_original(
                                    song,
                                    saved_context,
                                    previous_lyrics=result.lyrics,
                                )
                            )
                        updated_results = list(results)
                        updated_results[index - 1] = replacement
                        st.session_state.ai_original_results = updated_results
                        optimizations = st.session_state["original-prompt-optimizations"]
                        optimizations.pop(index - 1, None)
                        st.rerun()
                    except Exception as error:
                        st.error(f"{text['ai_error']}: {error}")


def _render_analysis(text: dict[str, str]) -> None:
    st.title(text["analyze"])
    with st.expander(text["start_here"], expanded=False):
        st.markdown(text["start_steps"])
    work_mode_key = "work-mode-zh" if st.session_state.language == "中文" else "work-mode-en"
    st.session_state[work_mode_key] = st.session_state["work-mode"]
    work_mode = st.radio(
        text["work_mode"],
        options=["upload", "manual"],
        format_func=lambda mode: text[f"{mode}_mode"],
        horizontal=True,
        index=0 if st.session_state["work-mode"] == "upload" else 1,
        key=work_mode_key,
        on_change=_sync_work_mode,
        args=(work_mode_key,),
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
        key="language",
    )
    text = TEXT["zh" if selected_language == "中文" else "en"]
    database_path = initialize_database()
    _render_sidebar(text)
    _render_live_job_progress(text)
    if st.session_state.page == "analyze":
        _render_analysis(text)
    else:
        _render_dashboard(text, database_path)
