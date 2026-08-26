"""Local, explainable quality analysis for free-form Suno prompts."""

from __future__ import annotations

import re
from dataclasses import dataclass, fields
from typing import Protocol


@dataclass(frozen=True)
class RecognizedPromptInfo:
    """Evidence found in a prompt without requiring fixed field headings."""

    style: tuple[str, ...] = ()
    tempo: tuple[str, ...] = ()
    vocal: tuple[str, ...] = ()
    instrumentation: tuple[str, ...] = ()
    mood: tuple[str, ...] = ()
    arrangement: tuple[str, ...] = ()
    dynamics: tuple[str, ...] = ()
    production: tuple[str, ...] = ()

    def has_core_information(self) -> bool:
        """Return whether any central musical direction was recognized."""
        return any((self.style, self.tempo, self.vocal, self.instrumentation, self.mood))

    def is_empty(self) -> bool:
        return not any(getattr(self, field.name) for field in fields(self))


@dataclass(frozen=True)
class PromptQualityAnalysis:
    """Explain recognized evidence, improvements, and copy-safety risks."""

    recognized: RecognizedPromptInfo
    suggestions: tuple[str, ...]
    warnings: tuple[str, ...]


class PromptQualityAnalyzer(Protocol):
    """Stable interface for local rules and optional future AI enhancement."""

    def analyze(self, prompt: str) -> PromptQualityAnalysis:
        """Analyze a prompt without changing it or relying on external services."""


STYLE_PATTERNS = (
    r"\b(?:2000s\s+)?city\s+pop\b",
    r"\by2k\s+pop\b",
    r"\bj[-\s]?pop\b",
    r"\bk[-\s]?pop\b",
    r"\bsynth\s*pop\b",
    r"\bpop\s+rock\b",
    r"\br\s*&\s*b\b",
    r"\bhip[-\s]?hop\b",
    r"\b(?:jazz|rock|folk|ballad|edm|electronic|pop)\b",
    r"城市流行|\b千禧年流行\b|日系流行|流行摇滚|民谣|爵士|电子乐|说唱",
)
TEMPO_PATTERNS = (
    r"\b\d{2,3}(?:\s*[-–]\s*\d{2,3})?\s*bpm\b",
    r"\b(?:very\s+)?(?:slow|mid|up|fast)[-\s]?tempo\b",
    r"慢速|中速|中快速|快速|慢拍|快拍",
)
VOCAL_PATTERNS = (
    r"\b(?:(?:young|mature|soft|warm|bright|breathy|raspy|powerful|gentle)\s+){0,3}"
    r"(?:(?:male|female|androgynous)\s+)?(?:lead\s+)?vocals?\b",
    r"\b(?:male|female)\s+(?:singer|voice)\b",
    r"\b(?:duet|choir|falsetto|soprano|alto|tenor|baritone)\b",
    r"年轻男声|少年感男声|成熟男声|年轻女声|成熟女声|"
    r"男声|女声|人声|对唱|合唱|气声|假声|沙哑嗓音",
)
INSTRUMENT_PATTERNS = (
    r"\b(?:synthesizers?|synths?|bass\s+guitar|electric\s+guitar|acoustic\s+guitar|"
    r"guitars?|bass|pianos?|keyboards?|drums?|strings?|brass|saxophones?|trumpets?|"
    r"violins?|cellos?|flutes?|percussion|808s?)\b",
    r"合成器|贝斯|低音吉他|电吉他|木吉他|吉他|钢琴|键盘|架子鼓|鼓组|"
    r"弦乐|铜管|萨克斯|小号|小提琴|大提琴|长笛|打击乐",
)
MOOD_PATTERNS = (
    r"\b(?:nostalgic|bright|dark|melancholic|uplifting|hopeful|romantic|dreamy|"
    r"bittersweet|tender|peaceful|energetic|joyful|sad|lonely|intimate|cinematic)\b",
    r"\bwarm\b(?!\s+(?:synth|bass|guitar|piano|production|mix|tone|sound))",
    r"怀旧|明亮|温暖|阴暗|忧郁|治愈|浪漫|梦幻|苦甜|温柔|宁静|热血|欢快|悲伤|孤独|电影感",
)
ARRANGEMENT_PATTERNS = (
    r"\b(?:intro|verse|pre[-\s]?chorus|chorus|bridge|breakdown|interlude|outro|hook)\b",
    r"前奏|主歌|预副歌|副歌|桥段|间奏|尾奏",
)
DYNAMICS_PATTERNS = (
    r"\b(?:restrained|rising|explosive|dynamic|build(?:ing)?|crescendo|climax|"
    r"gradual\s+(?:emotional\s+)?(?:lift|build)|energy\s+(?:lift|rise)|impactful)\b",
    r"克制|渐强|递进|爆发|高潮|动态变化|能量上升",
)
PRODUCTION_PATTERNS = (
    r"\b(?:production|mix(?:ing)?|master(?:ing)?|stereo|mono|reverb|delay|room|space|"
    r"wide|dry|wet|punchy|lo-fi|hi-fi|analog|tape|vinyl|crisp|polished|transients?)\b",
    r"制作|混音|母带|声场|立体声|混响|延迟|空间感|宽广|干声|模拟感|磁带感|黑胶感",
)


