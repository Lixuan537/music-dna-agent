# AGENTS.md

## 项目定位

Music DNA Agent 是一个已有的本地优先音乐创作辅助产品，当前为 `V0.3.0 Beta 1`
发布候选版。
它不是空白项目，已经具有可运行、可测试和可打包的业务闭环。后续工作必须以
增量开发为主，保留现有产品行为和用户数据兼容性。

未经用户明确要求，不得重写整个项目、迁移技术栈、重新搭建同类系统，或进行
与当前任务无关的大规模重构。

## 真实技术栈

- Python `>=3.9`
- Streamlit `>=1.40,<2`
- SQLite 本地数据库
- NumPy + faster-whisper 本地音频解码、声学分析和歌词转写
- OpenAI Python SDK：用户主动提供 API Key 时才使用的可选能力
- pytest + pytest-cov
- Ruff
- PyInstaller
- Inno Setup：Windows 安装包
- Shell + Objective-C 辅助程序：macOS DMG 和控制窗口
- GitHub Actions：测试、三平台构建和发布流程

不要把本项目当作 Next.js、React、Tailwind CSS、TypeScript 或 Vitest 项目。

## 目录结构

- `app.py`：Streamlit 入口
- `desktop_launcher.py`：桌面安装包启动入口
- `music_dna_agent/`：业务代码
  - `ui.py`：Streamlit 页面、交互和 Session State
  - `database.py`：SQLite 数据路径与表初始化
  - `audio_uploads.py`：上传文件验证和歌词文件解析
  - `acoustic.py`：音频解码和声学特征
  - `transcription.py`：faster-whisper 本地转写
  - `audio_pipeline.py`：上传音频分析流程
  - `analyzer.py`：确定性本地 Music DNA 规则
  - `generator.py`：Suno Prompt 和创作输出
  - `lyric_versions.py`：本地歌词草案
  - `ai_generation.py`：可选 OpenAI 生成
  - `jobs.py`：进程内后台分析任务
- `tests/`：pytest 自动化测试
- `packaging/`：Windows/macOS 打包、验证和烟雾测试脚本
- `docs/`：安装和发布文档
- `.github/workflows/`：CI、安装包构建和 Release 流程
- `pyproject.toml`：依赖、pytest、覆盖率和 Ruff 配置

## 本地开发命令

使用项目现有虚拟环境：

```bash
source .venv/bin/activate
streamlit run app.py
```

验证命令：

```bash
pytest
ruff check .
python packaging/smoke_test.py
```

只有在用户明确允许安装或更新依赖后，才可执行：

```bash
python -m pip install -e '.[dev]'
```

## 增量开发原则

1. 优先复用 `music_dna_agent/` 中的现有模块、数据类型和流程。
2. 新增模块前，先检查现有 UI、数据库、上传、声学分析、转写、生成和任务管理能力。
3. 不得复制现有业务逻辑，再建立一套并行实现。
4. 修复或新功能应保持改动小且聚焦，不夹带无关目录调整、批量改名或架构迁移。
5. 如果重构是实现当前任务的必要前提，必须先说明原因、影响文件、兼容性风险和验证计划，
   并等待用户确认。
6. 保留用户现有修改，不回退、覆盖或整理与当前任务无关的工作区变更。

## 大范围修改的确认门槛

下列范围的较大修改，在实施前必须先向用户说明目标、影响范围、拟修改文件、兼容性
风险、测试方案和暂不处理的内容，并等待明确确认：

- Streamlit UI、导航或 Session State
- SQLite 表结构、持久化行为或数据迁移
- 音频解码、声学分析或 BPM 估算
- faster-whisper 转写流程、模型选择或模型下载策略
- Music DNA、Suno Prompt 或歌词生成逻辑
- 后台任务和进程内状态
- 桌面启动器、Windows 安装包或 macOS DMG
- GitHub Actions、PR、Tag 或 Release 流程

## Python 代码规范

