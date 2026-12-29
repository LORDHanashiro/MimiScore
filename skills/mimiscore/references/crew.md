# 协调员操作单

制作端先读[岗位分工](team.md)。在技能目录运行。`$w` 指向[装好环境的独立工作区](commands.md)。`ref.wav` 是本轮固定的原混文件。文本用 UTF-8，输出另存，失败保留现场。

**先核对实际人手。** 完整流程要求总监、协调、技术、资料、分析、合稿、回听、GP、制版各一人，每轨一位主写。所有成员的会话标识须互异。下例含六轨和两个自动建议的组长，共 17 个制作会话，独立听者另计。可分批派工。

单人、缺岗、兼岗、无法实听或只做局部任务时，按实际能力用 `audit`、[layers](layers.md)、[exchange-check](exchange.md) 和 [followup](phrases.md)。写清已核范围和缺项。听不到就停止音乐判断。不要虚设人员或首答。

## 1. 发首听卡

发卡前按[岗位要求](team.md)逐人确认输入能力。随制作组任务卡说明「本岗需直接听音频。若只能看文字、图像或分析数据，请报缺项并停在听写前。」独立听者另按[匿名听审](panel.md)交接。

~~~powershell
.\mimiscore.ps1 $w crew-init ref.wav plan.json R1 voice=voice lead=lead bed=rhythm bass=bass kit=drums keys=keys
~~~

- `R1` 标记本轮。按实听编制填写 `母稿轨号=职责`。职责可选 `voice harmony lead rhythm bass drums keys strings other`。轮次、成员和轨号用 1–63 个英文字母、数字、下划线或短横线，首位用字母或数字。避开 Windows 保留名和 `full`、`mix`、`score`。
- 核对 `plan.json` 建议名单。`id` 是成员代号。`parent` 是直接上级，省略时归总监。主写的 `owns` 只列一轨。`checks` 列额外复核的轨。每轨至少一位邻组复核者，须在主写的上下级关系之外。可增设 `section` 或 `specialist`。专项只给一个问题。

要拆分技术任务时，在生成卡之前向 `members` 加一个工位。示例为 `{"id":"tech1","role":"support","parent":"technical","ticket":"核实两份音频的时间起点。只交偏移、依据和复查命令。","session":""}`。每项任务另用一个代号。不要在工单写密钥或带登录参数的地址。

核定名单后再出卡。每人只领自己的卡、获准的输入和可写目录。原混首听者不看全表、拍点图或他人意见。总监已交首答的，保留原件。独立听审另用[中性题](panel.md)，不发岗位卡。

~~~powershell
.\mimiscore.ps1 $w crew-brief ref.wav plan.json cards
~~~

同一件乐器在四处的写法如下。

| 轨号 part | 主写 role | 母稿 kind | 原层 role |
|---|---|---|---|
| bed | rhythm | guitar | guitar |
| lead | lead | guitar | guitar |
| voice | voice | voice | voice |
| bg | harmony | voice | voice |
| kit | drums | drums | drums |
| bass | bass | bass | bass |
| keys | keys | keys | piano 或 keys |
| str | strings | keys | strings |

## 2. 留首答

每位成员填真实 `session`。总监、分析、组长、主写和专项人员各自独立听完整原混，先在本工位保存原话、时间和知情范围。收齐后再发统一时钟与外谱。

上述听者的 `first` 填一句首听判断和原答索引。可用 `claims` 按轨写具体判断，如 `{"bed":"12.0 至 14.2 秒，吉他与底鼓同时收住。原答 G2。" }`。复核表优先引用该轨判断，缺省引用 `first`，只填可披露内容。核对后另存为 `staff.json`。

~~~powershell
.\mimiscore.ps1 $w crew-lock ref.wav staff.json lock.json
~~~

私存 `lock.json` 和宿主任务记录。文件比对不能证明实际顺序。锁定后可在新版人员表中追加成员的 `dissent` 编号。人员、分工、首答或 `claims` 改变要另开一轮，按[接班单](session.md)承接历史异议和历次参与者名单。

## 3. 分轨递交

各主写先独立交[单轨原稿和动作](score.md)，另附原录秒数、时间图版本、原始证据、反例和未决编号。前期拍点图与草稿用[单独的递交清单](exchange.md)。合稿员保留原件，将确认的结果合成候选 `master.json`，先做 `audit`。

协调员从候选拆出各轨。正式 `batch/manifest.json` 的 `owners` 必须与锁定的母稿轨完全一致。`inputs` 和清单里的 `requires` 只能引用本批其他轨。不要加入拍点图任务 `grid`。另存拍点图来源，逐轨文件的 `clock` 绑定 `ppq`、`bars`、`offset` 和 `key`。

~~~powershell
.\mimiscore.ps1 $w crew-parts master.json staff.json batch
~~~

