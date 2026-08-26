"""Deterministic, evidence-bound professional Suno prompt compiler."""

# Python 3.9 compatibility requires Optional instead of PEP 604 union syntax.
# ruff: noqa: UP045

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, fields
from typing import TYPE_CHECKING, Optional

from cloud_gateway.schemas import InferredValue, InstrumentObservation, SongSection

if TYPE_CHECKING:
    from cloud_gateway.resolver import ResolvedMusicDNA

MAX_PROMPT_CHARACTERS = 1800
CHINESE_REFERENCE_NOTE = "中文参考仅供理解，无需复制到 Suno。"


@dataclass(frozen=True)
class InstructionPair:
    en: str
    zh: str


@dataclass(frozen=True)
class PromptInstructionPlan:
    identity: tuple[InstructionPair, ...] = ()
    vocal_direction: tuple[InstructionPair, ...] = ()
    instrument_roles: tuple[InstructionPair, ...] = ()
    arrangement_arc: tuple[InstructionPair, ...] = ()
    melodic_behavior: tuple[InstructionPair, ...] = ()
    dynamics: tuple[InstructionPair, ...] = ()
    production: tuple[InstructionPair, ...] = ()
    constraints: tuple[InstructionPair, ...] = ()


@dataclass(frozen=True)
class ProfessionalPromptResult:
    prompt_en: str
    reference_zh: str
    included_dimensions: tuple[str, ...]


_ZH_EXACT = {
    "C-Pop": "中文流行",
    "Mandopop": "华语流行",
    "Dance Pop": "舞曲流行",
    "EDM": "EDM 电子舞曲",
    "Indie Pop": "独立流行",
    "Energetic": "充满能量",
    "Uplifting": "振奋昂扬",
    "Celebratory": "热烈庆祝感",
    "Optimistic": "乐观明亮",
    "Female": "女声",
    "Male": "男声",
    "Mid-to-High": "中高音区",
    "Bright, Clear, Polished": "明亮、清晰且精致",
    "Confident, Rhythmic, Melodic": "自信、节奏明确且旋律性强",
    "Crisp and clear enunciation": "咬字利落清晰",
    "Minimal, controlled": "较少气声，控制稳定",
    "Dynamic, increasing towards chorus": "强弱有变化，并向副歌逐步提升",
    "Significant layering in choruses": "副歌中有明显的人声层次叠加",
    "Present as harmonies and ad-libs": "以和声与即兴衬句形式出现",
    "Stepwise motion with occasional leaps for emphasis": "旋律以级进为主，偶尔用跳进强调重点",
    "Driving four-on-the-floor dance beat with syncopated synth bass": (
        "四拍落地的推进型舞曲节拍，配合切分合成器低音"
    ),
    "High-fidelity digital production with heavy compression, side-chain pumping, "
    "and bright EQ": "高保真数字化制作，压缩感较强，带明显侧链呼吸感与明亮均衡",
    "Polished, modern, club-ready, spacious": "精致现代、适合舞场，并具有开阔空间感",
    "Catchy, repetitive synthesizer melody combined with the anthemic vocal chorus line": (
        "易记且重复的合成器旋律，与鲜明的副歌人声句结合"
    ),
    "Synth arpeggios and drum build-up": "合成器琶音与鼓组逐步铺开",
    "Bass and drums lock in, synth pads recede slightly": (
        "低音与鼓组稳固咬合，合成器铺底稍微收起"
    ),
    "Snare rolls, rising synth pitch": "小军鼓滚奏与上行合成器音高推动蓄力",
    "Full arrangement, lead synth returns": "全编制铺开，主奏合成器回归",
    "Vocals drop out, focus on synth lead and rhythm": ("人声退出，重心转向主奏合成器与节奏"),
    "Stripped back drums, atmospheric pads": "收起鼓组，保留氛围型铺底音色",
    "All elements return with added intensity": "所有声部回归并增强力度",
    "Elements dropping out": "各声部逐步退出",
    "Ad-libs and vocal samples": "即兴衬句与人声采样",
    "Lead vocal narrative": "主唱叙事",
    "Building tension": "推动紧张感上升",
    "Main hook delivery": "呈现主要 Hook",
    "Emotional climax/Variation": "承担情感高点与变化",
    "Final statement of hook": "完成 Hook 的最终强调",
    "Final ad-libs": "以最后的即兴衬句收尾",
    "subtle regional Chinese folk color": "轻微的中国地域民俗音乐色彩",
    "communal festive character": "共同体式的节庆氛围",
    "laid-back": "松弛的律动",
    "nostalgic": "怀旧",
    "intimate": "亲密内敛",
    "relaxed": "放松",
    "warm": "温暖",
    "late-night": "深夜感",
    "restrained": "克制",
    "male-presenting": "男声呈现",
    "electric guitar": "电吉他",
    "bass": "低音乐器",
    "restrained drums": "克制的鼓组",
    "electric piano": "电钢琴",
    "test progression": "渐进的测试编配",
    "repeated vocal title hook": "重复的标题人声 Hook",
    "controlled chorus lift": "受控的副歌能量提升",
    "slightly vintage": "略带复古质感",
    "moderate room ambience": "适度的房间空间感",
    "High energy with controlled build-ups and drops; consistent loudness typical of modern "
    "pop production": ("高能量中保持受控的蓄力与释放，整体响度具有现代流行制作的一致性"),
}

