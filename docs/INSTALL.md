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

V0.2 Beta 暂未完成 Developer ID 签名和 Apple 公证。将应用拖到
`Applications` 后，首次打开可能显示 Apple 无法验证应用是否包含恶意软件。

1. 点击“完成”，不要点击“移到废纸篓”。
2. 打开苹果菜单 → 系统设置 → 隐私与安全性。
3. 向下滚动到“安全性”，点击“仍要打开”。
4. 输入 Mac 登录密码，再次点击“打开”。

“仍要打开”通常只在尝试打开后的约一小时内显示。只应对从项目官方
GitHub Release 下载并且已核对 SHA-256 的文件使用这个例外。正式公开推广前应完成
Developer ID 签名和 Apple 公证。

## 数据与卸载

卸载应用不会自动删除历史数据库：

- macOS：`~/Library/Application Support/Music DNA Agent/`
- Windows：`%LOCALAPPDATA%\Music DNA Agent\`

这样升级软件不会覆盖历史。需要彻底清除数据时，应先导出项目，再手动删除上述目录。
