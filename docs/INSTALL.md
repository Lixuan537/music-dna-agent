# Music DNA Agent V0.3.0 Beta 1 安装指南

## 选择安装包

- Windows 10/11 x64：`Music-DNA-Agent-v0.3.0-beta.1-windows-x64.exe`
- Intel Mac：`Music-DNA-Agent-v0.3.0-beta.1-macos-intel.dmg`
- Apple Silicon Mac：`Music-DNA-Agent-v0.3.0-beta.1-macos-arm64.dmg`

不知道 Mac 芯片时，打开苹果菜单 →“关于本机”。显示 Apple M 系列时选 Apple Silicon；
显示 Intel 处理器时选 Intel。

只从项目官方 GitHub Release 下载，并使用 `SHA256SUMS.txt` 核对安装包。

## macOS Intel / Apple Silicon

1. 打开对应 DMG。
2. 将 Music DNA Agent 拖入 Applications。
3. 从“应用程序”打开。
4. 如 macOS 显示无法验证，点击“完成”，再打开“系统设置 → 隐私与安全性”，
   仅对 Music DNA Agent 点击“仍要打开”。

不要执行全局 `xattr` 删除、禁用 Gatekeeper 或修改系统安全策略。

## Windows x64

1. 运行 Windows x64 安装程序。
2. 如 SmartScreen 警告，先核对 Release 来源和 SHA-256。
3. 确认为官方 Beta 包后，选择“更多信息 → 仍要运行”。

## 首次使用

1. 打开软件，等待本地页面自动打开。
2. 上传参考歌曲并运行本地基础分析。
3. 如有 Beta 邀请码，在“AI 深度分析”中完成首次连接。
4. 后续打开同一安装时无需重复输入邀请码。
5. Whisper 首次转写可能需要联网下载本地模型。

Connected Cloud 用户不需要百炼 API Key。服务器密钥不会进入 Desktop。

## 网络与隐私

- 本地基础分析和 Whisper 在电脑上执行。
- 只有主动点击 AI 深度分析后，必要的音频副本才会发送到 Cloud Gateway。
- 临时音频处理后清理；Beta 分析结果默认保留 90 天以支持重启恢复。
- AI Cloud Beta 需要网络、邀请码和可用额度。

## 数据与卸载

卸载应用不会自动删除历史数据：

- macOS：`~/Library/Application Support/Music DNA Agent/`
- Windows：`%LOCALAPPDATA%\\Music DNA Agent\\`

如需彻底清除，先确认不再需要模板和历史结果，再手动删除对应目录。
