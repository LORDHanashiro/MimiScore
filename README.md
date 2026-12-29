# MimiScore 1.1.0

MimiScore 是一套用于乐队扒谱的 Codex Skill 和 Windows 本地工具。先听完整乐句，再按原录核对演奏动作。从同一份可编辑母稿生成多轨 Guitar Pro、MusicXML、MIDI、A4 总谱与分谱、合奏和分轨回听。吉他和贝斯同时提供五线谱与 TAB。

**开发环境与推荐配置**　开发者使用 Codex 中的 GPT-6.3 Astra 开发了 MimiScore。首次使用时，推荐在 Codex 中选择同款模型，以便沿用开发时的工作流程。其他模型尚未经过同等条件的对照测试。

**从录音完成全流程扒谱，必须使用能直接听音频、看图像的多模态 AI。** 请确认当前对话同时支持这两种输入。

- **听音频**　AI 要能直接听原混、分轨和合成回放，分辨弱起、延音、重新拨弦等差异。只会播放文件、读转写文字或看频谱都不够。
- **看图像**　AI 要能直接查看渲染后的谱页、TAB 和必要的频谱图。只读 MusicXML 或 PDF 提取的文字无法核对实际版面。

即使使用推荐模型，也请先确认当前会话能接收这两种输入。可用一小段无关的练习录音和一张练习谱图，让 AI 说出听到的乐句和看到的记谱细节。其他模型满足同样的能力要求也可使用。安装本包不会给模型增加这些能力。

本地工具适用 Windows x64。运行示例或从已确认母稿重新导出文件，无需多模态 AI。工具不会自动创建会话、上传录音或签署音乐验收。

## 选择入口

GitHub 用户请在 Releases 的 v1.1.0 中选一个 ZIP。用 `Get-FileHash -Algorithm SHA256` 计算下载文件的哈希，与同版 `SHA256SUMS.txt` 逐项核对。校验清单只覆盖下列三个发行包。

| 下载文件 | 用途 |
|---|---|
| `MimiScore-Windows-1.1.0.zip` | 首次体验。解压后按下方命令运行，或将本地 Skill 交给 Codex |
| `MimiScore-Plugin-1.1.0.zip` | 安装 Codex 本地插件 `mimiscore@mimiscore-local` |
| `MimiScore-Source-1.1.0.zip` | 开发、测试和复现构建。与本次提交的源码一致 |

| 任务 | 从这里开始 |
|---|---|
| 第一次试用 | 选 Windows ZIP，按下方命令跑一段原创练习 |
| 处理新歌 | 把录音、版本信息和[试用任务](TRIAL.md)交给新对话。只保留你同意的授权句 |
| 复听或修订 | [乐句复核](skills/mimiscore/references/phrases.md) · [母稿格式](skills/mimiscore/references/score.md) · [常用命令](skills/mimiscore/references/commands.md) |
| 多人协作 | [分工](skills/mimiscore/references/team.md) · [交接](skills/mimiscore/references/crew.md) · [独立听审](skills/mimiscore/references/panel.md) |
| 安装插件或维护源码 | Plugin ZIP 从市场根目录安装。Source ZIP 另含测试、release.py 和 MAINTAIN.md |

## 1.1.0 的变化

- 软件、插件和技能统一使用 MimiScore。技能标识为 `mimiscore`，命令入口为 `skills/mimiscore/mimiscore.ps1`。旧脚本可在同一目录使用兼容入口 `bt.ps1`。旧路径需要更新。
- 保留 `bt/1` 母稿格式、`.bt` 环境目录和原有署名。保留旧包和旧工作区。未完成的导出请用原构建续跑，即使版本号相同，工具指纹变化也需另开输出目录。
- 保留已有音乐算法、母稿格式和依赖版本。补齐闷击和掌根闷音的输入校验。修复交接退件跨版本回退，保留旧式分工记录中新登记的会话历史。
- 明确首次安装的触发条件。核对各包里的实际文档链接。恢复前检查缺件和意外写入。排练包校验成功后才写入目标名称。
- 分清制作组复听、独立听审和最终验收。完整协作要求每个核心岗位、主写和组长使用不同会话。人手不足时只记录实际完成的部分。
- 旧版 `verify` 记录只证明当时的封存。新版工具可以核对旧封存，应用新检查需从原母稿另开目录导出。不同版本不能混用断点。

## 快速体验

解压到可信的短路径。Windows 包或源码包从解压后的顶层文件夹打开 PowerShell。Plugin 包先进入 plugins/mimiscore，或按下文在 Codex 安装。使用普通用户权限，选择本地空目录作为工作区。首次联网约 298 MiB，运行环境约 909 MiB，建议至少留出 4 GiB 再加上音频和谱件空间。无需安装全局 Python、Node 或 MuseScore。若系统限制脚本执行，遵循本机策略。不要运行来源不明的下载包。

~~~powershell
$mimi = '.\skills\mimiscore\mimiscore.ps1'
$w = Join-Path $HOME 'MimiScore Work'
& $mimi $w demo A '原创 甲'
& $mimi $w doctor
& $mimi $w verify '原创 甲'
& $mimi $w players '原创 甲' '甲 排练.zip'
~~~

