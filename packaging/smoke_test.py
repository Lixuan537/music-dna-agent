"""Fast checks that must pass before creating downloadable installers."""

from pathlib import Path

from music_dna_agent.analyzer import AnalysisContext, SongReference, analyze_song
from music_dna_agent.generator import evaluate_suno_prompt, generate_suno_prompt


def main() -> None:
    dna = analyze_song(
        SongReference("回到小村落", "中文民谣"),
        AnalysisContext("25–34", "个人创作", "回到故乡后的温暖与怀念"),
    )
    prompt = generate_suno_prompt(dna)
    report = evaluate_suno_prompt(prompt)
    if report.score < 90 or report.missing_fields:
        raise SystemExit(f"Prompt quality check failed: {report}")
    if not Path("app.py").exists():
        raise SystemExit("app.py is missing")
    print(f"Release smoke test passed. Prompt quality score: {report.score}/100")


if __name__ == "__main__":
    main()
