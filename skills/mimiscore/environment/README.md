# MimiScore 1.1.1 · Windows x64 setup

[English](#english) · [简体中文](#简体中文)

## English

**Full transcription requires a multimodal AI that can hear audio and view images.** This guide installs the local tools. `setup`, `doctor` and `demo` cannot check your AI session's inputs. You can run exercises and rebuild an approved master without AI.

MimiScore's own software and Skill are free for personal, non-commercial use. Commercial use is prohibited. See the [license](../../../LICENSE) and [third-party notices](../../../NOTICES.md). Third-party components retain their own terms.

### Install and check

Use 64-bit Windows PowerShell 5.1 or PowerShell 7 on Windows x64. Start in the Skill folder containing `mimiscore.ps1`, one level above this guide. Choose a short, writable local workspace path without links or junctions. The Skill folder can be read-only.

- Allow at least **4 GiB** of free space, plus space for songs and exports. Windows must provide `tar.exe`, `expand.exe` and the Windows Installer database interface.
- For PDF output, use installed fonts that allow embedding and cover both Latin and Chinese characters, including the Chinese credit label. See the font checks below.
- The base workflow uses the CPU. It requires no existing Python or Node.js installation, commercial software, GPU driver or API key.

```powershell
$w = Join-Path $HOME 'Band practice'
.\mimiscore.ps1 $w setup
.\mimiscore.ps1 $w doctor
```

A fresh install downloads **16 files, about 286.5 MiB**, directly from the HTTPS sources in the [Windows manifest](windows-x64.lock.json). Setup lists missing items, their sizes, uses and the cache location. It leaves system PATH unchanged, downloads no models and uploads no songs.

Python and its scientific libraries process audio. FFmpeg decodes recordings, mido handles MIDI, and Node.js with alphaTab reads and writes Guitar Pro files. MuseScore engraves the score. pypdf adds headings, page numbers and bookmarks, fontTools prepares font subsets, and pypdfium2 renders pages for checks.

Only `setup` or a valid first `demo A new-folder` or `demo B new-folder` request can start an online installation. The launcher checks the exercise arguments and output location first. `setup` accepts only the optional `--offline` flag. `doctor` accepts no arguments and checks the active runtime without installing, repairing or downloading anything. It tests audio, MIDI and PDF operations in memory and checks the MuseScore files without launching the desktop app. Actual engraving may create logs and preferences.

To pause an exercise, add `--until 02_audio`. To resume, remove that option and add `--resume` with the same exercise and folder. Resume never triggers online setup. For offline use, run `.\mimiscore.ps1 $w setup --offline` first and stop if it fails.

### Troubleshooting and migration

- **Interrupted download.** Setup writes to `.bt\cache\*.part`, checks size and SHA-256, then replaces the cache entry atomically. It tries each download up to three times. Rerun `setup` after reconnecting. Verified files are reused. Incomplete or damaged downloads restart from the beginning.
- **Moving your own workspace.** Copy the verified `.bt\cache` for this version into the same location in the new workspace, then run `.\mimiscore.ps1 ".\New workspace" setup --offline`. Setup rechecks the required files and builds fresh absolute paths. If no runtime or cache is available, it lists the missing downloads. With an approved master and all dependencies in place, local score export and synthesized playback work offline. External links and online services require their own access.
- **Damaged installation.** `doctor` needs no cache. If a runtime file is missing or fails its hash check, run `setup`. It builds in a new directory and switches `.bt\runtime.json` atomically after verification. Check free space, path length and local script policies if setup fails.
- **Missing temporary folder.** Keep `.bt\tmp`. If it was removed, run `setup --offline`. An otherwise intact runtime can restore the folder without a cache. If a file, link or junction occupies that path, preserve it and check the workspace first.
- **Font warnings.** The installer checks for Microsoft YaHei and installs no system fonts. PDF headings and page numbers use static TrueType fonts from a fixed list, including Times New Roman, Arial, Microsoft YaHei and SimSun. The font must allow subsetting and have [`OS/2.fsType`](https://learn.microsoft.com/en-us/typography/opentype/spec/os2#fstype) equal to `0` or `8`. If no eligible font covers a character, export stops and lists its Unicode value. Check your licensed Windows fonts and language features. MuseScore handles notation fonts separately. Inspect titles, lyrics, credits and notation on every page.
- **Upgrades, rollback and removal.** Back up your data and keep the previous tools. Run `setup` from the desired version to reuse matching files. Once jobs have stopped, you may move aside inactive `.bt\r…` directories and leftover `.part` files. Keep the directory referenced by `runtime.json`. To uninstall, preserve songs, masters and results and remove only the tools and the selected workspace's `.bt` folder. Save the matching cache first for future offline installs.

### Direct commands and maintenance

```powershell
.\environment\setup.ps1 -Workspace ".\Band practice"
.\environment\setup.ps1 -Workspace ".\Band practice" -Check
.\environment\setup.ps1 -Workspace ".\Band practice" -Offline
```

`-Check` takes precedence and never creates a workspace. The runtime map holds absolute paths for `python`, `node`, `node_path` and `musescore`. Python runs with `-I -B -X utf8`. Keep caches and installers outside the active runtime directory. Setup errors raise PowerShell exceptions.

The manifest records URLs, versions, byte counts, SHA-256 values and license summaries. Setup extracts flat wheels directly, with one explicit exception for the fontTools `ttx.1` manual. It takes only `node.exe` and `LICENSE` from Node.js, unpacks alphaTab and reads the MuseScore MSI tables and CAB without running MSI install actions. Before upgrading a dependency, check its source, terms, architecture and package layout, then retest in a clean directory.

Each `installed` value is a Base64-encoded SHA-256 digest of a file list. Sort relative paths with backslashes in ordinal order. For each file, write the path, `|`, its Base64-encoded SHA-256 and an LF. Hash the complete UTF-8 list, including the final LF. Never replace release hashes with values from locally modified files.

The ZIPs omit third-party installers, runtimes, models, system fonts and caches. Review each component's terms before sharing a runtime or cache. For the FFmpeg build's license, run its executable with `-L`.

## 简体中文

**完整扒谱必须使用能直接听音频、看图像的多模态 AI。** 本页只安装本地工具。`setup`、`doctor` 和 `demo` 都无法验证当前 AI 会话的输入能力。运行练习和从已确认母稿重新导出无需 AI。

MimiScore 自有软件和 Skill 仅供个人非商业免费使用，禁止商业用途。详见[许可](../../../LICENSE)和[第三方声明](../../../NOTICES.md)。第三方组件各自沿用原许可。

### 安装与自检

在 Windows x64 上使用 64 位 Windows PowerShell 5.1 或 PowerShell 7。从本说明上一级、含 `mimiscore.ps1` 的技能根目录开始。工作区请选路径较短、可写的普通本地目录，避开链接和联接点。技能目录可只读。

- 建议至少留出 **4 GiB**，歌曲和导出另计。系统需自带 `tar.exe`、`expand.exe` 和 Windows Installer 的数据库读取接口。
- PDF 制版需要支持嵌入、能覆盖中英文字形的本机字体，包括中文署名标签。具体条件见下方字体检查说明。
- 基础流程只需 CPU。无需预装 Python、Node.js、商业软件或显卡驱动，也无需配置 API 密钥。

```powershell
$w = Join-Path $HOME '练习 乐队'
.\mimiscore.ps1 $w setup
.\mimiscore.ps1 $w doctor
```

首次安装且缓存为空时下载 **16 件，约 286.5 MiB**。安装程序先列出缺件、用途、体积和缓存位置，再从 [Windows 锁定清单](windows-x64.lock.json) 中的 HTTPS 来源直接下载。安装不修改系统 PATH，不下载模型，也不上传歌曲。

Python 和科学计算库处理音频，FFmpeg 解码，mido 读写 MIDI，Node.js 和 alphaTab 读写 Guitar Pro 文件。MuseScore 负责排谱，pypdf 添加页眉、页码和书签，fontTools 制作字体子集，pypdfium2 渲染页面供核验。

首次联网安装只由 `setup` 或参数完整的 `demo A 新目录`、`demo B 新目录` 启动。启动器会先核对练习参数和输出位置。`setup` 只接受一个可选参数 `--offline`。`doctor` 不接受其他参数，只检查活动环境，不安装、修复或下载。自检在内存中测试音频、MIDI 和 PDF 操作，只核对 MuseScore 文件，不启动桌面程序。后续实际制版时，桌面程序可能自行维护日志和偏好。

练习可加 `--until 02_audio` 暂停。续跑时去掉该参数，用相同练习和目录加 `--resume`。续跑不会自动联网安装。离线使用前先运行 `.\mimiscore.ps1 $w setup --offline`，失败就停。

### 断网、迁移和修复

- **下载中断。** 先写入 `.bt\cache\*.part`，核对字节数和 SHA-256 后原子替换正式缓存。每件最多尝试三次。网络恢复后重跑 `setup`，复用已验文件，受损件或半件整件重新下载。
- **迁移自己的工作区。** 把已核对来源的同版 `.bt\cache` 复制到新工作区同名位置，运行 `.\mimiscore.ps1 ".\新工作区" setup --offline`。程序会重验所需文件并重建绝对路径。无环境且缓存为空时会列出待下载项。已有确认母稿及全部依赖时，本地制谱和合成回听无需联网。外部链接和在线服务仍需各自的访问条件。
- **安装损坏。** `doctor` 不需要下载缓存。运行时缺件或哈希校验失败时执行 `setup`，它会在新目录构建，核验成功后才原子更新 `.bt\runtime.json`。如遇失败，先检查可用空间、路径长度和本机脚本策略。
- **临时目录缺失。** 请保留 `.bt\tmp`。若已清掉，执行 `setup --offline`。其余组件完整时无需缓存即可补回该目录。若同名位置被文件、链接或联接点占用，先保留原件并核实工作区。
- **字体警告。** 安装程序检查微软雅黑是否存在，不安装系统字体。PDF 页眉和页码从固定候选中选择静态 TrueType 字体，包括 Times New Roman、Arial、微软雅黑、宋体。字体须允许制作子集，且 [`OS/2.fsType`](https://learn.microsoft.com/en-us/typography/opentype/spec/os2#fstype) 为 `0` 或 `8`。若找不到可嵌入的字形，导出会停止并列出相应 Unicode 码位。请核对已授权的 Windows 字体和语言功能。谱面字体由 MuseScore 另行处理。逐页检查谱名、歌词、署名和记谱符号。
- **升级、回退和卸载。** 先备份数据并保留旧工具。切换版本时从目标版本运行 `setup`，相同的已验文件会复用。关闭任务后可移出不再使用的 `.bt\r…` 版本目录和残留的 `.part` 文件，保留 `runtime.json` 指向的目录。卸载前确认工作区，保留歌曲、母稿和结果，仅移出工具目录和对应工作区的 `.bt`。需要离线重建时先另存同版缓存。

### 直接调用和维护

```powershell
.\environment\setup.ps1 -Workspace ".\练习 乐队"
.\environment\setup.ps1 -Workspace ".\练习 乐队" -Check
.\environment\setup.ps1 -Workspace ".\练习 乐队" -Offline
```

`-Check` 优先，不新建工作区。运行时配置中的 `python`、`node`、`node_path`、`musescore` 都是当前工作区绝对路径。底层用 `python.exe -I -B -X utf8`。不要在活动运行时目录存放缓存或安装包。安装失败会抛出 PowerShell 异常。

锁定清单记录来源网址、版本、字节数、SHA-256 和许可摘要。Python wheel 直接按平铺格式解包，仅对 fontTools 的 `ttx.1` 手册单独处理。Node.js 只取 `node.exe` 和 `LICENSE`，alphaTab 直接解包。MuseScore 仅读取 MSI 数据表并解包 CAB，不执行 MSI 安装动作。升级依赖时先核对来源、许可、二进制架构和包布局，再在干净目录重测。

清单 `installed` 按子树记录文件列表 SHA-256 的 Base64 值。相对路径用反斜杠，按序数排序。每行依次写路径、`|`、文件 SHA-256 的 Base64 值和 LF。对整份 UTF-8 列表计算哈希，保留末尾 LF。不要用本机修改后的文件覆盖发行校验值。

轻量包不含第三方安装包、运行时、模型、系统字体或缓存。转发环境或缓存前须核对各组件及所含资源的许可。可对实际使用的 FFmpeg 程序运行 `-L` 查看构建条款。
