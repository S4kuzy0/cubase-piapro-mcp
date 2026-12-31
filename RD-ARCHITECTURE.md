# Piapro MCP：现有研发架构与暂停交接

> Base Git commit: `58638c43b3d9` (remote tree verified; no remote media or source blobs downloaded). Architecture and roadmap only.


按既有 codex/piapro-split 分支独立记录，与 Cubase MCP 的宿主功能区分，不把不同开发分支自动合并到 main。音乐相关任务保持暂停，本轮未执行音色转换、编曲、文件编辑、宿主操作、渲染或安装。

## 现有工具结构
- run_server.py / src/piapro_mcp/server.py：MCP入口。
- ppsf.py、vsqx.py、projects.py：既有文件与工程接口层。
- note_selection.py、expressions.py、expression_ranges.py、singers.py：表达及定位数据接口。
- piapro_evec.py、evec_focus.py、evec_patch.py、evec_work.py：既有宿主表达处理层。
- host.py、windows.py：宿主/窗口边界。当前提交标题记录 shared transport guard。
- tests/test_files.py、test_mcp.py、test_windows_targets.py、test_note_selection.py、test_evec*.py、test_expression*.py、test_singers.py：已存在测试入口。

## 证据边界与待补齐
本轮仅核对 tracked 源文件与 README，不验证任何真实宿主状态，也未借用兄弟仓或其测试结果。
- [ ] 只在用户明确再次授权后，先复验纯数据合成夹具、格式兼容与目标窗口识别，不触实际制作工程。
- [ ] 将分支验收记录、宿主/插件版本矩阵、未来合并条件写明；待独立可复现实机证据再判断发布。
- [ ] 保持 transport guard、文件原件/版本回退边界；未知接口需明确失败，不自动改宿主。
- [ ] 禁止在本仓复制私人模型、真实演唱工程、精确乐谱、录音和凭据。

## 本轮独立复验（2026-12-31）

本轮未执行音乐、文件工具或宿主测试。最新远端 codex/piapro-split 树保留原有 Piapro 源与测试路径，并新增 cubase-mcp/ 子工程及 README.en.md；新增子工程仅确认目录存在，绝不借用其测试结果。根部说明文件及依赖锁存在变更，未下载新内容或宣称最新版实机通过。
