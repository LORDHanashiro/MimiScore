# 外谱、取源、分轨与修订

在技能目录按[命令表](commands.md)先 setup。下列四个命令和查看帮助不会自动安装。原件只读，输出另存。确认版本与权限后按[检索与审核](research.md)登记工程，收齐首答再审谱。收到可信本地录音即可用 analyze。

**先选定整轮使用的原混。** 原件与 `analyze` 生成的 `reference.wav` 分别记来源、声道和指纹，见 `analysis.json` 的 `sourceSha256`、`decodedSha256`。若需使用解码副本，先对原件核起点、时长和声道。示例中的 `ref.wav` 代表所选文件。crew、layers、followup 和 blind 全程用同一份字节，不能中途改用另一份。

## 只读预审

~~~powershell
.\mimiscore.ps1 $w inspect-score inputs/reference.gp review/gp.json --offset 0.35
.\mimiscore.ps1 $w inspect-score inputs/reference.mid review/midi.json
~~~

只给本地副本。GP 系列最多 16 MiB，MIDI 最多 1 MiB。旧 GP 格式解析可能失败。每份报告留指纹、轨道、拍号与速度等，检查调弦、空拍与锚点。offset 是对方第零秒落在本次原录的秒数，可为负数。先找首个共同实音，再检查段落交界和末段。单个偏移不能修正变速、删节、反复或前奏长度差异。没有新起音的小节可能仍有延音。分别登记每个声部能采用的区间及反例，预审不自动写进母稿。

## 取得指定公开单视频（可选）

仅在用户授权、具备相应权利且站点允许的情况下用。$url 只填指定的公开 HTTPS 单视频网址，$tool 是已核验来源和版本的本机 yt-dlp.exe 绝对路径，不能使用随参考工程附送的可执行文件。

~~~powershell
.\mimiscore.ps1 $w fetch $url input01 --tool $tool
~~~

仅支持 YouTube 常规 watch、youtu.be 和 B 站普通 BV 单视频。保留必要视频 ID，去除附加参数。禁用个人配置、登录信息、插件和 JS 引擎。仅取可直接取得的 HTTPS 音频，单件上限 256 MiB，取源进程超时 600 秒。B 站回执可能缺 availability，必须先人工确认公开状态，downloaded 只表明取得文件。核对 source.json、result.json、真实题名、发布者、版本和首尾，再把 result.json 指定的音频交给 analyze。无法确认公开、需要认证或 JS、取源失败时保留现场，改用有权使用的本地录音。不会下载整个列表。这个入口不会去网上搜谱。

## 本地四分轨（可选）

默认轻量版不安装 Torch、下载权重或自动启用 GPU。需要进一步区分鼓、贝斯、人声和其余伴奏，且已有受信任的隔离 Python 环境时再用。$python 指明 python.exe 本机绝对路径，环境需有相互匹配的 torch 和 torchaudio（本次 CPU 试验为 2.8.0），另需 NumPy、SoundFile。$weights 指向已核验来源和散列的 hdemucs_high 四源 state_dict。不要加载外谱夹带的模型。

~~~powershell
.\mimiscore.ps1 $w stems analysis01/reference.wav stems01 --python $python --weights $weights --device cpu
~~~

输入为 analyze 输出的 44.1 kHz 立体声 WAV，最多 90 分钟。显式指定 cuda 需要可用的 GPU 环境。输出 drums、bass、other、vocals 四轨与 stems.json。核对长度、哈希和设备，回到原混核实真实起音和叠录。other 仍混有不同乐器。分离泄漏和残响不能当作新声部。

## 复听与验收

~~~powershell
.\mimiscore.ps1 $w relisten prev.json next.json review/all.json
.\mimiscore.ps1 $w relisten prev.json next.json review/voice.json --part voice --bars 2 4
.\mimiscore.ps1 $w relisten prev.json next.json review/one.json --action note17
~~~

先保留完整报告，再按实际轨道 ID、小节或动作 ID 另存筛选结果。小节按 clock.json 从 1 计，含弱起。两版任一侧匹配就包括移位、改派、增加或删除的动作。windows 是原录秒数的并集，前后各留两秒，按真实乐句扩展。版面与标题单独看 changedRootFields。全局音量、渲染器更新、前后混响和其他联动另查。文件哈希改变时不能沿用旧答卷。

正常和 --plain 各听整句、声部和合奏。主唱核连续同音换字、一字多音、慢起音与独立重唱。看 PCM 的音高、过零和实际发声时长，峰值无法排除直流故障。核 MIDI 速度、拍号和动作起止、GP 与 MusicXML 的手别和奏法、每个鼓件的真实敲击、实际页面。各自写出验证范围。对照推弦起始弦品、方向、目标、到位、保持与回落。确认音乐时始终以指定录音和独立实听为准。
