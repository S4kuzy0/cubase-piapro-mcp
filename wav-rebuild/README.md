# 从 WAV 重建可编辑的电子乐段

输入一段立体声或单声道 WAV，可得到 Lead、Bass、Pad 的 MIDI 与 Vital 音色，以及 Kick、Clap、Hats 的 MIDI、单击采样和 SFZ 映射。转录和音色拟合都在本机运行。最适合从第一拍开始、速度稳定的器乐片段。

## 转换和导入

在此目录用 Windows x64、Python 3.12 和下述本地资源运行。先复制 `settings.example.json` 为 `settings.local.json`，把路径改为绝对路径。

```powershell
python -m pip install -r requirements.txt
python rebuild.py "drop.wav" --config settings.local.json
```

省略 WAV 参数会弹出选文件窗口。已知速度时可以追加 `--bpm 138`。每次转换创建新目录，失败的转换保留 `INCOMPLETE` 标记。自动速度由底鼓间距估算，节拍不足时采用 120 BPM。

1. 打开新 Cubase 工程，按输出的 `Cubase 导入.md` 设置工程速度。
2. 将 `Cubase` 内的 MIDI Loop 逐个拖到第 1 小节的空白轨道区域。每个文件携带该轨 MIDI 与乐器状态。首次安装 Vital 后先在插件管理器扫描，确认在 VST Instruments 中出现。
3. 双击乐段编辑音符、和弦或鼓点。打开 Vital 修改波表、包络、滤波、延迟和混响。鼓采样器使用输出目录中 `Drums` 的 SFZ 与 WAV，移动目录后要重新指定路径。
4. 用 Cubase 保存为原生 CPR。在其他 DAW 中可导入 `Arrangement.mid`，按轨加载对应的 `.vital` 或 `.sfz`。

## 本地依赖

- 分离使用隔离环境中的 PyTorch、SoundFile、SciPy 和 Demucs，模型仓库须能通过 `get_model("htdemucs", repo=...)` 离线加载。支持官方 Demucs 或 audio-separator 提供的兼容实现。[Demucs](https://github.com/facebookresearch/demucs)
- 转谱需要 Basic Pitch 的 ICASSP 2022 ONNX 模型 `nmp.onnx`。程序核验模型 SHA-256。Lead 和 Bass 单音解码，Pad 允许最多四声部。[Basic Pitch 模型](https://github.com/spotify/basic-pitch/tree/main/basic_pitch/saved_models/icassp_2022)
- 音色拟合使用 Vita 合成引擎。生成 Cubase 可直接实例化的旋律轨时，配置已安装的 Windows Vital VST3。已验证版本为 1.6.4。[Vita](https://github.com/DBraun/Vita) · [Vital](https://vital.audio/)
- MIDI Loop 输出需要安装本仓库 0.5.5 的 Python 环境，以及由 Cubase 原生导出、能被桥接工具读取的 sfizz-multi 乐器模板。鼓轨需要 sfizz VST3。省略 `sfizz_template` 时仍可输出普通 MIDI、鼓组与 Vital 预设。[模板导出步骤](../docs/cubase-midi-loop-workflow.md) · [sfizz](https://github.com/sfztools/sfizz)

## 验证和适用范围

```powershell
python check_bundle.py "output-directory" --config settings.local.json
```

此命令对照标准 MIDI 与 MIDI Loop 的音高、位置、时值、力度和通道，重载乐器状态并渲染 `Preview/VST3 Mix.wav`。旋律另测移调和延长音符。离线鼓声使用同包的双声道 sfizz 读取相同采样状态；Cubase 工程使用 sfizz-multi。宿主播放须另行在保存并重开的工程中验证。

每个旋律音色由分轨频谱估计波表，再搜索包络、滤波、叠音和少量延迟、混响参数。末段音符留作评估；短片段没有可用前段音符时会使用全部音符，并报告零个留出音符。成品混音中的乐器叠加会造成串音、漏音和误检，尤其影响密集和弦与高频鼓。当前每轨使用一个音色，工程采用固定速度。拟合结果不能唯一确定制作人使用的预设、自动化或母带效果链。
