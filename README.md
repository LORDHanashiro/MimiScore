# BandTranscriber

**Windows x64 · 1.0.0-rc.5 · 候选版**

BandTranscriber 是一套在本地工作的乐队扒谱工具和 Codex Skill。先听指定版本的录音，分清乐手的动作，再把校订过的母稿导出为多轨 Guitar Pro、MusicXML、MIDI、A4 总谱与分谱，以及可回听的合奏和独轨 WAV。吉他和贝斯同时提供五线谱和 TAB。

这份仓库保留了 rc.5 的完整源文件。新用户可以先用随附的原创练习检查环境、谱面和音频。真实歌曲的听写、声部分配和演奏判断仍需逐段核对原录。

## 运行原创示例

下载仓库并解压，或克隆后在仓库根目录打开 PowerShell。选择一个独立、未使用的工作区。首次运行会联网下载约 298 MiB 的基础组件，并在工作区内校验和安装。请先阅读[环境与下载说明](src/skills/band-transcription/environment/README.md)。

~~~powershell
$bt = '.\src\skills\band-transcription\bt.ps1'
$work = Join-Path $HOME 'Band Work'
& $bt $work demo A 'Study-A'
& $bt $work verify 'Study-A'
& $bt $work players 'Study-A' 'Players-A.zip'
~~~

解压工作区中的 `Players-A.zip`，打开其中的 `index.html` 查看谱面和回听。再次导出请换新目录，保留已有版本与人工修订。

## 使用与维护

| 任务 | 入口 |
| --- | --- |
| 安装、升级和回退 | [使用说明](src/README.md) |
| 让 Codex 进行听写或复核 | [Skill](src/skills/band-transcription/SKILL.md) · [新曲试用](src/TRIAL.md) |
| 编辑演奏信息 | [母稿格式](src/skills/band-transcription/references/score.md) · [命令表](src/skills/band-transcription/references/commands.md) |
| 处理换页和双谱表 | [按乐手制版](src/skills/band-transcription/references/layout.md) |
| 从同一源码重建 Windows、Plugin 和 Source 三个包 | [在 src 目录运行测试和构建](src/MAINTAIN.md) |

## 已知限制

- 变速段的换气与换手提示可能有偏差。特定混合时值和通道使用密集的输入可能被拒绝。
- 部分额外的演奏指令、隐藏文字、局部缺失的品号或被其他声部掩盖的漏音仍可能避开检查。请回读实际文件、看最终 PDF 并分轨试听。
- `verify` 核对封存完整性。是否符合原录、GP8 原生播放效果、打印与翻页条件需要单独确认。

## 内容与使用边界

仓库只含工程源码、文档、原创练习生成逻辑和测试。第三方工具只列出获取地址、版本和校验信息。录音、外部谱件、音色、模型、运行库和实际项目档案均未收录。

当前未指定开源许可证。依赖和可选工具的说明见[来源与分发边界](src/NOTICES.md)。请将自己的录音、谱件、凭据和缓存保存在仓库之外。