- 遵循现有 Python 代码风格和 `pyproject.toml` 中的 Ruff 配置。
- 保持类型标注；不要为图方便引入缺少边界的动态数据。
- 函数和模块应小而聚焦，优先纯函数和可测试的确定性逻辑。
- Python 文件、模块、函数和变量使用 `snake_case`。
- 类使用 `PascalCase`，常量使用 `UPPER_SNAKE_CASE`。
- 优先复用现有 dataclass 和公共函数，避免用无结构字典绕过现有数据模型。
- 不得直接修改 `.venv`、第三方依赖源码、构建产物或已生成的安装包。
- 不要在没有测量证据的情况下声称能够准确识别乐器、曲风、听众或“100% 准确”。

## 测试和验证

- 新功能和缺陷修复必须增加或更新对应的 pytest 测试。
- 修改后必须保证现有测试继续通过。
- pytest 总覆盖率不得低于 `80%`。
- 默认完整验证顺序：

```bash
pytest
ruff check .
python packaging/smoke_test.py
```

- 涉及打包时，再根据影响平台运行对应打包和安装包验证；不能用 CI 构建成功代替
  真实设备安装验收。
- 不得跳过测试后声称修改已验证。
- 完成验证后检查 `git diff` 和 `git status`，确认没有无关文件或测试产物进入工作区。

## 分支和 Git 边界

- 所有新功能必须先在 `dev/ui-upgrade` 分支上本地开发和验证。
- 开始任务前检查当前分支和工作区状态。
- 未经用户明确要求，不得执行以下任何操作：
  - 创建 Git commit
  - push 到 GitHub 或其他远程
  - merge 到 `main` 或其他分支
  - 创建或更新 Pull Request
  - 创建、移动或推送 Tag
  - 创建、编辑、发布或删除 Release
- 不得为了让工作区看起来干净而回退或删除用户的修改。
- 只有在用户明确要求创建 PR 时，才应使用 `type(scope): description` 格式的标题，并确保
  所需 CI 通过。
- 当前 GitHub Actions 对 `main` push、`v*` Tag、Pull Request 和手动触发运行；本地测试
  通过不等于 GitHub CI 已通过。

## 隐私、密钥和本地优先

- 音频解码、声学分析和 Whisper 转写默认保持本地执行。
- 未经用户明确设计和确认，不得将用户上传的音频、歌词或分析结果发送到外部服务。
- OpenAI 调用只能保持为用户主动提供 API Key 后的可选模式，不能取代默认本地流程。
- API Key 只能存在当前运行内存或经用户明确批准的本地忽略配置中；不得写入数据库、
  日志、测试夹具、截图、文档、Git 历史或对话输出。
- 不得提交 `.env`、凭据、真实用户数据库、真实音频或其他敏感数据。
- 不得把首次 Whisper 模型下载、可选 API 调用、可能费用或其他网络依赖描述为
  完全离线、免费或无外部依赖。
- 不得把用户数据用于与当前任务无关的测试或调试。

## 禁止修改的内容

除非用户的当前任务明确涉及它们，不得修改：

- `.venv/`
- `.env` 或任何凭据文件
- `release/` 中已生成的安装包
- 用户本地 SQLite 数据库
- 与当前任务无关的项目文档、打包脚本或 CI 配置

## 路径与符号链接

开发环境可能通过符号链接打开同一个工作区。如测试、Git 或日志显示不同路径，
先使用 `pwd -P` 或等价的只读方式确认真实路径；不得因路径别名而复制项目、
重建仓库或删除工作区。

## 完成任务时的交付要求

每次任务完成时应明确报告：

- 修改了哪些文件和行为
- 运行了哪些测试和检查
- 验证结果和实际覆盖率
- 哪些项目未能验证及原因
- 当前分支和是否存在未提交变更

未经用户明确要求，交付到此结束，不自动扩展到 commit、push、PR、merge、Tag 或 Release。
