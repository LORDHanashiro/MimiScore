# Windows 本地操作

**完整扒谱必须使用能直接听音频、看图像的多模态 AI。** 按[技能说明](../SKILL.md)确认当前会话的能力。安装检查、样例导出和文件校验都不能证明 AI 已实听或目检。

从技能目录打开 PowerShell。`$w` 选安装目录外自有的本地空目录。相对数据路径从 `$w` 起算，外部输入可用绝对路径。输出留在工作区内，避开 `.bt` 和封存目录。不要使用来历不明的脚本、运行环境或缓存。

## 安装和练习

首次安装联网约 286.5 MiB，至少留 4 GiB 加歌曲空间。无需商业软件或 API 密钥。离线迁移和修复见[安装说明](../environment/README.md)。

~~~powershell
$w = Join-Path $HOME 'MimiScore Work'
.\mimiscore.ps1 $w setup
.\mimiscore.ps1 $w doctor
.\mimiscore.ps1 $w demo A take01
.\mimiscore.ps1 $w verify take01
.\mimiscore.ps1 $w players take01 players01.zip
~~~

新建练习的 `demo` 可自动初始化环境。`--resume` 不自动安装。`demo B take02` 可查变拍、弱起、调弦和伴唱。`doctor` 只读检查。已有完整缓存可用 `setup --offline` 重建。

下例接练习 A。首拍和小节数只适用这段练习。`suggest` 只给单线提示，可能跟到贝斯或泛音。`sample A` 另生成练习母稿。

~~~powershell
.\mimiscore.ps1 $w analyze take01/02_audio/wav/mix.wav 'Study A' analysis01
.\mimiscore.ps1 $w grid Sketch grid.json --meter 4/4 --offset 0.35 --bars 5 --bpm 120
.\mimiscore.ps1 $w suggest analysis01 grid.json hint.json --step 240
.\mimiscore.ps1 $w audit hint.json
.\mimiscore.ps1 $w sample A master01.json
.\mimiscore.ps1 $w preview master01.json plain01 --plain
.\mimiscore.ps1 $w preview master01.json mute01 --mute bass
.\mimiscore.ps1 $w export master01.json take03 --until 02_audio
.\mimiscore.ps1 $w status take03
.\mimiscore.ps1 $w export master01.json take03 --resume
.\mimiscore.ps1 $w compare master01.json take03/01_master/master.json
.\mimiscore.ps1 $w layout master01.json layout01
.\mimiscore.ps1 $w gp master01.json gp01
.\mimiscore.ps1 $w check-gp master01.json gp01/03_gp/band.gp
~~~

## 新歌

1. 确认版本后按[检索规则](research.md)找资料。先[独立听原混](hearing.md)再审外谱。取源、分轨、复听见[输入](inputs.md)。按[协作命令](crew.md)核人手、首答、交接和[原始层](layers.md)。
2. `analyze 文件路径 "版本说明" 分析目录` 生成 44.1 kHz 双声道 `reference.wav`。16 kHz 的 harmonic、percussive、side 分别是谐波、打击、侧向参考，不能单独鉴定乐器。声道以原件为准。可选模型见[外部观察](observations.md)。
3. 另写[本曲母稿](score.md)，弱起和速度按小节填写。`audit` 提示结构、待核动作与演奏风险。`preview --plain` 用于关微调回听。`--mute` 按事件的 `source` 静音，同一轨可有多种来源。`compare` 按稳定 ID 查增删改，发现差异返回非零。只改版面用 [layout](layout.md)。
4. `blind 新目录 原混.wav 候选1.wav 候选2.wav --start 0 --seconds 12` 创建私有题包，每题最多 300 秒。按[两轮听审](panel.md)依次用 panel-q、panel-r、panel-result。只交当轮 `send` 内文件。旧 `heard` 仅留单轮记录，缺听加 `--missing`。`bind` 只核候选。异议用 [followup](phrases.md)。

## 复核与恢复

- `sample.hash`、`audit.sha`、`verify.input` 是 JSON 内容指纹，按键名排序、紧凑编码、ASCII 转义。`check-gp.input.sha256` 核实际字节，空格和换行都会影响它。
- 生成时回读 MIDI 的通道、音色、起止和人声目标。WAV 查写盘样本、发声窗、显式声像和可测的人声稳态。复音窗有声不能证明每个音都可听。MusicXML 只核工具输出的子集。
- `check-gp` 用母稿核生成或 GP8 另存的副本，忽略尾部空唱词栏。静音、音量或错音问题可能直接失败。乐器模板变化、往复推弦等需复查时看 `reviewRequired` 和 `warnings`，保留非零结果。无 GP8 时另核 GPIF、AlphaTab 调度、纸面和内部回听，原生项写未测。
- `status` 查进度。续跑时去掉 `--until` 及阶段名，加 `--resume`，其他参数不变。只能复用完整且指纹相同的阶段。已有文件缺失或改动时保留现场，另起新目录。旁边 `.bt-work-` 开头的是未完成阶段。
- `complete.json` 和 `verify` 通过只说明当前模式技术封存完整。`verify` 传递已有 GP 提示，不重做格式检查或听审。仅完整 `export` 可用 `players` 打包总分谱、GP、合奏、分轨和本地播放页。交付前另核[验收范围](session.md)与分享权限。
- `convert 旧JSON 元数据JSON 新目录` 只适配旧分轨表或分层动作表。元数据要有 title、artist、edition、transcriber、count、key、parts。parts 按原轨名给 name、kind。旧检测数据不能证明缺失声部。
