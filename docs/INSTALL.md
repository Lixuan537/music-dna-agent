# Music DNA Agent 安装指南 / Installation Guide

## 下载哪个文件

- Windows 10/11：`Music-DNA-Agent-Setup.exe`
- Intel 处理器 Mac：`Music-DNA-Agent-Intel.dmg`
- Apple M1/M2/M3/M4/M5 Mac：`Music-DNA-Agent-Apple-Silicon.dmg`

不知道 Mac 芯片类型时，点击左上角苹果图标 → “关于本机”。“芯片”显示 Apple M 系列时
下载 Apple Silicon；“处理器”显示 Intel 时下载 Intel。

## 第一次打开

1. 安装并启动 Music DNA Agent。
2. 软件会在本机启动分析服务，并自动打开默认浏览器。
3. 第一次识别歌词时，需要联网下载本地 Whisper 模型；下载完成后可离线使用。
4. 音乐和歌词默认只在这台电脑处理。

如果没有自动弹出页面，请在浏览器打开软件启动窗口中显示的本地地址。不要关闭正在运行
的 Music DNA Agent，否则分析任务会停止。

## Windows 未签名测试版

V0.2 测试版暂未购买代码签名。Windows 可能显示 SmartScreen 提醒。只从项目官方
GitHub Releases 页面下载，并用 `SHA256SUMS.txt` 核对文件。正式公开推广前应加入代码签名。

## macOS 未签名测试版

V0.2 测试版暂未完成 Developer ID 签名和 Apple 公证。首次打开可能显示“无法验证开发者”。
只从官方 Release 下载，然后在 Finder 中按住 Control 点击应用 → “打开”。正式公开推广前
应完成签名和公证。

## 数据与卸载

卸载应用不会自动删除历史数据库：

- macOS：`~/Library/Application Support/Music DNA Agent/`
- Windows：`%LOCALAPPDATA%\Music DNA Agent\`

这样升级软件不会覆盖历史。需要彻底清除数据时，应先导出项目，再手动删除上述目录。