def _matches(prompt: str, patterns: tuple[str, ...]) -> tuple[str, ...]:
    found: list[tuple[int, int, str]] = []
    for pattern in patterns:
        for match in re.finditer(pattern, prompt, flags=re.IGNORECASE):
            evidence = match.group(0).strip(" \t\n,;:/")
            if evidence and evidence.casefold() != "vocal":
                found.append((match.start(), match.end(), evidence))
    found.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    unique: list[str] = []
    seen: set[str] = set()
    accepted_spans: list[tuple[int, int]] = []
    for start, end, evidence in found:
        is_nested = any(
            outer_start <= start and end <= outer_end
            for outer_start, outer_end in accepted_spans
        )
        if is_nested:
            continue
        normalized = evidence.casefold()
        if normalized not in seen:
            seen.add(normalized)
            unique.append(evidence)
            accepted_spans.append((start, end))
    return tuple(unique)


class RuleBasedPromptQualityAnalyzer:
    """Deterministic analyzer using only local regular expressions and small vocabularies."""

    def analyze(self, prompt: str) -> PromptQualityAnalysis:
        if not isinstance(prompt, str):
            raise TypeError("Prompt must be a string.")
        recognized = RecognizedPromptInfo(
            style=_matches(prompt, STYLE_PATTERNS),
            tempo=_matches(prompt, TEMPO_PATTERNS),
            vocal=_matches(prompt, VOCAL_PATTERNS),
            instrumentation=_matches(prompt, INSTRUMENT_PATTERNS),
            mood=_matches(prompt, MOOD_PATTERNS),
            arrangement=_matches(prompt, ARRANGEMENT_PATTERNS),
            dynamics=_matches(prompt, DYNAMICS_PATTERNS),
            production=_matches(prompt, PRODUCTION_PATTERNS),
        )
        suggestions: list[str] = []
        if not recognized.style:
            suggestions.append("Add a clearer genre or era direction.")
        if not recognized.tempo:
            suggestions.append("Add a tempo direction or approximate BPM.")
        if not recognized.vocal:
            suggestions.append("Add a vocal type or performance character.")
        if not recognized.instrumentation:
            suggestions.append("Add a few defining instruments or textures.")
        if not recognized.mood:
            suggestions.append("Add a clearer emotional direction.")
        if not recognized.arrangement:
            suggestions.append("Add a song-section or arrangement direction.")
        if not recognized.dynamics:
            suggestions.append("Add an energy build or climax dynamic.")
        if not recognized.production:
            suggestions.append("Add production, mix, or spatial direction.")

        warnings: list[str] = []
        if not prompt.strip():
            warnings.append("The prompt is empty; start with one musical direction.")
        if re.search(r"(?:^|[,;\n])\s*negative\s*[:：]", prompt, flags=re.IGNORECASE):
            warnings.append("Keep negative items in Suno's separate Negative Prompt box.")
        return PromptQualityAnalysis(
            recognized=recognized,
            suggestions=tuple(suggestions),
            warnings=tuple(warnings),
        )


DEFAULT_PROMPT_QUALITY_ANALYZER: PromptQualityAnalyzer = RuleBasedPromptQualityAnalyzer()


def analyze_prompt_quality(
    prompt: str,
    analyzer: PromptQualityAnalyzer = DEFAULT_PROMPT_QUALITY_ANALYZER,
) -> PromptQualityAnalysis:
    """Analyze locally through an injectable interface suitable for future enhancement."""
    return analyzer.analyze(prompt)
