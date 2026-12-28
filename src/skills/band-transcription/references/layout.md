# 按乐手制版

先导出一次 `layout`，在 `04_print/pages.json` 里找到乐手实际跨页的位置，再把调整写入 bt/1 母稿顶层可选的 `layout`。每份谱独立配置。`full` 对应总谱，其他键必须与轨道 id 完全一致。改配置后用新工作号重排。

以下片段适用于至少五个完整小节且含 `lead` 轨道的练习曲。第 2 小节后换行，第 3 小节后尽量避开翻页，第 4 小节后另起一页，演奏前把这两页并排展开。

```json
{
  "layout": {
    "full": {"measureSpacing": 1.35},
    "lead": {
      "staffMm": 7.0,
      "lineAfter": [2],
      "avoidTurnAfter": [3],
      "spreadAfter": [4],
      "minTurnSeconds": 1.5,
      "minTabGapMm": 0.4
    }
  }
}
```

所有 `After` 数组填印刷小节号，指该小节**结束后**的分界。开头不完全小节为 0，第一完整小节为 1。数组内只能填互异整数，不能越界或选末小节。缺省数组为空。

| 字段 | 用法与范围 |
| --- | --- |
| `staffMm` | 五线谱上、下线的目标距离，4–8 mm。分谱默认 7.25 mm，总谱依谱表数试排，通常从 6 mm 起。小谱幅须实读。 |
| `measureSpacing` | MuseScore 横向疏密系数，0.75–3。总谱幅大于 5.5 mm 时默认 1.3，其余默认 1.5。想精确调整一行容纳的小节，配合 `lineAfter` 再测。 |
| `lineAfter` | 强制换行，碰到换页同时满足换行。 |
| `pageAfter` | 强制另起一页。谱面实际容量有限，仍可能有其他自动分页。 |
| `spreadAfter` | 强制换页并登记相邻两页需要并排预展。按实际装订和设备安排，不会自动拼成一张纸。 |
| `avoidTurnAfter` | 优先避开的换页位置。不能与 `pageAfter`、`spreadAfter` 冲突。实际避不开时列进 `avoid_conflicts`，需改版或另做翻页安排。 |
| `minTurnSeconds` | 翻页初筛阈值，0–60 秒，默认 0.5。低于阈值或无空隙会标 `short_window`。跨页持音计零，不因回听门限缩短。 |
| `minTabGapMm` | TAB 延音括号间距初筛阈值，0–10 mm，默认 0.35。低于阈值时列页码与位置供复查。可调整换行或疏密再排。 |

字段拼写、类型、范围和硬性分页冲突有误时拒绝制版。若转换器未落实指定换行或分页也会报错。断行、翻页和疏密作用于 PDF 制版副本，MusicXML 保留谱幅、音符和谱表，其他软件打开时可以重新排版。

## 核对输出

检查 `legato` 下的 `xml_pairs`、`native_labels` 与 `visible_actions`。制版副本在对应 TAB 拍位加 H、P 提示，和弦可合并为带弦号的一个标签。逐页的 `visible_legato` 记录了动作 ID 和可见区域。正文校验对比发布前后并逐小节查谱线，不能替代每个音符的人工校读。`zero_turns` 列出未预展且无空隙的换页，仍须联系上下句复读。

1. 在 `scores` 下按谱件查 `layout`、`staff_mm`、`variant` 和 `pages`。分谱会视容量试排，比较整行移页和按小节寻找休止后的实际 PDF。孤节会尝试和前行重新分配。检查 `single_bar_systems` 中的小节号、`single_bar_pages` 中的页号及 `split_pickups` 中疑似与下句分行的声乐弱起。密集段单节占行可能合理。
2. 查看 `turns` 中的相邻小节、`before_s`、`after_s`、`held`、`rest_s`、`spread` 与 `plan`。长休止后也要原速试找下一句。翻页阈值只用于筛查，无法认定真人可翻。
3. 含 TAB 的谱页查看 `tab_gap`。记录可识别的矢量括号曲线数、同线相邻闭括号到开括号的抽测数、最窄距离与 `review`。坐标从纸张左上角量，单位毫米。负数表示估计有交叠。汇总的 `tab_review_pages` 方便定位。该方法依赖 MuseScore 输出的曲线和 FreeSans 数字，不能覆盖不同高度的和弦括号、普通数字与括号、其他字体或所有碰撞。未抽到一对时 `tightest` 为空。
4. 在 `xml` 里核对 `keyboard` 左右手动作数、`staccato`、`legato`、`drum_attacks`。键盘显式 `hand` 优先，缺省 MIDI 60 以下归左。鼓件同击异时值按手脚分声部，MusicXML 按原长核对。原生软件中的听感与符号显示另行确认。最后按[出版与翻页](print.md)查纸谱、设备和实际演奏。