在空工作区，显式运行 `setup` 或首次运行有效的 `demo` 会按清单下载并逐项校验。环境保存在工作区的 `.bt` 下。其他命令要求先安装。把最后生成的 ZIP 解压后打开 index.html。可听合奏和单轨，点击各标题打开对应 PDF。需要第二份练习时运行 `& $mimi $w demo B '原创 乙'`。重跑选新目录。排练包和交接记录请保存在导出目录外。GP、PDF 和回听可能包含歌曲与署名，请先核实分享范围。

| 完整导出目录 | 内容 |
|---|---|
| 01_master | 可编辑 master.json、拍位、动作来源、技术审查 |
| 02_audio | wav/mix.wav 与同起点的各轨 WAV，band.mid |
| 03_gp | band.gp 多轨及 GPIF、alphaTab 两层结构回读报告 |
| 04_print | 01_总谱、02_分谱、MusicXML 与 pages.json 逐页核验 |
| 根目录 | plan.json 与 complete.json，技术封存独立于音乐验收 |

## 从 Codex 使用

轻量包可以显式指定解压目录下的 skills/mimiscore/SKILL.md。仅收到插件时，从解压后的 Plugin 顶层目录执行以下命令。需要支持 plugin 子命令的 Codex CLI。插件安装会更改所选 Codex 配置，保留本地市场目录。试装可在独立 PowerShell 进程先将 CODEX_HOME 设为新建的空目录，退出后恢复。

~~~powershell
codex plugin marketplace add . --json
codex plugin add mimiscore@mimiscore-local --json
codex plugin list --json
~~~

在新会话的技能选择器中选 **MimiScore**。独立技能用 `$mimiscore`，若插件显示命名空间则选 `$mimiscore:mimiscore`。也可以直接提供 SKILL.md 的绝对路径。可先试问「请用 MimiScore 确认你能直接听音频、看图像，再讨论这首歌的乐队编制，不动文件」。安装后的脚本位于 add 输出的 installedPath 下的 skills/mimiscore/mimiscore.ps1。商业软件需另备。

## 保存与恢复

已有断点时，使用创建断点的版本和原工作区。先运行 `& $mimi $w doctor`。如需离线修复，用 `& $mimi $w setup --offline`，失败就停。再用 `status` 核对输入和已完成阶段，续跑后用 `verify` 复验。下方三条示范命令只用于新练习，已有断点请跳过第一条。

在 GP8 另存后可用 `& $mimi $w check-gp '原创 甲/01_master/master.json' '另存副本.gp'` 对照原母稿。程序展开共享音符记录，并忽略 GP8 在最后一个有字的歌词行后补的空行。主动听写推弦，核起始弦品、目标、到位与回落，精细表情交乐手。对 GP8 另存的微小浮点偏差按谱面精度核对，保留失败记录。GP 合击每小节最多分两个鼓声部，同声部合击力度仍会合并。AlphaTab 的试听时值、力度与方向滑音可能有别于内部试听，核对 03_gp/report.json 的 playbackReview。

在工作区外单独保留安装包。已装环境运行 `& $mimi $w setup --offline` 可从完整缓存修复。若用 `--until` 主动暂停，先查进度。恢复时移除该参数，保留输入、输出和其他设置，添加 `--resume`。例如在新目录执行下面三条命令。

~~~powershell
& $mimi $w demo A '断点试验' --until 02_audio
& $mimi $w status '断点试验'
& $mimi $w demo A '断点试验' --resume
~~~

核对失败时保留现场，`verify` 不修复缺件。旧版保留时，把修订后的母稿放到新路径后 export 到新目录。只改谱面用 layout。现场交接放在导出目录外。备份母稿、原件、证据、版本、运行清单和工具包。

升级先解压新包并换独立工作区，从已备份的母稿导出，验证后切换。回退直接用旧工具与旧工作区。插件移除用 `codex plugin remove mimiscore@mimiscore-local`，再用 `codex plugin marketplace remove mimiscore-local`。移除之前核对当前 CODEX_HOME 和市场名。卸载轻量工具只需移走解压目录，确认工作区备份后可另行移走 .bt。用户歌曲和人工编辑不属于软件。

## 运行边界

- 仅 Windows x64。首次安装需要访问锁定来源，缓存完整后本地重建不需要在线模型。CPU 频谱分离提供谐波、打击、侧向参考，不能单独鉴定乐器。可选的单视频取源与四分轨需要另备可信工具，详情见 [可选输入与复核](skills/mimiscore/references/inputs.md)。没有从混音自动取得准确全谱的保证。
- MIDI 和 GP 从谱上零拍起，试听保留录音前导。内部电子音色只为听音符和动作。钢琴和弦乐即使指定不同的 MIDI 音色，内部 WAV 也共用键盘合成音色。GP 使用兼容容器，原生 GP8 编辑与播放需另测。留意速度舍入、复杂曲线、歌声连音、同拍力度和钢琴分手。纸谱和 iPad 可用同份 A4 文件，逐页自动检查后仍要复核碰撞、翻页和实际可读性。
- [技能入口](skills/mimiscore/SKILL.md) · [安装和离线修复](skills/mimiscore/environment/README.md)。首次获得的第三方资源清单见同目录的 environment/windows-x64.lock.json。发行边界见 NOTICES.md，源码包另含 MAINTAIN.md。
