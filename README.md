# Piapro MCP

通过 MCP 编辑 Piapro Studio 的 VSQX 和旧版二进制 PPSF，在 Windows 上使用已打开的 Piapro 编辑器导入、导出和验证歌声工程。

## 安装与连接

准备 Python 3.12 或更新版本。合并仓库根目录是 Piapro MCP，[Cubase MCP 0.7.0](cubase-mcp/README.md) 位于 `cubase-mcp/`。在仓库根目录运行以下命令，两个服务仍可单独注册。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .\cubase-mcp .
codex mcp add piapro -- (Resolve-Path .\.venv\Scripts\python.exe).Path -I -B -X utf8 -m piapro_mcp.server
```

Piapro MCP 依赖 Cubase MCP 的 MIDI Remote、原生窗口接口、文件校验和锁。运行 Piapro MCP 时只需要安装这个 Python 依赖。连接现场 Cubase 时沿用同一份驱动和两个 loopMIDI 端口。两套服务可以设置相同的 `CUBASE_PIAPRO_STATE_DIR`，沿用已有恢复记录和现场操作锁。

## 工具范围

- 用 `inspect_project` 核验源文件和音符 ID，再编辑 VSQX 或旧版 PPSF。可编辑歌手表、VSQX 控制曲线、PPSF 音符表情与已验证的初音 EVEC 数据。
- 用 `cubase_load_piapro` 检查或打开唯一的 Piapro 实例。轨道 ID 和版本从 Cubase MCP 的 `cubase_list_tracks` 获取。新增首个实例的选择器回退只适用于已验证的 Cubase 14 英文布局。
- 用 `piapro_import`、`piapro_export` 读写当前编辑器。原生导入先保留恢复副本，再做回读校验。可导出 VSQX、PPSF 和所选 Piapro 音轨的 WAV。

Piapro Studio NT 的 ZIP 工程格式尚未支持。当前一次只能使用一个 Piapro Studio 插件实例。Cubase 工程、走带和混音由 [Cubase MCP](cubase-mcp/README.md) 提供。

原来调用 `cubase-piapro` 的集成可继续使用已安装的 0.5.6。合用源码保存在 [原开发分支](https://github.com/S4kuzy0/cubase-piapro-mcp/tree/codex/midi-track-authoring)，原 [main 分支](https://github.com/S4kuzy0/cubase-piapro-mcp/tree/main)上的安装文档、示例和 CI 仍按原分支维护。新客户端可分别注册 `cubase` 和 `piapro`。

[项目记录](docs/project-memory.md)说明了来源和已验证的范围。

## Cubase MCP

- [Cubase MCP](cubase-mcp/README.md)

## 许可

本项目的原创代码采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE) 许可。第三方组件沿用各自的许可，详见[第三方声明](THIRD_PARTY_NOTICES.md)。
