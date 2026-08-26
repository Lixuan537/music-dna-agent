# V0.3.0 Beta 1 发布检查清单

## 版本和代码冻结

- [ ] Python package 为 `0.3.0b1`
- [ ] `music_dna_agent.__version__` 为 `0.3.0b1`
- [ ] UI 显示 `V0.3 Beta 1`
- [ ] macOS `CFBundleShortVersionString` 为 `0.3.0`
- [ ] Windows `AppVersion` 为 `0.3.0`
- [ ] Tag 为 `v0.3.0-beta.1`
- [ ] 只修复 P0/P1 blocker，不增加新产品功能

## 自动检查

- [ ] pytest 全部通过，覆盖率不低于 80%
- [ ] `ruff check .`
- [ ] `python packaging/smoke_test.py`
- [ ] `git diff --check`
- [ ] version consistency test
- [ ] tracked/untracked/ignored-sensitive Secret scan
- [ ] 无 API Key、invite code、installation token、用户数据库或真实音频

## Connected Cloud Gateway

- [ ] 生产 URL 是受控域名的公网 HTTPS
- [ ] TLS 证书有效，不关闭验证，不使用客户端自签名信任
- [ ] Desktop release config 默认指向生产 URL
- [ ] `MUSIC_DNA_GATEWAY_URL` localhost override 仍正常
- [ ] installation 邀请注册正常
- [ ] `/v1/capabilities` 和 quota 正常
- [ ] Audio AI 人工 smoke 只调用一次
- [ ] Text AI 五版歌词人工 smoke 只调用一次
- [ ] 每 installation 15 首/日 Audio quota 正常
- [ ] 失败 reservation 释放，成功只扣一次
- [ ] Desktop 重启恢复 Audio Job 和 Text generation
- [ ] 服务器 Secret 只存在受保护环境变量/Secret store
- [ ] Gateway SQLite 持久卷备份与恢复方案已测试

## FFmpeg 分发

- [ ] FFmpeg/LAME 源码 URL 和 SHA-256 已锁定
- [ ] 三平台 binary 均由已审计源码原生构建
- [ ] macOS Intel binary 架构为 x86_64
- [ ] macOS Apple Silicon binary 架构为 arm64
- [ ] Windows binary 架构为 x64
- [ ] 每个 binary SHA-256 和 `ffmpeg -buildconf` 已记录
- [ ] 未启用 `--enable-gpl` 或 `--enable-nonfree`
- [ ] FFmpeg/LAME LICENSE、NOTICE 和对应源码提供方式完整
- [ ] PyInstaller 每平台只包含对应 binary
- [ ] 干净机器不安装 brew/system FFmpeg 也能找到 bundled binary
- [ ] macOS Intel 产物名为 `Music-DNA-Agent-v0.3.0-beta.1-macos-intel.dmg`
- [ ] macOS ARM 产物名为 `Music-DNA-Agent-v0.3.0-beta.1-macos-arm64.dmg`
- [ ] Windows 产物名为 `Music-DNA-Agent-v0.3.0-beta.1-windows-x64.exe`
- [ ] 三个平台安装包内 `release-config.json` 只包含 production `gateway_url`
- [ ] 三个平台 bundled FFmpeg 均通过版本、架构、buildconf、SHA-256 和 MP3 smoke 验证
- [ ] 小 MP3 直接上传；大 MP3/FLAC/OGG 自动转码、保留时长并 cleanup

## 文档和隐私

- [ ] README 与 V0.3 实际功能一致
- [ ] 明确区分本地分析和用户主动触发的云端分析
- [ ] 明确临时音频清理和结果保留 90 天
- [ ] 明确邀请制、网络、额度和 AI 不是 100% 准确
- [ ] INSTALL 覆盖 Windows、Intel Mac 和 Apple Silicon Mac
- [ ] Release Notes 和 CHANGELOG 已更新

## CI 与三平台真机

- [ ] Linux test job 通过
- [ ] Windows x64 installer build 和安装验证通过
- [ ] Intel macOS DMG build 和干净安装验证通过
- [ ] Apple Silicon DMG build 和干净安装验证通过
- [ ] 三平台均验证本地分析、Cloud、Prompt、歌词和重启恢复
- [ ] 生成并核对所有 Release artifact SHA-256
- [ ] Release 保持 Draft，完成真机验收后再公开
