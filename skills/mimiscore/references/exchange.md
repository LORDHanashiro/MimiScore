# 分声部递交与返工

先按[分工约定](team.md)留首答，再发依赖版本。主写各交自己的文件，协调员收件，总监裁决，合稿员只合并确认的版本。

**下例是前期提案。** 拍点图 `grid` 与吉他草稿 `gtr` 共用一张清单。进入[正式分轨](crew.md)后，使用 `crew-parts` 生成的另一张清单，只含母稿轨。两个清单分别留底，不能互引 `inputs`。两者都按下文规则续版或修复退件。

## 先约定录音与岗位

协调员保管工作区内的 `private/round01.json`。这里举一个吉他提案依赖拍点图的例子。替换尖括号内的值。原录用指定文件的 SHA-256 小写十六进制，可在 PowerShell 用 `(Get-FileHash -LiteralPath "$w/ref.wav" -Algorithm SHA256).Hash.ToLowerInvariant()` 取得。

~~~json
{
  "run": "take1",
  "recording": "<原录指纹>",
  "owners": {"grid":"T", "gtr":"G"},
  "requires": {"grid":[], "gtr":["grid"]}
}
~~~

- 每个任务一位主写，另设质检任务时也要给它自己的版本和所核对的输入。run 和任务代号用文字、数字、下划线或短横线。换原录另起一轮。
- 每人只在分到的 `exchange/<run>/<task>/` 顶层交 `.json` 递交单。每版的实际文件用新名字，直接放在本任务的 `data/` 下。规格、私人笔记、清单和报告放在任务目录外。路径从工作区起算，可用 `folders` 按任务指定各自的相对目录，不能互相嵌套。禁用链接、上级目录和运行环境目录。
- `requires` 列出各任务当前必须核对的全部依赖。省略时程序只知道单据声明过的依赖。首稿若压根没提到一份输入，须靠清单才能检出。无论有无清单要求，已经引用的任务不能在修订中悄悄移除。

## 先交拍点，再交吉他

T 写好拍点图数据文件后，用 `T/grid1.json` 说明交什么、下一步听哪里。G 收到拍点图和对应单据后，复核了同一版，再填 `G/gtr1.json`。异议编号对应实际文件中的原录位置、证据和备选解释。

~~~json
{"run":"take1","recording":"<原录指纹>","task":"grid","author":"T","rev":1,
 "next":"请吉他和鼓分别核第八小节弱起"}
~~~

~~~json
{"run":"take1","recording":"<原录指纹>","task":"gtr","author":"G","rev":1,
 "inputs":{"grid":{"rev":1,"recordHash":"<拍点图第一单的 recordHash>"}},
 "dissent":["bend-08"],"next":"复听第八小节推弦的到位拍点与鼓的关系"}
~~~

在技能目录运行。各人只执行自己负责的命令，最后一条由协调员执行。每份单及报告都用新文件名。

~~~powershell
.\mimiscore.ps1 $w exchange-send T/grid1.json exchange/take1/grid/data/map1.json exchange/take1/grid/r1.json
.\mimiscore.ps1 $w exchange-send G/gtr1.json exchange/take1/gtr/data/part1.json exchange/take1/gtr/r1.json
.\mimiscore.ps1 $w exchange-check private/round01.json checks/review01.json
~~~

递交单用 `payloadHash` 记录实际数据文件的字节 SHA-256。`recordHash` 绑定整单内容，包括任务、修订、输入、下一步和数据指纹。检查报告另记单据本身的字节指纹 `sha256`。传递原文件，勿用编辑器重排字段或换行。

## 判读与接班

- 协调员逐一核 `selected` 内的文件和 `next`。检查失败时整批 `selected` 为空，按 `errors` 和 `received` 的相对路径查件。即使最新一单读不出，也不采用老版本。停笔后再查一次，接班者在合稿前用同一清单重查。
- **续作时保留上一份合格报告**，把各项 `selected` 的 `rev` 和 `recordHash` 抄入下一份清单的 `pins`，例如 `{"gtr":{"rev":1,"recordHash":"<吉他第一单的 recordHash>"}}`。旧锚点必须仍在，允许后续版本。没有外部留底时，程序无法知道一整份最新单据曾经存在又被删掉。
- 拍点图变更后，吉他要核整句和相邻声部，必要时改稿。即使听后维持原判断，也另交 `rev: 2`，加 `previous` 填吉他第一单的 `recordHash`，并把 `inputs.grid` 更新到复核过的第二版。历史依赖仍须能回查，当前提案必须引用对方最新版。若要反向审查吉他，另开复核任务，避免互相等待最新稿。
- `unresolved` 汇集历版及可读退件中的异议编号。不能用新版删掉异议。总监把处理理由和复听结果记入[逐句复核](phrases.md)，交接检查不代为销项。

## 坏单和同号冲突怎样修

先保留坏单和失败报告。单据完整而音乐有误，照常递进一版。若第二单断写、交错轮次或同号冲突，需要替换这个位置，按以下方式处理。

1. 主写另建数据和单据文件，例如 `r2b.json`。修订号仍为 2，`previous` 填第一单的 `recordHash`，另加 `"replaces":{"exchange/take1/gtr/r2.json":"<坏单实测 sha256>"}`。同号有多份时每份都列入，不能覆盖原件。
2. 总监核对文件、听回改动并另存清单。给清单加以下 `returns` 字段，逐个绑定退件和修复单。仅单方声明、退件消失、指纹变化或修复单缺失都会拦下。已封存的合格单若损坏，优先从备份恢复原字节，不能撤销既有留底来强行通过。

~~~json
{"returns":{"exchange/take1/gtr/r2.json":{
  "sha256":"<失败报告 received 下该单的 sha256>",
  "repair":"<r2b.json 的 recordHash>",
  "reason":"第二单断写，已核第八小节推弦并重交"
}}}
~~~

3. 用新清单和新报告名重新检查。所有操作都只读已有递交件。此处的 `ok` 仅说明所列任务的文件与版本一致。程序不读取原录核实名单上的指纹，不鉴定作者身份、独立性、音乐判断或文件内部的完整性，也不改母稿。
