# Piapro MCP 项目记录

本仓库从 Cubase 与 Piapro 合用的 0.5.6 版本拆出独立的 Piapro 服务。原合用实现在 `codex/midi-track-authoring` 分支的 `811b57f` 可追溯。

Piapro 仓库负责歌手表、VSQX、PPSF、歌声表达、EVEC 和 Piapro 编辑器操作。[Cubase MCP](https://github.com/S4kuzy0/cubase-mcp) 提供本机公共接口和独立的 Cubase 工具。现场操作通过同一对 MIDI 端口以及共享状态目录同步。

拆分前在 Windows 上用 Cubase LE 16 完成了 Piapro 合成及重复导出，WAV 逐字节一致。手动重载 MIDI Remote 脚本后验证了走带回传。直接新增第一个 Piapro 的界面适配和旧版 CPR 格式工具仍遵守已有版本限制。

0.6.1 独立 wheel 通过 50 项回归，另有 73 项等待本地原生素材。通过新的 Piapro stdio 入口核对 25 个工具，并从 LE 16 的已打开编辑器实际导出 VSQX，回读得到 271 个音符。工程 CPR 哈希未变。
