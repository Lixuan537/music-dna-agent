"""Create five new lyric drafts from locally transcribed source themes."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class LyricVersion:
    """One structured Chinese lyric draft."""

    title: str
    creative_direction: str
    verse: str
    chorus: str
    bridge: str


STOP_WORDS = {
    "我们",
    "你们",
    "他们",
    "一个",
    "没有",
    "什么",
    "这样",
    "就是",
    "还是",
    "已经",
}


def extract_theme_words(transcript: str, limit: int = 3) -> list[str]:
    """Extract short theme hints without copying long source lyric passages."""
    chinese_chunks = re.findall(r"[\u4e00-\u9fff]{2,4}", transcript)
    english_words = re.findall(r"[A-Za-z]{4,}", transcript.lower())
    candidates = [word for word in chinese_chunks + english_words if word not in STOP_WORDS]
    counts = Counter(candidates)
    themes = [word for word, _ in counts.most_common(limit)]
    return themes or ["回忆", "此刻", "远方"]


def generate_five_lyric_versions(transcript: str) -> list[LyricVersion]:
    """Generate five distinct drafts from extracted themes, not copied source lines."""
    if not transcript.strip():
        raise ValueError("Recognized lyrics are empty.")
    themes = extract_theme_words(transcript)
    while len(themes) < 3:
        themes.append(("回忆", "此刻", "远方")[len(themes)])
    first, second, third = themes[:3]

    return [
        LyricVersion(
            title="版本一 · 叙事民谣",
            creative_direction="以生活细节推进故事，副歌落在克制的思念。",
            verse=f"清晨把{first}放在窗边\n旧街还记得脚步的轻重\n我沿着{second}留下的方向\n把没说完的话慢慢读懂",
            chorus=f"如果{first}还能听见\n请让{third}替我回答\n走过很远才终于明白\n想回去的地方一直都在",
            bridge="时间把名字写得很浅\n却没带走心里的那盏灯",
        ),
        LyricVersion(
            title="版本二 · 都市流行",
            creative_direction="现代城市画面，短句节奏，副歌突出记忆点。",
            verse=f"末班车穿过{second}\n屏幕亮了又暗\n人群把{first}藏进夜晚\n我还在等一个答案",
            chorus=f"别让{third}只是路过\n别让心事只剩沉默\n就算世界不停闪烁\n我仍选择为自己活",
            bridge="关掉喧闹的声音\n这一刻终于听见自己",
        ),
        LyricVersion(
            title="版本三 · 电影感抒情",
            creative_direction="扩大时间与空间感，适合弦乐渐进的情绪线。",
            verse=f"风从{third}的尽头吹来\n把{first}翻成泛黄对白\n我们站在不同年代\n仍被同一束月光覆盖",
            chorus=f"让{second}慢一点离开\n让我再看清你的现在\n若所有相遇都有安排\n愿最后一幕不是遗憾",
            bridge="镜头越过沉默的海\n原来告别也是一种归来",
        ),
        LyricVersion(
            title="版本四 · 治愈轻快",
            creative_direction="把原主题转成向前看的轻盈表达。",
            verse=f"把{first}折成小小纸船\n让它顺着今天靠岸\n{second}不必急着圆满\n慢慢走也算勇敢",
            chorus=f"带着{third}一起出发\n沿途会有新的回答\n昨天的雨开成了花\n我们笑着重新长大",
            bridge="当风吹乱计划\n就换一条路看晚霞",
        ),
        LyricVersion(
            title="版本五 · 极简循环",
            creative_direction="减少文字密度，用重复核心句制造传播性。",
            verse=f"{first}在左边\n{second}在右边\n我站在今天\n等一个明天",
            chorus=(
                f"向着{third} 再走一遍\n向着{third} 不说再见\n"
                "心里的光 没有熄灭\n我们终会 再次遇见"
            ),
            bridge="不问多远\n只问是否向前",
        ),
    ]