_ZH_TERMS = {
    "Synthesizer Lead": "主奏合成器",
    "Drum Machine": "鼓机",
    "Synth Bass": "合成器低音",
    "Vocal Chops/Samples": "人声切片/采样",
    "Synthesizers": "合成器",
    "Electronic Bass": "电子低音",
    "Vocal Samples": "人声采样",
    "melody carrier and hook definition": "承担主旋律并塑造 Hook",
    "rhythmic foundation": "构成节奏基础",
    "low-end groove and harmonic support": "支撑低频律动与和声",
    "textural and rhythmic embellishment": "增添音色质感和节奏点缀",
    "electronic": "电子音色",
    "acoustic": "原声音色",
    "hybrid": "混合音色",
    "core": "核心",
    "supporting": "辅助",
    "background": "背景",
}


def _items(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if value in (None, ""):
        return []
    return [str(value).strip()]


def _reliable(item: InferredValue) -> bool:
    if item.status == "unknown" or item.value in (None, "", []):
        return False
    if item.confidence == "low":
        return False
    if item.status == "probable" and item.confidence not in {"medium", "high"}:
        return False
    return True


def _join_en(values: Iterable[str]) -> str:
    unique = list(dict.fromkeys(value.strip() for value in values if value.strip()))
    if len(unique) < 2:
        return "" if not unique else unique[0]
    return ", ".join(unique[:-1]) + f" and {unique[-1]}"


def _translate(value: str) -> str:
    if value in _ZH_EXACT:
        return _ZH_EXACT[value]
    translated = value
    for source, target in sorted(_ZH_TERMS.items(), key=lambda item: len(item[0]), reverse=True):
        translated = re.sub(re.escape(source), target, translated, flags=re.IGNORECASE)
    return translated


def _join_zh(values: Iterable[str]) -> str:
    return "、".join(dict.fromkeys(_translate(value.strip()) for value in values if value.strip()))


def _qualified_values(item: InferredValue, *, limit: Optional[int] = None) -> tuple[str, str]:
    values = _items(item.value)
    if limit is not None:
        values = values[:limit]
    en, zh = _join_en(values), _join_zh(values)
    if item.status == "probable":
        return f"with hints of {en}", f"带有{zh}倾向"
    return en, zh


def _identity(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    dna = resolved.music_dna
    clauses: list[InstructionPair] = []
    genre = _qualified_values(dna.genre, limit=3) if _reliable(dna.genre) else ("", "")
    cultural = (
        _qualified_values(dna.cultural_regional_influence, limit=2)
        if _reliable(dna.cultural_regional_influence)
        else ("", "")
    )
    mood_values = _items(dna.mood.value)[:3] if _reliable(dna.mood) else []
    identity_en = ""
    identity_zh = ""
    if genre[0]:
        identity_en = (
            f"Create a track {genre[0]}"
            if genre[0].startswith("with hints")
            else f"Create a {genre[0]} track"
        )
        identity_zh = f"创作一首{genre[1]}的作品"
    if cultural[0]:
        identity_en += f", {cultural[0]}"
        identity_zh += f"，融合{cultural[1]}"
    if resolved.tempo.relationship != "conflict" and resolved.tempo.resolved_bpm is not None:
        identity_en += f", at approximately {resolved.tempo.resolved_bpm:g} BPM"
        identity_zh += f"，速度约为 {resolved.tempo.resolved_bpm:g} BPM"
    if identity_en:
        clauses.append(InstructionPair(f"{identity_en}.", f"{identity_zh}。"))
    if _reliable(dna.groove):
        groove = _qualified_values(dna.groove)
        groove_en = groove[0][:1].lower() + groove[0][1:]
        clauses.append(
            InstructionPair(
                f"Use {groove_en} as the rhythmic foundation.",
                f"节奏律动采用{groove[1]}。",
            )
        )
    if mood_values:
        clauses.append(
            InstructionPair(
                f"Center the emotional tone on {_join_en(mood_values)}.",
                f"核心情绪以{_join_zh(mood_values)}为主。",
            )
        )
    if _reliable(dna.atmosphere):
        atmosphere = _qualified_values(dna.atmosphere, limit=3)
        clauses.append(
            InstructionPair(
                f"Shape the overall atmosphere as {atmosphere[0]}.",
                f"整体声场与氛围应呈现为{atmosphere[1]}。",
            )
        )
    return tuple(clauses)


def _vocal(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    dna = resolved.music_dna
    details = dna.vocal_details
    if details is None or details.vocal_present == "unknown":
        if not _reliable(dna.vocal):
            return ()
        en, zh = _qualified_values(dna.vocal)
        return (InstructionPair(f"Use {en}.", f"人声方向采用{zh}。"),)
    named = []
    for item in (details.gender_presentation, details.vocal_register, details.timbre):
        if _reliable(item):
            named.extend(_items(item.value))
    clauses: list[InstructionPair] = []
    if named:
        clauses.append(
            InstructionPair(
                f"Use a {_join_en(named)} lead vocal.",
                f"主唱采用{_join_zh(named)}的人声。",
            )
        )
    behaviors = []
    for item in (details.delivery, details.articulation, details.breathiness, details.intensity):
        if _reliable(item):
            behaviors.extend(_items(item.value))
    if behaviors:
        clauses.append(
            InstructionPair(
                f"Keep the delivery {_join_en(behaviors[:5])}.",
                f"演唱应{_join_zh(behaviors[:5])}。",
            )
        )
    layers = []
    for item in (details.layering, details.backing_vocal):
        if _reliable(item):
            layers.extend(_items(item.value))
    if layers:
        section = (
            " mainly around the chorus hook"
            if any("chorus" in value.lower() for value in layers)
            else ""
        )
        clauses.append(
            InstructionPair(
                f"Use {_join_en(layers)}{section}.",
                f"人声层次采用{_join_zh(layers)}"
                + ("，主要集中在副歌 Hook 附近。" if section else "。"),
            )
        )
    return tuple(clauses)


def _instrument_is_reliable(item: InstrumentObservation) -> bool:
    return item.status != "unknown" and item.confidence != "low" and bool(item.name.strip())


def _instruments(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    dna = resolved.music_dna
    details = [item for item in dna.instrument_details if _instrument_is_reliable(item)]
    if details:
        en_roles = []
        zh_roles = []
        for item in details[:5]:
            caution = "likely " if item.status == "probable" else ""
            en_roles.append(f"use {caution}{item.name} for {item.role}")
            zh_roles.append(f"{_translate(item.name)}用于{_translate(item.role)}")
        return (
            InstructionPair(
                "Assign clear instrumental roles: " + "; ".join(en_roles) + ".",
                "乐器职责明确：" + "；".join(zh_roles) + "。",
            ),
        )
    if _reliable(dna.instrumentation):
        en, zh = _qualified_values(dna.instrumentation, limit=5)
        return (
            InstructionPair(
                f"Build the instrumental palette around {en}, assigning each sound a clear role.",
                f"以{zh}构成主要乐器音色，并让每个声部承担清晰职责。",
            ),
        )
    return ()


def _section_is_reliable(section: SongSection) -> bool:
    return section.confidence != "low" and bool(
        section.energy or section.instrumentation_change or section.vocal_role
    )


def _arrangement(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    clauses: list[InstructionPair] = []
    overall = resolved.music_dna.arrangement
    sections = [section for section in resolved.music_dna.sections if _section_is_reliable(section)]
    if _reliable(overall) and (not sections or "->" not in str(overall.value)):
        en, zh = _qualified_values(overall)
        clauses.append(
            InstructionPair(
                f"Shape the overall arrangement with {en}.",
                f"整体编曲按{zh}的方向发展。",
            )
        )
    if not sections:
        return tuple(clauses)
    selected: list[SongSection] = []
    for section in sections:
        kind = section.section_type.lower()
        family = next(
            (
                name
                for name in ("intro", "verse", "pre-chorus", "chorus", "drop", "bridge", "outro")
                if name in kind
            ),
            kind,
        )
        if (
            not any(
                family
                == next(
                    (
                        name
                        for name in (
                            "intro",
                            "verse",
                            "pre-chorus",
                            "chorus",
                            "drop",
                            "bridge",
                            "outro",
                        )
                        if name in old.section_type.lower()
                    ),
                    old.section_type.lower(),
                )
                for old in selected
            )
            or "final" in kind
        ):
            selected.append(section)
    if len(selected) > 6:

        def major_section(section: SongSection) -> bool:
            kind = section.section_type.lower()
            return any(
                (
                    "intro" in kind,
                    "verse" in kind and "pre" not in kind,
                    "chorus" in kind and "pre" not in kind and "final" not in kind,
                    "bridge" in kind,
                    "final chorus" in kind,
                    "outro" in kind,
                )
            )

        selected = [section for section in selected if major_section(section)][:6]
    for section in selected:
        kind = section.section_type.lower()
        if "intro" in kind:
            verb, zh_verb = "Open", "开场使用"
        elif "final" in kind:
            verb, zh_verb = "Return for", "最后回归"
        elif "chorus" in kind:
            verb, zh_verb = "Expand into", "进入"
        elif "verse" in kind:
            verb, zh_verb = "Move into", "随后进入"
        elif "bridge" in kind:
            verb, zh_verb = "Pull back for", "在对比段转入"
        elif "outro" in kind:
            verb, zh_verb = "Finish with", "最后以"
        else:
            verb, zh_verb = "Shift into", "转入"
        change = section.instrumentation_change or section.energy or "a distinct textural change"
        vocal = (
            f"; vocal role: {section.vocal_role}"
            if section.vocal_role and section.vocal_role.lower() != "none"
            else ""
        )
        en_sentence = (
            f"Finish the {section.section_type} with {change}{vocal}."
            if "outro" in kind
            else f"{verb} the {section.section_type} with {change}{vocal}."
        )
        zh_sentence = f"{zh_verb}{section.section_type}，编配变化为{_translate(change)}" + (
            f"，人声作用为{_translate(section.vocal_role or '')}。" if vocal else "。"
        )
        clauses.append(
            InstructionPair(
                en_sentence,
                zh_sentence,
            )
        )
    return tuple(clauses)


def _melody(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    dna = resolved.music_dna
    parts = []
    if dna.vocal_details and _reliable(dna.vocal_details.melodic_behavior):
        parts.extend(_items(dna.vocal_details.melodic_behavior.value))
    if _reliable(dna.hook):
        parts.extend(_items(dna.hook.value))
    if not parts:
        return ()
    return (
        InstructionPair(
            f"Shape the melodic behavior around {_join_en(parts[:3])}.",
            f"旋律行为围绕{_join_zh(parts[:3])}展开。",
        ),
    )


def _dynamics(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    item = resolved.music_dna.dynamics
    if not _reliable(item):
        return ()
    en, zh = _qualified_values(item)
    return (
        InstructionPair(
            f"Shape the dynamic build and release around {en}.",
            f"动态起伏与能量收放按{zh}的方向控制。",
        ),
    )


def _production(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    item = resolved.music_dna.production
    if not _reliable(item):
        return ()
    en, zh = _qualified_values(item, limit=4)
    return (
        InstructionPair(
            f"Use {en} as the overall production direction.",
            f"制作上采用{zh}的整体声音方向。",
        ),
    )


def _constraints(resolved: ResolvedMusicDNA) -> tuple[InstructionPair, ...]:
    dna = resolved.music_dna
    facts = " ".join(
        _items(dna.dynamics.value)
        + (_items(dna.vocal_details.vocal_register.value) if dna.vocal_details else [])
        + (_items(dna.vocal_details.intensity.value) if dna.vocal_details else [])
    ).lower()
    constraints = []
    if any(
        term in facts for term in ("no strong climax", "no dramatic climax", "controlled climax")
    ):
        constraints.append(
            InstructionPair(
                "Avoid an oversized anthem-like climax.",
                "避免将高潮处理成过度庞大的大合唱式爆发。",
            )
        )
    if "similar register" in facts or "controlled register" in facts:
        constraints.append(
            InstructionPair(
                "Keep the lead vocal in a controlled register and let instrumental layering "
                "create the lift.",
                "保持主唱演唱音区稳定，主要由乐器和声部层次叠加推动能量提升。",
            )
        )
    return tuple(constraints)


def build_instruction_plan(resolved: ResolvedMusicDNA) -> PromptInstructionPlan:
    return PromptInstructionPlan(
        identity=_identity(resolved),
        vocal_direction=_vocal(resolved),
        instrument_roles=_instruments(resolved),
        arrangement_arc=_arrangement(resolved),
        melodic_behavior=_melody(resolved),
        dynamics=_dynamics(resolved),
        production=_production(resolved),
        constraints=_constraints(resolved),
    )


def _select_with_limit(
    plan: PromptInstructionPlan,
) -> tuple[tuple[InstructionPair, ...], tuple[str, ...]]:
    selected: list[InstructionPair] = []
    dimensions: list[str] = []
    priority = (
        "identity",
        "vocal_direction",
        "instrument_roles",
        "arrangement_arc",
        "dynamics",
        "production",
        "constraints",
        "melodic_behavior",
    )
    valid_fields = {field.name for field in fields(plan)}
    for field_name in priority:
        if field_name not in valid_fields:
            continue
        clauses = getattr(plan, field_name)
        kept = False
        for clause in clauses:
            candidate = " ".join(item.en for item in selected + [clause])
            if len(candidate) > MAX_PROMPT_CHARACTERS:
                continue
            selected.append(clause)
            kept = True
        if kept:
            dimensions.append(field_name)
    return tuple(selected), tuple(dimensions)


def compile_professional_suno_prompt(
    resolved_music_dna: ResolvedMusicDNA,
) -> ProfessionalPromptResult:
    plan = build_instruction_plan(resolved_music_dna)
    selected, dimensions = _select_with_limit(plan)
    prompt_en = " ".join(item.en for item in selected)
    reference_zh = " ".join(item.zh for item in selected)
    return ProfessionalPromptResult(
        prompt_en=prompt_en,
        reference_zh=f"{reference_zh}\n\n{CHINESE_REFERENCE_NOTE}",
        included_dimensions=dimensions,
    )
