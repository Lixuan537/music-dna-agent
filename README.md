# Music DNA Agent

上传参考歌曲，理解它的音乐 DNA，并生成可直接用于 Suno 的专业提示词和原创歌词。

> 当前候选版本：Music DNA Agent V0.3.0 Beta 1。AI 云端功能处于邀请测试阶段，
> 需要邀请码、网络和可用的 Music DNA Cloud Gateway。

## 核心能力

### AI 音乐理解

用结构化 Music DNA 描述参考歌曲的曲风、人声、乐器、节奏、情绪、氛围、编曲、
歌曲结构、制作特点以及地域/文化影响。不可靠的信息会保持不确定，不为了填满字段而猜测。

### Professional Suno Prompt

把可靠的分析结果整理成精炼英文 Prompt，可直接复制到 Suno 的 Styles 区域。

### 中文完整参考

为中文用户解释英文 Prompt 的音乐含义；中文解释不需要复制到 Suno。

### 五版完整原创歌词

- 结构贴合版
- 押韵工整版
- 自然去 AI 感版
- 副歌记忆点版
- 艺术表达版

歌词会参考歌曲结构和 Lyric DNA，但必须保持原创，不复制参考歌曲歌词。

### 本地基础分析与结果恢复

软件可在本地完成基础声学分析和 Whisper 歌词转写。已创建的云端任务使用幂等请求和
本地 Job Reference，关闭再打开后可恢复进行中或已完成的结果。

## 新手使用流程

1. 安装并打开 Music DNA Agent。
2. 上传一首参考歌曲。
3. 点击“开始分析歌曲”完成本地分析。
4. 输入 Beta 邀请码并运行 AI 深度分析。
5. 查看 Music DNA 和中文参考。
6. 复制 Professional Suno Prompt 到 Suno Styles。
7. 生成五版完整原创歌词。
8. 选择喜欢的版本复制到 Suno。

## Connected Cloud Beta

- AI 云端功能当前需要邀请码。
- 普通 Connected Cloud 用户不需要自己的百炼 API Key。
- AI Provider credentials 只由服务端管理，不进入 Desktop 或安装包。
- Audio AI 在 Beta 期间有每日额度；额度可能随测试运营调整，不承诺永久免费。
- AI 分析可能出错，仍需结合人工听感判断。
- 原创音乐页面的自有 OpenAI/百炼 Key 是高级开发者能力，不是普通用户使用 AI 深度分析的必需步骤。

## 隐私说明

### 本地基础分析

基础声学分析、文件校验和 Whisper 转写默认在本机执行。Whisper 模型首次使用可能需要
联网下载。

### AI 深度分析

只有用户主动点击 AI 深度分析后，当前歌曲才会在本地进行必要的临时优化，然后将分析副本
发送到 Music DNA Cloud Gateway，再由服务端配置的云端 AI 服务分析。

- 原始音频不会被修改。
- Desktop 临时分析副本在使用后清理。
- Gateway 临时音频在处理后清理。
- Beta 分析结果默认保留 90 天，用于重启恢复。
- 匿名 installation 标识用于邀请注册、额度和结果恢复。
- API Key 、原始音频和临时文件不写入模板。

## 安装

请参考 [安装指南](docs/INSTALL.md)。当前 Beta 安装包尚未完成 Windows 商业签名或 macOS
Developer ID 签名和 Apple 公证，只应从项目官方 GitHub Releases 下载并核对 SHA-256。

## Developer Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
streamlit run app.py
```

本地 Gateway 默认为 `http://127.0.0.1:8765`。生产安装包使用公开的 HTTPS release config；
开发者仍可用 `MUSIC_DNA_GATEWAY_URL` 覆盖。Gateway 服务器部署见
[`deploy/gateway/README.md`](deploy/gateway/README.md)。

检查命令：

```bash
pytest
ruff check .
python packaging/smoke_test.py
```

## 数据位置

- macOS：`~/Library/Application Support/Music DNA Agent/`
- Windows：`%LOCALAPPDATA%\\Music DNA Agent\\`
- Linux：`$XDG_DATA_HOME/music-dna-agent/`

不要将数据库、installation token、真实音频、歌词或密钥提交到 GitHub。

更新记录见 [CHANGELOG.md](CHANGELOG.md)，当前 Beta 说明见
[`docs/release_notes/v0.3.0-beta.1.md`](docs/release_notes/v0.3.0-beta.1.md)。
