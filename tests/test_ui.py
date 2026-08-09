"""Smoke tests for the Streamlit application."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture(autouse=True)
def disable_fragment_timer(monkeypatch: pytest.MonkeyPatch) -> None:
    """AppTest cannot finish while a run-every fragment timer is active."""
    monkeypatch.setenv("MUSIC_DNA_DISABLE_AUTO_REFRESH", "1")


def test_dashboard_starts_without_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=20)

    assert not app.exception
    assert app.title[0].value == "首页 Dashboard"
    assert app.metric[0].value == "0"
    assert app.button[0].label == "＋ 打开音乐工作台"
    assert app.selectbox[0].label == "语言 / Language"


def test_user_can_open_analysis_and_add_multiple_songs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=20)

    navigation = next(radio for radio in app.radio if radio.label == "Navigation / 导航")
    navigation.set_value("analyze").run(timeout=20)
    input_method = next(radio for radio in app.radio if radio.label == "选择功能")
    assert input_method.value == "upload"
    assert app.button[-1].label == "分析上传音乐"

    input_method.set_value("manual").run(timeout=20)
    app.number_input[0].set_value(2).run(timeout=20)

    assert not app.exception
    assert app.title[0].value == "音乐工作台 Music Studio"
    assert len(app.text_input) == 5
    assert app.button[-1].label == "生成原创歌曲提示词"

    names = [widget for widget in app.text_input if widget.label == "歌曲项目名称"]
    styles = [widget for widget in app.text_input if widget.label == "希望的音乐风格"]
    names[0].set_value("回到小村落")
    styles[0].set_value("中文民谣")
    names[1].set_value("向前走")
    styles[1].set_value("流行摇滚")
    app.text_area[0].set_value("故乡与成长")
    app.button[-1].click().run(timeout=20)

    assert not app.exception
    assert app.header[0].value == "原创歌曲生成结果"
    assert any("回到小村落" in expander.label for expander in app.expander)
    assert any("向前走" in expander.label for expander in app.expander)
    assert any("Suno Prompt" in subheader.value for subheader in app.subheader)
    assert any("禁止提示词" in subheader.value for subheader in app.subheader)
    assert any("两版完整歌词" in subheader.value for subheader in app.subheader)
    assert any(button.label == "重新生成两版歌词" for button in app.button)


def test_language_can_switch_to_english(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MUSIC_DNA_AGENT_DATA_DIR", str(tmp_path))
    app = AppTest.from_file(APP_PATH).run(timeout=20)

    app.selectbox[0].set_value("English").run(timeout=20)

    assert not app.exception
    assert app.title[0].value == "Dashboard 首页"
    assert app.button[0].label == "＋ Open Music Studio"
