# Music DNA Agent

Music DNA Agent 是一个本地运行的音乐创作辅助工具。V0.1 使用 Python、Streamlit
和 SQLite。真实音频分析不需要 API Key；原创音乐可以选择本地规则，或由用户自行填写
OpenAI API Key 获得更深入的生成结果。

## 当前进度

V0.2 发布准备：建立桌面启动器、Windows/macOS 自动构建和发布检查，同时将 Suno Prompt
升级为包含节奏、声线、编曲、动态与制作质感的结构化创作指令。当前仍为未签名测试版，
只有完成三种真实设备安装验收后才应公开推广。

## 本地启动

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
streamlit run app.py
```

浏览器会自动打开 `http://localhost:8501`。停止软件时，在终端按 `Control + C`。

如果终端显示 `You can now view your Streamlit app in your browser`，但浏览器没有自动
弹出，请保持终端运行，并在 Safari 或 Chrome 地址栏输入 `http://localhost:8501`。
终端里的 LibreSSL 或 Watchdog 提示不影响本地使用。

## 基本使用

1. 在左侧选择 `中文` 或 `English`。
2. 点击“音乐工作台 Music Studio”。
3. “分析音乐”：拖入 1–5 个音频；如有正确歌词，可直接粘贴，或在“上传准确歌词”
   中上传 `.txt`、`.lrc`、`.md`、`.srt`、`.docx` 文件，再点击“分析上传音乐”。
   分析进入本地后台任务后可以切换页面，进度会显示在侧栏。
4. “原创音乐”：填写创作想法，点击“生成原创歌曲提示词”；结果包含 Suno Prompt、
   独立禁止提示词和两版完整歌词，可点击“重新生成两版歌词”。
5. 若要启用 AI 深度生成，在“AI 模型设置”中粘贴自己的 OpenAI API Key。Key 只保留
   在当前运行内存，不写入数据库；留空会自动使用免费的本地规则。

每个文件最大 100MB，文件只在本机临时处理，不会上传或保存原音频。程序会实际解码
波形并估算 BPM，同时保守判断纯干声或混合音频；界面不再显示没有创作价值的声学指标。
无法从波形可靠确认具体乐器时不会虚构乐器名称。

歌词通过本地 faster-whisper `small` 模型转写。模型首次使用需要下载数百 MB，之后可
离线运行。演唱歌词比普通讲话更难识别，转写结果应当人工校对。程序从识别文字中提取
短主题词，再生成五版新歌词草案，不大段复刻原歌词。

上传的准确歌词不会关闭本地识别：软件会同时保留识别结果，但生成歌词时优先参考准确
歌词；未上传时才使用识别歌词。批量分析时，请让歌词和音频使用相同的文件名主体，例如
`回家.mp3` 对应 `回家.lrc`。只有一首歌和一个歌词文件时，文件名不同也会自动匹配。
LRC 时间戳和常见元数据会在本机自动清理。

分析结果底部仍可粘贴或重新上传歌词，再点击“根据准确歌词重新分析”。这一步会复用已
完成的声学结果，不会重复解码音频或再次运行 Whisper。Suno 风格提示词与禁止提示词使用
两个独立复制框，避免把禁止项误存到 Styles。

上传后的第一首歌曲会进入侧栏“后台播放器”。在首页、分析音乐和原创音乐之间切换时，
播放器仍保留在侧栏。后台分析仅保证软件仍在运行时跨页面继续；退出软件会终止尚未完成
的内存任务，跨重启恢复将在后续持久化任务阶段实现。

AI 模式只在点击生成时发送原创音乐表单中的文字，不发送上传的音频。默认模型为
`gpt-5.6-terra`，也可选择成本更低的 `gpt-5.6-luna`。API 调用可能产生费用，请在
OpenAI 控制台自行设置用量限制；不要把 Key 发给他人或提交到 GitHub。

右上角属于 Streamlit 的系统菜单，不是 Music DNA Agent 的分析按钮；项目已将该工具栏
设为最简模式。正式安装包阶段会继续隐藏不需要的开发入口。

## 检查项目

```bash
pytest
ruff check .
python packaging/smoke_test.py
```

安装包构建和发布步骤见 [安装指南](docs/INSTALL.md) 与
[发布检查清单](docs/RELEASE_CHECKLIST.md)。

## 数据位置

- macOS：`~/Library/Application Support/Music DNA Agent/music-dna-agent.sqlite3`
- Windows：`%LOCALAPPDATA%\Music DNA Agent\music-dna-agent.sqlite3`
- Linux：`$XDG_DATA_HOME/music-dna-agent/music-dna-agent.sqlite3`

不要把真实数据库提交到 GitHub。