主写逐一核对原稿、原录、时钟、人工修订与候选轨。例如 `p3` 发现持音变成重拨，直接把异议编号、原句秒数和原答给总监，合稿员按裁决另出候选。复核无误后各自递交。节奏吉他在 `batch/spec/bed.json` 填 `next`、`dissent` 和实际依赖 `inputs`，执行下例。

~~~powershell
.\mimiscore.ps1 $w exchange-send batch/spec/bed.json batch/parts/bed/data/v1.json batch/parts/bed/r1.json
~~~

交齐后协调员核清单。合稿员按[原始层](layers.md)另交 `ledger.json`。层的 `owner` 只能填主写、组长或专项的成员代号。未确认的层也要记。协调员和邻岗每轨选一个有动作的代表句，优先选交接处、叠录争议或容易听错的反例。将该句放在本轨带动作的原层行之首。该行第一个动作是共同核对点。同音可能是叠录，若两岗重复登记，邻岗先听整句，保留反例交总监裁决。

~~~powershell
.\mimiscore.ps1 $w exchange-check batch/manifest.json intake.json
.\mimiscore.ps1 $w layers ref.wav master.json ledger.json trace.json
~~~

先处理 `errors`。检查通过也要读 `unresolved` 和 `losses`。清单、层记录和候选一致后再出表。

## 4. 交叉复核

~~~powershell
.\mimiscore.ps1 $w crew-stage ref.wav master.json staff.json lock.json batch/manifest.json ledger.json forms
~~~

1. 复核者先领 `forms/cues/本人代号.txt` 和原录。各自交听记。协调员保留原话和交回时间。这是制作组复听。
2. 收齐听记后，每人只领 `forms/本人代号.json`。`cue` 是原录区间，`anchor` 是共同核对点。`test.by` 和 `test.statement` 给出待核对象和判断。主写查直接上级。组长查主写和 `upper` 指定的上级。总监查主写。邻组单独复听。
3. `submit` 从 `forms` 的父目录起算。例如 `R1/forms/p3.json` 对应 `R1/reviews/p3.json`。协调员指定交件目录，只收答卷。异议直交 `dissentTo`。保留原表，只填下列项。

| 字段 | 填写要求 |
|---|---|
| span | 录音中的实听起止秒数。起点 ≤ anchor < 终点。请听完整句。另查空白段。 |
| observation | 写明听到的演奏动作和录音位置。 |
| counter | 说出另一种解释与核实结果。 |
| upcheck | 仅在表内有此项时填写。说明支持或推翻上级判断的原录依据。 |
| dissent | 异议编号数组。没有异议写 `[]`。另存原始问题，直接交总监。 |

`up` 是主写向上复核。`supervise` 是上级向下复听。`peer` 是相邻岗位互审。`specialist` 负责指定疑点。各自独立填表。每轨至少有一段共同覆盖的乐句。其余段落按[覆盖表](coverage.tsv)核对。输入、母稿或交接版本变更时重新出表，保留旧表。

## 5. 交总监

用同一母稿常规 `preview` 或 `export` 完整生成 `take1`，不加 `--plain` 或 `--mute`。制题人用 `take1/02_audio/wav/mix.wav` 和本轮原混组织[两轮听审](panel.md)，保存 `result01.json`。一次只核一份答卷和一个回放目录，其他听者或乐句另存报告。

~~~powershell
.\mimiscore.ps1 $w crew-check ref.wav master.json staff.json lock.json batch/manifest.json ledger.json reviews decision.json --answer result01.json --take take1
~~~

- 无合格独立答卷时同时省略 `--answer` 和 `--take`。前面材料齐全时会写 `blocked` 报告，再以退出码 3 抛错。保留记录，继续可做的工作。
- 退出码 2 通常是输入或执行错误。按 `missing` 补件、`extra` 另存多余件。退出码 3 看已写报告的 `errors` 或 `blockers`。PowerShell 遇到这两种退出码都会抛异常。
- 处理异议加 `--log issues.json`，实际改谱再加 `--before 旧母稿.json`。见[逐句复核](phrases.md)。`director-pending` 表示材料可交总监。仍要检查全曲覆盖、匿名条件、未决动作和各载体实物，单题不能签全曲。

## 6. 同一轮返工

1. 用 `crew-parts` 在新目录拆新版候选。需要递进的轨经主写复核后另名放回原任务的 `data`，按[修订链](exchange.md)续交，保留原 `folders` 和合格 `pins`。不要用新目录的初版清单重置历史。`clock` 改变时全轨重交。
2. 保留原层编号、负责人、区间、类别、观察和另一种解释。改判时在原行更新去向与理由，新发现另加一行。
3. 重新核清单、原层、复核表和实际回放。用新输出名，`crew-check` 加 `--previous decision.json` 指向上次报告。只适用于同一轮、同一份首答锁定记录。
