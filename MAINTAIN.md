# MimiScore · 本地维护

修复缺陷先写一个有明确预期的短例和只改变一个条件的反例。对照独立手算的秒数、另行解析的控制器和音符、最终可见的像素。不可把导出器自身展开的事件直接当成独立答案。除正常样例外还应在封存前注入故障，确认错误能阻止封存。回归使用原创数据，私有试用及受限参考只读保留在各自工作区。

在源码包的首层工作，用 Git 追踪列入 release.py 白名单的文本。不要把歌曲、API 配置、日志、安装缓存或测试输出放在仓库。公开许可尚待权利人选择。工作区另选空目录，勿在非可信仓库运行脚本。所有命令用 PowerShell，先按 README 完成 setup 与 doctor。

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

构建只用 Python 3.11 标准库。使用固定时间、目录顺序、存储方式和文件模式。保持相同源码字节及换行符，对比 SHA256SUMS.txt 与 inventory.json。Windows ZIP 是轻量工具与技能。插件将相同文件装入 plugins/mimiscore，增加本地市场及兼容清单。源码另加测试、构建器与本说明。所有文件名、私有路径、常见密钥和链接在构建前检查。仍须逐个确认新文本无私有内容，再显式更新清单。

- 版本须同步 plugin.json、skills/mimiscore/scripts/band/pipeline.py 和 README.md 首行。构建器接受 X.Y.Z 和 X.Y.Z-rc.N。清单的 local 表示本地构建，candidate 表示预发布编号。两者均不表示已上线或完成验收。更新依赖时核来源、授权和布局，重测清单哈希、冷装和断网。首次联网和空缓存断网属于不同测试。检查 `.gitattributes` 保留原始字节。将 Source ZIP 解压到另一个目录，重新构建并比对三个 ZIP、inventory.json 和 SHA256SUMS.txt。
- 先跑成对正确与错误输入，再核 A、B 合奏和单轨。例 A 关注持续和弦与分弦回拨，例 B 关注弱起和连元音。独立听者不能看到样例、注释和题解。推弦首听发现、正反例、曲线传播和原生实机分开验收。全量运行测试，不排除推弦。
- 跑 demo A take01 --until 02_audio，再从新进程运行 demo A take01 --resume。人工改件须中止。将输入改一个字或一个动作，另出目录并 compare、verify。按安装说明从插件和 ZIP 分别跑同题。排练包必须放在导出目录之外。在副本中改动一个文件、删掉一个必交件并同步修改阶段回执，分别确认恢复被拒。不要在用户生产环境做升级、回退或删件试验。
- 变更数据架构时加迁移器和字段损失报告，保留原始表与来源。改变节拍、调弦、动作或分工需回归试听、MIDI、GP、XML、PDF。制版独改用 layout 并确认之前母稿及 WAV 指纹不变。
- 跨平台移植先替换引导器和资源清单，复查字体与无窗口制版，再测本地宿主加载、解码、母稿回建、冷装和故障恢复。当前不承诺其他平台。
