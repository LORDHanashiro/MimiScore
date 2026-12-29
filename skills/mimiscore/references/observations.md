# 外部观察、分歧与复听

在技能目录按[命令表](commands.md)先 setup。以下路径从工作区 $w 起算。外部结果只作观察，不从配置执行命令或替换母稿。先独立听完原混并保存曲式、和声、乐句、乐手与例外，再查看候选。原录要用同一个文件，重新编码、裁头或补静音后必须重新对齐。

## 两条可选入口

**已有转录结果。** 无需额外工具。接收 [BandScribe Windows 0.6.0](https://github.com/huanyinyueye/BandScribe/releases/tag/v0.6.0) 的完整本地 transcribe 目录，含 manifest.json、analysis.json、score.json、notes 下原始或量化前检测。确认来源可用，再用对应原始 WAV 或 FLAC。必须核实音频与时间范围。节目版本、删节、演奏者身份仍须听校。

~~~powershell
.\mimiscore.ps1 $w observe input/song.wav input/transcription review/observations.json
~~~

**已有受信便携程序和可用的模型。** 把官方 Windows x64 GPU 0.6.0 完整便携目录和已授权的缓存分别放在工作区 tools/BandScribe 和 tools/models。运行前自行核对整个官方归档与发行清单，切勿用外谱附带的程序。命令另核对 CLI、默认设置、注册表和所用权重或库。缓存相对路径与 SHA-256 见 [适配器](../scripts/band/bandscribe.py)。只用 HTDemucs 6s、Beat This!、ADTOF 和可选 Dettato。GPU 路线还需对应的 cuBLAS 两个 DLL 与兼容驱动。程序与模型均不随包，不代用户接受条款。ADTOF 模型标注非商用。此路径只对可信本机工具使用，不提供虚拟机隔离。

~~~powershell
.\mimiscore.ps1 $w bandscribe input/song.wav analysis/run01 --runtime tools/BandScribe --models tools/models
.\mimiscore.ps1 $w bandscribe input/song.wav analysis/run01 --resume
~~~

观察文件在 analysis/run01/observations.json。result 保存转录结果与分轨，private 含临时配置、日志与独立模型副本，禁止整体分享。耗时取决于本机；每个新运行号额外留出至少 2 GiB 加上音轨空间。只核鼓用 --drums-only，必要时另开目录测试 --drum-grid 1/16。自动与指定网格分别新跑分离可能有随机差异，做严格控制实验先对比原始鼓事件和分轨指纹。--resume 必须保留原来的鼓选项，重验输入、参数、适配器、观察文件与所用来源的指纹，只复用已完成的观察。中断后若 result 完整可用 observe 重新导入；否则保留现场另开运行号。不可把模型重新推理称为逐字节可复现。

以上都不可用时，直接用 analyze、grid、suggest、已授权的参考谱和听写，另见[输入](inputs.md)。基础功能不依赖外部模型。已导入观察可重复使用而不重新跑 GPU。

## 先查转换，再核母稿

~~~powershell
.\mimiscore.ps1 $w disputes input/song.wav review/observations.json review/drum-grid.json --layer raw_adtof_drums --ms 20
.\mimiscore.ps1 $w disputes input/song.wav review/observations.json review/bass.json --master draft/master.json --role bass
.\mimiscore.ps1 $w disputes input/song.wav review/observations.json review/all.json --master draft/master.json
.\mimiscore.ps1 $w preview draft/master.json takes/check01
.\mimiscore.ps1 $w listen-queue input/song.wav review/all.json review/listen01 --take takes/check01 --limit 8
~~~

- 层名用 observe 的 layers 输出。默认 written 按每小节实际拍点分段定位。无 --master 时，指定 raw 或 final 层对照 written，区别模型遗漏与记谱合并。同源检测结果无独立投票权。母稿用自己的 offset、弱起与速度图。
- --region 起秒 止秒 是录音时间左闭右开。--role 支持 voice、guitar、keys、bass、drums、other。默认同角色同音高起音 ±50 ms 内一对一，先最大配对数，再按起点距离与同刻收音差择优。每次发音只能用一次。两个同音或同时击打的鼓件都保留。未配对再列音高、鼓件、八度或同音再触发疑点。独立延音比较用观察时值的 20% 和 50 ms 中较大者作结束时间容差，鼓不判时值。参见 [mir_eval](https://mir-eval.readthedocs.io/latest/api/transcription.html) 的评价思路，本工具以秒和整数音高定位分歧，不给正确率。
- sections、调号与时间轴只作提示。`meter.conflicts` 依次列观察和母稿的拍号及时间，即使起音吻合也核重音分组。负秒弱起和跨段长音要扩窗，crossings 列起点前已有的发音。uncovered 可能是范围受限、休止或识别失败。只跑鼓不判其他声部漏音。多目标人声按一次发音，另核同音换字、一字多音与换气。吉他合并只用于定位，不据此签左右分工。
- 要复核短鼓句，可明确加 --region 1 4 --rhythm-tool tools/rhythm_audit.py（示例时间按实曲替换）。须另备 [kiri603 的 MIT 原版脚本](https://github.com/kiri603/To-Sheet-Music-Skill/blob/8776444b1ca002aa64790cf55868e6d985493cf1/scripts/rhythm_audit.py)及许可。先核固定字节指纹再隔离调用。限定双方都有起音的鼓片段，最多 60 秒。输出 upstreamRhythm，秒轴映射为一秒一单位。它只查相异的起音位置，不核同拍多音、鼓件和真实拍号；无独立速度锚点时即使无缺失也标 incomplete。
- `listen-queue` 供制作组选段，轮流取各声部的八度、重触和鼓件等疑点。查看 `queue.json` 的 `windows`，每窗 `items` 从零索引原分歧。`--take` 要求同母稿、完整封存且未静音。未给回放或回放未覆盖疑点时，`mode` 为 `reference-only`，仅有 `reference.wav`。
- `reference-and-take` 目录内的 `anonymous` 同时含 Q 和 R，**不能直接交给独立听者**。先核实际时长，必要时扩到完整乐句重新制题。按[两轮听审](panel.md)先发 Q、锁定原答再发 R，每次只交当轮 `send` 内文件。没有分歧也要检查覆盖范围，抽听不能代签全曲。
- 每个疑点另写处理记录，注明报告指纹、时间、动作 ID、原录证据、其他来源、判断、反例和仍待核处。不要原地编辑观察或排队文件。若实际修改音乐，先留新版母稿，再用 relisten 定位变化并重听。
