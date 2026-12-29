# MimiScore 1.1.1 · Local maintenance / 本地维护

[English](#english) · [简体中文](#简体中文)

## English

The [MimiScore Personal Non-Commercial License 1.0](LICENSE) allows private changes for personal, non-commercial use. Keep modified builds private. You may share the complete, unmodified original package for free with all notices intact. Commercial use, including paid services and score sales, is prohibited. The source is public under a license outside the OSI open source definition. Follow the [third-party licenses](NOTICES.md) separately. Check rights to music, recordings and outputs independently.

For each bug, write a small case with a clear expected result and a counterexample that changes one condition. Calculate timings independently, parse controllers and notes separately, and examine rendered pixels. Inject failures to verify that incomplete runs cannot pass final checks. Use original exercises for regression tests. Keep private trials and restricted references in their own workspaces.

Work from the root of a trusted source package. Track only the files allowed by `release.py`. Keep recordings, API settings, logs, caches and test outputs outside the repository. Choose a separate empty workspace.

### Test and build

Follow [the setup instructions](README.md) and run `setup` and `doctor`. For PDF titles and credits, provide a local Chinese font that permits embedding. Run these PowerShell commands from the source root. Use fresh test and build directories on each run.

~~~powershell
$w = Join-Path $HOME 'MimiScore Work'
$rt = Get-Content -Raw -Encoding UTF8 -LiteralPath "$w/.bt/runtime.json" | ConvertFrom-Json
$env:BT_NODE = $rt.node
$env:NODE_PATH = $rt.node_path
$env:BT_MUSESCORE = $rt.musescore
$env:BT_WORK = $w
$env:TEMP = $env:TMP = $env:TMPDIR = "$w/.bt/tmp"
$env:BT_TEST_OUTPUT = "$w/tests01"
New-Item -ItemType Directory -Path $env:BT_TEST_OUTPUT
& $rt.python -I -B -X utf8 -m unittest discover -v -s tests -p 'test_*.py'
& $rt.python -I -B -X utf8 release.py "$w/build01"
~~~

### Release checks

- Build with the Python 3.11 standard library. Keep timestamps, entry order, storage method, file modes, source bytes and line endings stable. Check `.gitattributes`. Rebuild from an extracted Source ZIP in a separate directory and compare all three archives, `inventory.json` and `SHA256SUMS.txt`.
- The Windows ZIP contains the tools and Skill. The plugin places them under `plugins/mimiscore` and adds marketplace and compatibility manifests. The source package also includes tests, the builder and this guide. Check paths, private data, credentials, links, the license and notices in each package. Review each new file before adding it to the allowlist.
- Synchronize `plugin.json`, `skills/mimiscore/scripts/band/pipeline.py` and the first line of `README.md`. The builder accepts `X.Y.Z` and `X.Y.Z-rc.N`. The `local` and `candidate` labels indicate build type only. Track publication and approval separately.
- Version 1.1.1 replaces PyMuPDF with pypdf 7.4.2, pypdfium2 5.16.1 and fontTools 4.69.1. Setup downloads about 286.5 MiB and uses about 881 MiB of disk space. Verify dependency sources, licenses, paths and hashes. Test a fresh online install, an empty offline cache and a complete offline cache separately. Verify Chinese titles and credits. Confirm that masking a printed glyph before or after publication causes the check to fail even when the PDF still contains the text.
- Run paired valid and invalid inputs and the entire suite, including bends. Listen to the mix and each track. Check sustained chords and individual string attacks in A, pickups and vowel ties in B. Withhold examples, annotations and solutions from independent listeners. Evaluate bend discovery by ear, positive and negative cases, propagation of curves and native playback separately.
- Run `demo A take01 --until 02_audio` and resume from a new process with `demo A take01 --resume`. Manual changes must stop recovery. Change one input character or action and export to a new directory, then run `compare` and `verify`. Repeat from the plugin and Windows ZIP. Store rehearsal packages outside the export directory. On separate copies, alter one file or remove a required file and edit the stage receipt to match. Verify that both attempts to resume fail. Test upgrades, rollback and data loss away from production.
- For schema changes, add a migration and a report of lost fields. Preserve the original tables and sources. Retest audio, MIDI, GP, XML and PDF for changes to meter, tuning, playing actions or part assignments. When changing only engraving, run `layout` and verify unchanged master and WAV hashes.
- Porting requires a new bootstrapper and resource manifest. Recheck fonts, headless engraving, host loading, decoding, rebuilding from a master, clean installation and recovery. Current support covers Windows x64.

---

## 简体中文

[MimiScore Personal Non-Commercial License 1.0](LICENSE) 允许个人免费用于非商业用途，可私下修改供自己使用。修改后的版本请自行保留。仅可免费分享保留所有声明的完整未改原包。禁止商用，包括有偿服务、售谱等。源码公开，不属于 OSI 定义的开源软件。[第三方组件](NOTICES.md)各自适用其许可。音乐、录音和导出物的相关权利需另行核实。

修复缺陷先写一个有明确预期的短例和只改变一个条件的反例。对照独立手算的秒数、另行解析的控制器和音符、最终可见的像素。不可把导出器自身展开的事件直接当成独立答案。除正常样例外还应在封存前注入故障，确认错误能阻止封存。回归使用原创数据，私有试用及受限参考只读保留在各自工作区。

在源码包的首层工作，用 Git 追踪列入 release.py 白名单的文本。不要把歌曲、API 配置、日志、安装缓存或测试输出放在仓库。工作区另选空目录，勿在非可信仓库运行脚本。

在源码包顶层打开 PowerShell，按上方[测试与构建命令](#test-and-build)运行。先按 README 完成 `setup` 和 `doctor`，每次使用新的测试和构建目录。

1.1.1 用 pypdf 7.4.2、pypdfium2 5.16.1 和 fontTools 4.69.1 替换 PyMuPDF。首次安装约需下载 286.5 MiB，安装后环境约占 881 MiB。PDF 标题和署名需要本地可嵌入的中文字体。核对首页中文显示。分别在制版前后遮挡字形，即使 PDF 仍保留对应文字，检查也应失败。

构建只用 Python 3.11 标准库。使用固定时间、目录顺序、存储方式和文件模式。保持相同源码字节及换行符，对比 SHA256SUMS.txt 与 inventory.json。Windows ZIP 是轻量工具与技能。插件将相同文件装入 plugins/mimiscore，增加本地市场及兼容清单。源码另加测试、构建器与本说明。构建前检查文件名、私有路径、常见密钥和链接。逐包核对许可与声明。仍须逐个确认新文本无私有内容，再显式更新清单。

- 版本须同步 plugin.json、skills/mimiscore/scripts/band/pipeline.py 和 README.md 首行。构建器接受 X.Y.Z 和 X.Y.Z-rc.N。清单的 local 表示本地构建，candidate 表示预发布编号。两者均不表示已上线或完成验收。更新依赖时核来源、授权和布局，重测清单哈希、冷装和断网。首次联网、空缓存断网、完整缓存断网分别测试。检查 `.gitattributes` 保留原始字节。将 Source ZIP 解压到另一个目录，重新构建并比对三个 ZIP、inventory.json 和 SHA256SUMS.txt。
- 先跑成对正确与错误输入，再核 A、B 合奏和单轨。例 A 关注持续和弦与分弦回拨，例 B 关注弱起和连元音。独立听者不能看到样例、注释和题解。推弦首听发现、正反例、曲线传播和原生实机分开验收。全量运行测试，不排除推弦。
- 跑 demo A take01 --until 02_audio，再从新进程运行 demo A take01 --resume。人工改件须中止。将输入改一个字或一个动作，另出目录并 compare、verify。按安装说明从插件和 ZIP 分别跑同题。排练包必须放在导出目录之外。在副本中改动一个文件、删掉一个必交件并同步修改阶段回执，分别确认恢复被拒。不要在用户生产环境做升级、回退或删件试验。
- 变更数据架构时加迁移器和字段损失报告，保留原始表与来源。改变节拍、调弦、动作或分工需回归试听、MIDI、GP、XML、PDF。制版独改用 layout 并确认之前母稿及 WAV 指纹不变。
- 跨平台移植先替换引导器和资源清单，复查字体与无窗口制版，再测本地宿主加载、解码、母稿回建、冷装和故障恢复。当前不承诺其他平台。
