# Cubase MCP 与 Piapro MCP

**简体中文** · [English](README.en.md)

这个仓库提供两个可以分别注册的本地 MCP 服务。**Cubase** 负责工程、MIDI 和混音，**Piapro** 负责歌声乐谱和 Piapro Studio 编辑器。要把一条人声放进 Cubase 工程，可以在同一个 Python 环境里同时使用两者。

| 要完成的工作 | 注册的服务 | 代码与版本 |
| --- | --- | --- |
| 读写标准 MIDI、检查 CPR、控制走带和混音、导出工程混音 | `cubase` | [Cubase MCP 0.7.0](cubase-mcp/README.md) |
| 编辑 VSQX 或旧版二进制 PPSF、检查歌手和音符表情 | `piapro` | [Piapro MCP 0.6.1](src/piapro_mcp/server.py) |
| 从 Cubase 轨道打开 Piapro 实例，导入乐谱并导出人声 | 两者 | [Cubase 轨道接口](cubase-mcp/src/cubase_mcp/server.py) · [Piapro 宿主接口](src/piapro_mcp/host.py) |

## 安装与连接

标准 Windows x64 二进制依赖安装建议使用 Python 3.12。根据 [python-rtmidi 1.5.8 官方 PyPI 文件](https://pypi.org/project/python-rtmidi/1.5.8/#files)（2027-01-02 核对），有 CPython 3.12 Windows x64 wheel，但没有 CPython 3.13/3.14 Windows x64 wheel。新版本 Python 可能需要另行编译或预先构建原生 wheel；纯 Python 无依赖安装测试不能证明该原生安装已通过。包仍声明 Python >=3.12。下面命令要求 python-rtmidi 使用二进制 wheel，避免静默转入源码编译。 以下命令从 `codex/piapro-split` 仓库根目录运行。

```powershell
git clone --branch codex/piapro-split https://github.com/S4kuzy0/cubase-piapro-mcp.git
Set-Location cubase-piapro-mcp
py -3.12 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --only-binary=python-rtmidi .\cubase-mcp .
```

根目录的 [Piapro 包](pyproject.toml) 依赖 [Cubase 包](cubase-mcp/pyproject.toml) 的文件校验、锁和宿主接口，所以只用 Piapro 时也要安装这两个包。只用 Cubase 时，最后一行改为 `& $python -m pip install --only-binary=python-rtmidi .\cubase-mcp`。

在同一个 PowerShell 窗口，按需执行以下一行或两行。其他 MCP 客户端可用相同的 Python 绝对路径和模块参数启动 stdio 服务。

```powershell
codex mcp add piapro -- $python -I -B -X utf8 -m piapro_mcp.server
codex mcp add cubase -- $python -I -B -X utf8 -m cubase_mcp.server
```

重新连接客户端，分别调用已注册服务的 `get_capabilities`。Piapro 应列出 `vsqx3`、`vsqx4` 和旧版 PPSF，Cubase 应列出 `standard-midi`。这一步可以在打开工程前完成。

## 先检查一份乐谱

把本机乐谱的完整路径交给 Piapro 服务，例如在客户端提出以下请求。

> 用 piapro 的 inspect_project 读取我指定的 VSQX，打开 include_notes，取前 10 个音符。列出音符 ID 和源文件 SHA-256，保留原件。

- **改音符或移调**时，把刚读到的哈希作为 `expected_sha256`，用 `edit_notes` 或 `transpose_notes` 写到新路径。重新读取输出文件后再继续编辑。音符 ID 对应当次读取的文件版本。
- **调整歌声**时，VSQX 可用 `set_vsqx_singer` 和 `set_control_curve`。旧版 PPSF 可用 `piapro_list_singers` 和 `piapro_read_note_expression` 检查歌手、颤音和 EVEC，再按需修改。EVEC 仅覆盖已验证的初音数据。
- **确认格式**时，请区分旧版二进制 PPSF 和 Piapro Studio NT 的 ZIP 工程。后者暂不支持。

## 在 Windows 上连接两个编辑器

1. 准备本机 Cubase、Piapro Studio 和所需声库。按 [Cubase 连接说明](cubase-mcp/README.md) 安装 MIDI Remote 驱动，创建 `CP MCP To Cubase` 和 `CP MCP From Cubase` 两个 loopMIDI 端口。两项服务共用这套配置。自定义 `CUBASE_PIAPRO_STATE_DIR` 时请为两者指定同一目录，以便共用恢复记录和操作锁。
2. 在 Cubase 服务调用 `daw_get_status` 检查回传，再调用 `cubase_list_tracks`。在 Piapro 服务用最新轨道清单的 `revision` 调用 `cubase_load_piapro`。同一台电脑一次只使用一个 Piapro 插件实例，其他宿主中的实例也计入。首次新增实例的选择器回退需要显式允许，只在英文 Cubase 14 布局验证过。
3. 停止走带后用 `piapro_import` 导入已检查的乐谱，工具会保留恢复副本并回读核验。编辑器内更换歌手或调整表情时，分别使用 Piapro 歌手或表情查询返回的版本号。Cubase 的轨道版本号不能代用。
4. 用 `piapro_export` 导出到新路径。VSQX 和 PPSF 保存乐谱，WAV 导出 Piapro 内当前选中的音轨。要导出整个工程的混音，使用 Cubase 服务的 `cubase_export_project_wav`。修改后另行保存 Cubase 工程。

## 在源码里找到对应服务

两个包都有 `run_server.py` 和 `tests/`。根目录的启动器只加载 Piapro。排查 Cubase 工程或走带问题时，请从子目录的入口开始。

| 服务 | 启动器与包清单 | 实现与测试 |
| --- | --- | --- |
| Piapro | [run_server.py](run_server.py) · [pyproject.toml](pyproject.toml) | [乐谱和编辑器](src/piapro_mcp/) · [测试](tests/) · [拆分与验证记录](docs/project-memory.md) |
| Cubase | [run_server.py](cubase-mcp/run_server.py) · [pyproject.toml](cubase-mcp/pyproject.toml) | [工程与宿主](cubase-mcp/src/cubase_mcp/) · [测试](cubase-mcp/tests/) · [驱动和模板脚本](cubase-mcp/scripts/) |

要分别验证两套工具，先按上文安装两个本地包。在仓库根目录用同一个虚拟环境安装[测试依赖](requirements.lock)，再分别执行以下命令。

```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=python-rtmidi -r requirements.lock
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m pytest -q cubase-mcp/tests
```

Piapro 的[通信测试](tests/test_mcp.py)用项目内的空白乐谱检查 stdio 调用。部分歌声测试需要自备本机 PPSF 样本，缺少对应样本时会跳过。Cubase 的[驱动测试](cubase-mcp/tests/test_driver_contract.py)需要 Node.js。自动测试不覆盖所有实机组合。

## 从旧版本迁移

原 `cubase-piapro` 客户端可继续使用已安装的 0.5.6。新客户端按上面的模块名分别注册。旧版合用源码保留在 [codex/midi-track-authoring](https://github.com/S4kuzy0/cubase-piapro-mcp/tree/codex/midi-track-authoring)，[main](https://github.com/S4kuzy0/cubase-piapro-mcp/tree/main) 上的示例、安装文档和 CI 对应原分支。拆分过程与实机验证范围见[项目记录](docs/project-memory.md)。

## 许可

原创代码采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)。Piapro 使用 LibreSVIP 的二进制模型和 UtaFormatix 的 VSQX 模板，Cubase 使用 CubaseTools 的解析组件。各自的来源和许可见 [Piapro 第三方声明](THIRD_PARTY_NOTICES.md)与 [Cubase 第三方声明](cubase-mcp/THIRD_PARTY_NOTICES.md)。仓库不附宿主软件、商业插件或声库。
