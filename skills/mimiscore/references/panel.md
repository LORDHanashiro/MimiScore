# 分两轮听审

**只把当轮 `send` 里的中性任务和 WAV 交给听者。** 这页、主对话、题包、上级目录、完整路径、旧谱、参考答案、对照映射和私有回执都留在制题端。使用已获授权的本地材料。脚本不启动会话、不上传、不代听。不能安全交付匿名文件时停止独立听审。

## 先选人，再出题

1. 选能实听的独立真人或能直接听音频的全新多模态 AI 会话，排除历次参与检索、制作、对照和审题者。听者说明宿主自动显示的内容。只支持文字和图像的会话不能担任听者。不要给盲听者发谱图。子代理即使关闭历史继承，也按知情复核处理。
2. 选完整乐句，兼顾争议处、一致处、稀疏段和同型句。核原混和候选来源、时间轴、实际区间、听感响度、声道和削顶。每题最多 300 秒，过长另做重叠题。每人每题用新目录。命令在技能目录执行，见[工作区设置](commands.md)。

示例比较两个候选。只比一版时，从第一条命令删去 `take02.wav`，最后用 `take01.wav` 做 `bind`。接[协作流程](crew.md)时，`ref.wav` 用锁定的原混，`take01.wav` 换成同一母稿常规全轨回放的实际路径，如 `take1/02_audio/wav/mix.wav`。

~~~powershell
.\mimiscore.ps1 $w blind packet01 ref.wav take01.wav take02.wav --start 8 --seconds 24
.\mimiscore.ps1 $w panel-q packet01 q01 L
~~~

3. 只交 `q01/send` 内的 `TASK.txt` 和 Q 切片。按片号和片内秒数收原话，保留异议、遮蔽、未听范围和不确定处。私存为 UTF-8 的 `first01.txt`，不改文字或换行。听不到就停，把原因写入 `missing01.txt`，可用 `heard packet01 missing01.txt missing01.json --missing` 登记。不能用频谱或读谱代答。

~~~powershell
.\mimiscore.ps1 $w panel-r packet01 q01 first01.txt r01 L
~~~

4. 命令成功后只交 `r01/send` 内的任务与 R 切片。各组随机编号，同组按片号顺序听。要求逐组对照 Q，指出漏、多、错和不能分辨处。各候选可能共同出错，相同内容不能用投票区分。答复原文另存 `second01.txt`。身份与知情记录写入私有 `identity01.json`。示例中的代号、会话标识和说明均须替换。

~~~json
{
  "listener": "L",
  "session": "fresh-31",
  "kind": "new-session",
  "participants": ["D", "thread-D", "V", "thread-V"],
  "isolated": true,
  "inherited": false,
  "informed": false,
  "audio": true,
  "context": "已逐项核对宿主提示，仅见通用操作说明、两次中性任务和各轮匿名切片。"
}
~~~

- `session` 填真实会话标识。独立真人用可核实的本次听审标识，`kind` 填 `human`。全新会话填 `new-session`，子代理填 `subagent`。两轮须为同一听者和会话。`participants` 填历次所有制作者、检索者及制题审题者的代号和实际会话标识。程序能查重合，名单完整性由制题人另核。勿填密钥、私密链接或额外身份资料。
- `isolated` 表示已逐项核对两轮可见内容和访问范围。`inherited` 记录是否继承了用户任务、历史或制作提示。`informed` 记录是否已知情或看到题解。`audio` 表示两轮都有实听。`context` 如实写清可见材料、事先接触及核对方式。不确定的声明用 `null`，不得照抄示例默认通过。共享文件系统下要写明访问条件，分目录不能证明物理隔离。

~~~powershell
.\mimiscore.ps1 $w panel-result packet01 q01 first01.txt r01 second01.txt identity01.json result01.json
~~~

先看 `result01.json` 的 `mode`、`panel.independent` 和 `panel.reasons`。命令成功也可能是知情复核或缺听记录。只有 `mode` 为 `reported` 才能运行下例，核对指定候选是否在题中。

~~~powershell
.\mimiscore.ps1 $w bind result01.json take02.wav
~~~

## 核查结果与取舍

- 两份原答都要另存于题包及两轮发题目录之外。任务原文不能充当答卷。忽略空白和换行后两答相同，只作待核记录。
- `team` 和 `crew-check` 核对两轮答卷时，用原录和本次指定的回放重建 Q 及对应的 R，核增益、长度、声道和每片完整 WAV 字节指纹。其余候选须另验。`panel-result` 本身只核所交题包、答卷和身份声明。
- 私存 `packet01` 和两轮 `receipt.json`。`panel-r` 用 `q01/commit.json` 锁定 Q、原答字节指纹、听者代号与该轮 R。不能重发。中断或换人另建新题，保留旧现场。失败时不发残留文件。已见 R 的听者不能再作本题盲听。
- `result01.json` 私存，含原文件名、映射、身份、首答 `panel.first` 和对比答复 `answer`。`panel.independent` 仅反映所交材料。缺听或无法确认实听时 `mode` 为 `unavailable`。旧 `heard` 和单独 `bind` 都不能签独立听审。
- 文件变化后重核。用 `panel-result` 另存新报告，对比 `recordHash`。指纹无法认证真实身份、隐瞒的提示、接收顺序或实际感知。录音时长、题目范围与实听范围分开记。单声道不签左右。
- 总监收齐判断后再揭晓。原录秒数约为题目起秒加片号乘 16，再加片内秒数。片号从 00 开始，每片最长 17 秒，重叠区只计一次。回原混核整句，把异议和取舍交回[分工与复核](team.md)。答卷 `decision` 维持 `pending`，音乐判断与用户验收另记。
