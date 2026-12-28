# Windows 本地操作

rc.5 在生成时检查每个格式。MIDI 回读核对通道状态、音色、起止和人声目标。WAV 核对每个写盘样本、发声窗、显式声像，以及条件合适的清晰人声稳态窗。复音下某窗有声音不能证明每一个音都听得见。MusicXML 仅接受工具自身的输出子集。check-gp 遇到乐器模板、静音等宿主相关的元数据变化时会返回 reviewRequired 和非零退出码，另看 warnings 与 GP8 实机，保留失败记录。verify 仅复核封存指纹。

新歌先按[外谱、取源、分轨、版本复听](inputs.md)准备材料。按[翻页与谱面参数](layout.md)对付翻页过急或 TAB 拥挤。

PowerShell 在本技能目录执行。将工作区设为安装目录外自有普通空目录。相对数据路径全部从工作区起算。只运行可信来源的脚本与运行环境。首装需要联网约 298 MiB，至少留出 4 GiB 以及歌曲空间。程序不需要商业软件或 API 密钥。不要把插件目录、其他人的缓存或来历不明的 .bt 当作工作区。

~~~powershell
$w = Join-Path $HOME 'Band Work'
.\bt.ps1 $w setup
.\bt.ps1 $w doctor
.\bt.ps1 $w demo A take01
.\bt.ps1 $w verify take01
.\bt.ps1 $w players take01 players01.zip
~~~

- demo B take02 可以检查变拍、弱起、换调弦和伴唱。demo 自动包含环境初始化。setup --offline 只用完整本地缓存。doctor 只读检查已装环境。不自动升级组件。
- analyze 文件路径 "版本说明" 分析目录。音频应为可信的普通本地音频。reference.wav 为 44.1 kHz 双声道工作副本，分析波形 16 kHz，harmonic、percussive、side 为频谱分离的谐波、打击和侧向成分，不能代表真实独立的乐器。依据原件核声道。
- 以下为合成示例，首拍和小节数来自已知练习。换歌要先听再选，变速和弱起在时间图逐小节填写。suggest 只给主导频率参考，有时会跟到贝斯或泛音。严禁将单线自动当作多轨成品。

~~~powershell
.\bt.ps1 $w analyze take01/02_audio/wav/mix.wav 'Study A' analysis01
.\bt.ps1 $w grid Sketch grid.json --meter 4/4 --offset 0.35 --bars 5 --bpm 120
.\bt.ps1 $w suggest analysis01 grid.json hint.json --step 240
.\bt.ps1 $w audit hint.json
.\bt.ps1 $w sample A master01.json
.\bt.ps1 $w preview master01.json plain01 --plain
.\bt.ps1 $w preview master01.json mute01 --mute bass
.\bt.ps1 $w export master01.json take03 --until 02_audio
.\bt.ps1 $w status take03
.\bt.ps1 $w export master01.json take03 --resume
.\bt.ps1 $w compare master01.json take03/01_master/master.json
.\bt.ps1 $w layout master01.json layout01
.\bt.ps1 $w gp master01.json gp01
.\bt.ps1 $w check-gp master01.json gp01/03_gp/band.gp
~~~

- 真实任务必须写自己的母稿。audit 报结构、待核与可演奏性提醒，compare 按稳定 ID 指出增删改。不同返回非零。仅重排只走 layout。check-gp 可核本工具生成或经 GP8 另存的副本，忽略尾部的空唱词栏，按实际播放位置展开记录。会在工作区临时目录暂存报告，不改输入。仅验证已支持的结构范围，不能判定原生声音。convert 旧JSON 元数据JSON 新目录 适配旧式分轨表或分层动作表。元数据须有 title、artist、edition、transcriber、count、key、parts，parts 按原轨名给 name、kind。旧检测数据不具备缺失声部的真值。
- blind 新目录 原混.wav 候选1.wav 候选2.wav --start 0 --seconds 12。先只交 anonymous 下的 Q 切片，再交 R。每 16 秒切分，最多 300 秒，跨段请分轮重叠。reveal.json 单独保密。heard 盲听目录 原答.txt 记录.json 保存原答和映射，不可听时加 --missing。bind 记录.json 候选.wav 只核指纹及区间。
- status 和 verify 不补写，缺件或外部改动后须保留原版并另起新目录。--resume 仅复用完整、同指纹的阶段。目录旁 .bt-work- 开头的是失败现场。完整技术封存的标志是 complete.json 且 verify 通过，音乐判断仍须另签。工作区外的输入可用绝对路径，所有输出必须留在工作区。
- 导出后核对 01_master、02_audio/wav、03_gp、04_print。players 从完整导出提取谱、GP、合奏、分轨和解压后可用的本地播放页。请勿发出未经许可的谱件。
