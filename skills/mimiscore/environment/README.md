# Windows x64 安装与自检

**完整扒谱必须使用能直接听音频、看图像的多模态 AI。** 本页只安装本地工具。`setup`、`doctor` 和 `demo` 均不验证当前 AI 的音频或图像输入能力。运行示例和从已确认母稿重新导出无需 AI。

从技能根目录打开 64 位 Windows PowerShell 5.1 或 PowerShell 7。建议把工作区放在短路径、普通本地磁盘上，安装目录可只读。系统需要自带的 `tar.exe`、`expand.exe` 和 Windows Installer 的数据读取接口。无需预装 Python、Node、商业软件、显卡驱动或配置 API 密钥。建议至少留出 4 GiB，歌曲和导出另计。

```powershell
$w = Join-Path $HOME '练习 乐队'
.\mimiscore.ps1 $w setup
.\mimiscore.ps1 $w doctor
```

首次联网安装只由 `setup` 或完整的 `demo A 新目录`、`demo B 新目录` 启动。安装前会先核对练习参数和输出位置。`setup` 只接受一个可选参数 `--offline`，`doctor` 不接受其他参数。练习可加 `--until 02_audio` 暂停。续跑时去掉 `--until 02_audio`，用相同练习和目录加 `--resume`。续跑不会自动联网安装。需要离线试用或恢复环境时，先运行 `.\mimiscore.ps1 $w setup --offline`，失败就停。

空缓存下载 **14 件，约 297.7 MiB**。界面先列每件用途、体积和落盘位置，再从 [Windows 锁定清单](windows-x64.lock.json) 中的 HTTPS 来源下载。独立 Python 和科学计算库处理音频，FFmpeg 解码，mido 读写 MIDI，Node 和 alphaTab 处理 GP，MuseScore 用于制版，PyMuPDF 核对 PDF。基础路线只需 CPU，不下载模型、上传歌曲或修改系统 PATH。上述自检只读 MuseScore 文件，不启动桌面程序。后续实际制版时，桌面软件可能自行维护用户日志和偏好。

## 断网、迁移和修复

- 下载先写入工作区的 `.bt\cache\*.part`，逐件核长度和 SHA-256，再原子替换正式缓存。失败最多尝试三次。网络恢复后重跑 `setup`，保留完整件，受损件或半件整件重新下载。
- 已通过检查的运行环境可再次使用。已有确认母稿及全部依赖时，本地制谱和合成回听无需联网。在线听写、外部链接和在线服务仍需各自条件。
- 换目录或换机后，将已核对来源的同版 `.bt\cache` 拷到新工作区同名位置，运行 `.\mimiscore.ps1 ".\新工作区" setup --offline`。安装程序会重新校验每个文件，不信任旧绝对路径。空缓存且无环境时，会列出待联网补齐的组件。
- `doctor` 只读检查活动环境，无须保留下载缓存。安装损坏时运行 `setup`，它会在新目录构建，成功后才原子更新 `.bt\runtime.json`。若缺少磁盘空间、遇到路径过长或脚本受策略限制，先检查提示，换用短路径或获准执行本地脚本的环境。
- 清理临时文件时保留 `.bt\tmp` 目录。若整个目录已被清掉，普通命令和 `doctor` 会提示修复。运行 `.\mimiscore.ps1 $w setup --offline`，其余组件完整时会直接补回临时目录，无须缓存或重新下载。若同名位置被文件、链接或联接点占用，先保留原件并核实工作区。
- 警告缺少微软雅黑时，核对中文谱名、歌词、注释，必要时按系统支持选择有对应字形的字体。程序不安装系统字体。内置中文和拉丁字形取自 PyMuPDF，乐谱字形取决于 MuseScore。实际排版仍须逐页检查。
- 升级前保留旧工具目录和数据备份。升级或回退时，从目标版本运行 `setup`。已验的相同文件会复用。关闭任务后可移出不再使用的 `.bt\r开头的版本目录` 和残留 `.part`，保留当前 `runtime.json` 指向的目录。卸载时先确认工作区，保留所有歌曲、母稿和结果，仅移出工具目录和相应工作区的 `.bt`。要保留离线重建能力，另存同版缓存。

## 直接调用和维护

```powershell
.\environment\setup.ps1 -Workspace ".\练习 乐队"
.\environment\setup.ps1 -Workspace ".\练习 乐队" -Check
.\environment\setup.ps1 -Workspace ".\练习 乐队" -Offline
```

`-Check` 优先，只核验活动版本和执行内存自检。无网络请求，不新建工作区，不安装或修复。运行时四个键是 `python`、`node`、`node_path`、`musescore`，均为当前工作区绝对路径。底层用 `python.exe -I -B -X utf8`，不要在运行时目录写入缓存或安装包。安装失败以 PowerShell 异常结束。

版本、来源、字节数、哈希和许可摘要见锁定清单。程序仅下载验证后的独立运行包，Python wheel 限定直接解包的平铺格式，Node 仅取可执行文件和许可，MuseScore 仅解包 MSI 内的 CAB 和文件表，不执行 MSI 安装动作。升级依赖时先复核来源、许可、二进制架构和包布局，再在干净目录重测。清单 `installed` 按子树给出 SHA-256 的 Base64 值。相对文件名用反斜杠、按序数排序，每行由路径、竖线和文件 SHA-256 的 Base64 值组成，整表以 UTF-8、LF 结尾。不要用本机被修改的文件覆盖发行校验值。

锁定清单的许可字段供定位，第三方组件及其字体、FFmpeg 和库保留原有条款。PyMuPDF 提供 AGPL 或商业许可，内置 FFmpeg 的许可可用 `-L` 查看。轻量工具包不内含上述安装包、运行时、模型或系统字体。转发环境或缓存前须另行核对各组件及所含资源的许可。
