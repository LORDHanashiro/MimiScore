# BandTranscriber 1.0.0-rc.5

本版专修转换与校验。空扫奏沿用母音，显式 pan 优先，换速处按实际拍位收音和换音。新增的检查直接回读保存的 MIDI 与 WAV，核对 GP 内部指令、MusicXML 时钟、PDF 正文及击勾提示。出现不支持的输入会明确中止。详细约定见[演奏母稿](skills/band-transcription/references/score.md)。旧版 verify 仅核对旧版封存内容，若要采用本版检查，需在新目录从母稿重新导出。

Windows x64 本地候选版，面向能听音频、读写本地文件和运行 PowerShell 的 Codex 会话。**测试新歌请先读同目录的 [TRIAL.md](TRIAL.md)**。直接把 Windows ZIP 和录音交给新会话即可。工具能重建已校订母稿，自动分析只产生参考线。多轨听写、实际演奏判断和独立复听需要听者参与。

新歌确认版本后，AI 先上网检索他人现有工程，听过原混、保存初判后再逐份审谱。先说明可直接复用的声部和要补扒的段落。方法与记录表位于技能目录 references/research.md 和 references/references.tsv。检索依赖会话的联网能力，命令行不自动搜索或导入第三方工程。

## 快速体验

解压到可信的短路径。Windows 包或源码包从解压后的顶层文件夹打开 PowerShell。Plugin 包先进入 plugins/band-transcriber，或按下文在 Codex 安装。使用普通用户权限，选择本地空目录作为工作区。首次联网约 298 MiB，运行环境约 909 MiB，建议至少留出 4 GiB 再加上音频和谱件空间。无需安装全局 Python、Node 或 MuseScore。若系统限制脚本执行，遵循本机策略。不要运行来源不明的下载包。

~~~powershell
$bt = '.\skills\band-transcription\bt.ps1'
$w = Join-Path $HOME 'Band Work'
& $bt $w demo A '原创 甲'
& $bt $w doctor
& $bt $w verify '原创 甲'
& $bt $w players '原创 甲' '甲 排练.zip'
~~~

第一条命令按清单下载并逐项校验，依赖和缓存都在工作区 .bt。把最后生成的 ZIP 解压后打开 index.html。可听合奏和单轨，点击各标题打开对应 PDF。需要第二份练习时运行 `& $bt $w demo B '原创 乙'`。重复操作选新目录，避免覆盖已有版本。

| 完整导出目录 | 内容 |
|---|---|
| 01_master | 可编辑 master.json、拍位、动作来源、技术审查 |
| 02_audio | wav/mix.wav 与同起点的各轨 WAV，band.mid |
| 03_gp | band.gp 多轨及 GPIF、alphaTab 两层结构回读报告 |
| 04_print | 01_总谱、02_分谱、MusicXML 与 pages.json 逐页核验 |
| 根目录 | plan.json 与 complete.json，技术封存独立于音乐验收 |

## 从 Codex 使用

轻量包可以显式指定解压目录下的 skills/band-transcription/SKILL.md。仅收到插件时，从解压后的 Plugin 顶层目录执行以下命令。需要支持 plugin 子命令的 Codex CLI。插件安装会更改所选 Codex 配置，保留本地市场目录。试装可在独立 PowerShell 进程先将 CODEX_HOME 设为新建的空目录，退出后恢复。

~~~powershell
codex plugin marketplace add . --json
codex plugin add band-transcriber@band-local --json
codex plugin list --json
~~~

新会话显式请求「使用 $band-transcriber:band-transcription 先讨论这首歌的乐队编制，不动文件」。若宿主使用带命名空间的名称，请从技能选择器选取或提供 SKILL.md 绝对路径。实际调用脚本从 add 输出的 installedPath 下找 skills/band-transcription/bt.ps1。安装插件不会自动取得商业软件或听觉能力。

## 保存与恢复

在 GP8 另存后可用 `& $bt $w check-gp '原创 甲/01_master/master.json' '另存副本.gp'` 对照原母稿。程序展开共享音符记录，并忽略 GP8 在最后一个有字的歌词行后补的空行。本版将吉他推弦交给乐手。保留原标记，不自动校准。GP8 另存后的细小数值变化仍可能引起严格比较误报，请保留失败记录。

在工作区外单独保留安装包。已装环境运行 `& $bt $w setup --offline` 可从完整缓存修复。若断点在 demo A 的 02_audio 后，用原命令加 --resume。先用 status 查进度。verify 不修复缺件。旧版保留时，把修订后的母稿放到新路径后 export 到新目录。只改谱面用 layout。现场交接放在导出目录外。备份母稿、原件、证据、版本、运行清单和工具包。

升级先解压新包并换独立工作区，从已备份的母稿导出，验证后切换。回退直接用旧工具与旧工作区。插件移除用 `codex plugin remove band-transcriber@band-local`，再用 `codex plugin marketplace remove band-local`。移除之前核对当前 CODEX_HOME 和市场名。卸载轻量工具只需移走解压目录，确认工作区备份后可另行移走 .bt。用户歌曲和人工编辑不属于软件。

## 运行边界

- 仅 Windows x64。首次安装需要访问锁定来源，缓存完整后本地重建不需要在线模型。CPU 频谱分离提供谐波、打击、侧向参考，不能单独鉴定乐器。可选的单视频取源与四分轨需要另备可信工具，详情见 [可选输入与复核](skills/band-transcription/references/inputs.md)。没有从混音自动取得准确全谱的保证。
- MIDI 和 GP 从谱上零拍起，试听保留录音前导。内部电子音色只为听音符和动作。GP 使用兼容容器，原生 GP8 编辑与播放需另测。留意速度舍入、复杂曲线、歌声连音、同拍力度和钢琴分手。纸谱和 iPad 可用同份 A4 文件，逐页自动检查后仍要复核碰撞、翻页和实际可读性。
- 请在技能目录读 SKILL.md、references/commands.md、references/score.md 和 environment/README.md。首次获得的第三方资源清单见同目录的 environment/windows-x64.lock.json。发行边界见 NOTICES.md，源码包另含 MAINTAIN.md。
