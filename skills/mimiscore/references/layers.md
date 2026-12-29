# 从原混追到乐手

先盲记完整乐句，再合并[逐段听记](coverage.tsv)。对易漏的层、不同意见和反例，先从原录登记发现，再对谱填去向。记录首次发现者、实际听到的动作、进入与收束、竞争解释和能推翻初判的依据。没有对应音符也要留行。相同演法可按句合并，换乐手、换技法或再现有变化时分行。无需把整张谱抄进表里。

- **钢琴与弦乐**　抓钢琴击键间隙，听有无另一起音、持续中换音、逆向接句或独立收尾。先比较混响、齐奏和另一个声部，勿据音色补写人数。确有叠奏就保留两组动作和对应音色，哪怕同音同拍。检查双手能否同时顾及、分区或叠音是否可行、何时换音色。确有困难再增补。仅写“弦乐缩编”的钢琴动作不能交作独立弦乐。
- **吉他与贝斯**　跟低音和鼓数出连续的拨、闷、放、停。对照最像闷音的一次普通短奏。能辨音高且掌根抑振用 `palmMute`，闷击无确定音高用 `dead`，普通断奏点用 `staccato`，没有这三种标记用 `plain`，包括只写短时值、短 gate 的实音。休止不添闷击。掌闷兼断奏按掌闷登记，另核断奏点。只见短尾、底鼓重击或叉头都不能替人判断。

## 私有登记

以下在装好环境的[工作区](commands.md)用练习 A 演示文件关联。示例文字仅供测试。实际制作改用原混 WAV 的字节指纹，保留独立初答，不能拿试奏代替原录。

~~~powershell
.\mimiscore.ps1 $w sample A layerA.json
.\mimiscore.ps1 $w preview layerA.json layerTake
$ref = 'layerTake/02_audio/wav/mix.wav'
$sha = (Get-FileHash -LiteralPath (Join-Path $w $ref) -Algorithm SHA256).Hash.ToLowerInvariant()
@"
{"recording":"$sha","layers":[
  {"id":"p1","owner":"K","role":"piano","span":[4.3,6.3],"observation":"和弦一击后渐弱","alternative":"弦乐持续","route":"written","part":"keys","ids":["A-055","A-056"]},
  {"id":"pm1","owner":"G","role":"guitar","span":[8.3,9.2],"observation":"低弦三次短促起音，音高可辨","alternative":"只有手指收音","route":"written","part":"bed","ids":["A-114","A-115","A-116"],"technique":"palmMute"}
]}
"@ | Out-File -LiteralPath (Join-Path $w 'layerNotes.json') -Encoding utf8 -NoClobber
.\mimiscore.ps1 $w layers $ref layerA.json layerNotes.json layerCheck.json
~~~

- `id` 是唯一发现编号。`owner` 填跟进成员代号。[完整协作](crew.md)只接受主写、组长或专项的代号，未必是最后演奏者。`observation` 记原录证据，`alternative` 记另一种解释。顶层可加 `master` 指定本版 audit.sha。`span` 用原录秒数，含起不含止，须覆盖所引动作的起点。跨线持续音只引原 ID 一次。
- `role` 用 piano、strings、guitar、bass、keys、voice、drums 或 other。钢琴和弦乐均由 keys 轨承接，分别检查零起算 GM 0–5 和 40–45、48–51。已知具体音色可加 `program` 精确核对，其他键盘音色用 other 并填 program。泛称 keys 不区分音色。吉他和贝斯落谱填 `technique`。
- `route` 用 written 表示独立保留，reduced 表示乐手缩编，两者都填轨号 `part` 和动作 `ids`。missing 表示漏写，rejected 表示有依据排除，均不挂动作。open 表示待判，可挂试排动作。open 和 rejected 允许 unknown。除 written 外均写 `reason`，说明取舍、反证或下一步复听办法。

## 看结果

先处理 errors，再核 unresolved 中的缺失、缩编、未决与候选。ok 只表示所填关联无结构错误，未登记的层仍可能漏写。按 owners 和 parts 交叉复听，sharedKeys 列同一键盘手兼轨，另核手位、分区与切换。报告的 observed 供核拍位与记号。修订另存，沿用稳定编号。

losses 提示载体限制。内部 WAV 键盘共用音色，MIDI 不传掌闷控制，闷击仍发占位音。按动作 ID 复核 GP 报告和 MusicXML 的音色号（后者加一）、P.M. 范围、弦品、叉头、断奏点与跨线延续。另看总分谱实际 PDF，听独轨及合奏，分开记 GP8、试排和用户验收。layers 不读取这些成品，各载体均标未测。
