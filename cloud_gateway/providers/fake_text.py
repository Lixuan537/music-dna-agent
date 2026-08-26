"""Deterministic dynamic-structure lyric provider for tests and local development."""

from cloud_gateway.schemas import (
    FullLyricVersion,
    LyricGenerationInput,
    LyricGenerationProviderResult,
    LyricSection,
    ProviderUsage,
)

VERSION_TYPES = (
    "reference_structure",
    "rhyme_parallelism",
    "natural_anti_ai",
    "hook_focus",
    "artistic",
)

VERSION_LABELS = {
    "reference_structure": "Reference Structure",
    "rhyme_parallelism": "Rhyme & Parallelism",
    "natural_anti_ai": "Natural / Anti-AI",
    "hook_focus": "Hook Focus",
    "artistic": "Artistic",
}

_LINES = {
    "reference_structure": {
        "verse": ["桌上的饭菜还冒着热气", "你把外套挂在老位置"],
        "chorus": ["留下来 把这杯喝完", "话不必一次说完"],
        "bridge": ["门外的车灯亮了又暗", "我终于没再追问答案"],
        "other": ["我们把没说的留在今晚"],
    },
    "rhyme_parallelism": {
        "verse": ["你把茶添满 我把灯调暗", "你说路不远 我说走得慢"],
        "chorus": ["一杯敬相遇 一杯敬平安", "一句留心里 一句说给今晚"],
        "bridge": ["旧话换新话 远山对近岸", "你我都不必把答案说完"],
        "other": ["今夜的灯火一盏接一盏"],
    },
    "natural_anti_ai": {
        "verse": ["你进门先问能不能充电", "我说插座在冰箱后面"],
        "chorus": ["先吃饭 其他的等会再说", "今晚别赶车 沙发还空着"],
        "bridge": ["你笑我还记得你不吃香菜", "我没接话 又盛了一碗饭"],
        "other": ["楼下的便利店还没打烊"],
    },
    "hook_focus": {
        "verse": ["人还没坐稳 杯子已经添满", "一路的辛苦 先放在门外面"],
        "chorus": ["来了就是客 坐下就是家", "来了就是客 这杯等你拿"],
        "bridge": ["明天的路明天再出发", "今晚让笑声留在这一家"],
        "other": ["来了就是客"],
    },
    "artistic": {
        "verse": ["酒沿着杯壁留下一圈晚色", "你的名字在乡音里拐了个弯"],
        "chorus": ["山不问归期 灯火认得人", "把空着的位置 留给下一次相见"],
        "bridge": ["有些话沉到杯底才变甜", "有些路走远了才看见起点"],
        "other": ["门没有关 夜色也没有说完"],
    },
}


def _section_lines(version_type: str, section_type: str) -> list[str]:
    kind = section_type.lower()
    if any(name in kind for name in ("intro", "instrumental", "drop", "interlude")):
        return []
    if "chorus" in kind or "hook" in kind:
        return list(_LINES[version_type]["chorus"])
    if "bridge" in kind or "breakdown" in kind:
        return list(_LINES[version_type]["bridge"])
    if "verse" in kind or "rap" in kind or "spoken" in kind:
        return list(_LINES[version_type]["verse"])
    return list(_LINES[version_type]["other"])


class FakeTextGenerationProvider:
    name = "fake_text"
    model = "fake-text-v2"

    def __init__(self) -> None:
        self.call_count = 0

    def generate_lyrics(
        self, generation_input: LyricGenerationInput
    ) -> LyricGenerationProviderResult:
        self.call_count += 1
        structure = generation_input.target_structure or ["Verse", "Chorus"]
        versions = []
        for version_type in VERSION_TYPES:
            sections = [
                LyricSection(
                    section_type=section_type,
                    order=index,
                    lines=_section_lines(version_type, section_type),
                    optional_function=f"Preserve the {section_type} function",
                )
                for index, section_type in enumerate(structure, start=1)
            ]
            versions.append(
                FullLyricVersion(
                    version_type=version_type,
                    title=f"Fake {VERSION_LABELS[version_type]}",
                    creative_direction=VERSION_LABELS[version_type],
                    structure_summary=structure,
                    sections=sections,
                )
            )
        return LyricGenerationProviderResult(
            lyrics=versions,
            usage=ProviderUsage(provider=self.name, model=self.model, latency_ms=0),
        )
