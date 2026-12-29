# MimiScore 1.1.1 · Licensing and third-party notices

[English](#english) · [简体中文](#简体中文)

## English

**MimiScore's own software and Skill are free for personal, non-commercial use. Commercial use is prohibited.** The [MimiScore Personal Non-Commercial License 1.0](LICENSE) allows private modifications for personal, non-commercial use. For non-commercial purposes, you may share the complete, unmodified release free of charge. Keep the license, credits and notices intact. Third-party works remain under their own licenses. MimiScore's restrictions do not limit the rights those licenses grant.

The Windows, Plugin and Source ZIPs contain MimiScore's code, workflow, documentation and two original exercises. `fixtures.py` generates Glass Steps and Ferry Lights using oscillators, noise and envelopes, without external recordings, commercial instruments or sample libraries. The ZIPs include the installer and [Windows dependency manifest](skills/mimiscore/environment/windows-x64.lock.json). They omit third-party binaries, fonts, model weights and caches.

### What setup downloads

The manifest lists each component's source URL, version, size, SHA-256 and license summary. Check the original terms and bundled notices before sharing a runtime, cache or integrated build. MimiScore grants permission to share only its own material. Redistributing third-party binaries may require providing corresponding source, license texts and credits.

| Component | Use and terms |
|---|---|
| CPython and Node.js | Standalone Python build under PSF-2.0 and Node.js under MIT, each with additional third-party notices. |
| NumPy, SciPy and audio libraries | NumPy and SciPy use BSD-3-Clause and include other libraries. [SoundFile](https://github.com/bastibe/python-soundfile) uses BSD-3-Clause and loads a separate [libsndfile DLL under the LGPL](https://github.com/libsndfile/libsndfile/blob/master/COPYING). Preserve applicable rights to replace the library and debug modifications. |
| Supporting Python packages | typing-extensions uses PSF-2.0, cffi MIT-0, pycparser BSD-3-Clause, mido MIT and packaging Apache-2.0 or BSD-2-Clause. |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) and [FFmpeg](https://www.ffmpeg.org/doxygen/trunk/md_LICENSE.html) | The BSD-2-Clause Python wrapper locates the decoder. MimiScore runs it as a separate process. The pinned Windows wheel contains FFmpeg 9.0.2 under GPLv3 or later. Run that executable with `-L` for its terms. |
| [alphaTab 1.9.0 source](https://github.com/CoderLine/alphaTab/tree/v1.9.0) | © 2026 Daniel Kuschny and Contributors. Node loads alphaTab for Guitar Pro file handling under [MPL-2.0](https://www.mozilla.org/en-US/MPL/2.0/). Keep its notices and provide access to the corresponding covered source when redistributing the library. Its Bravura font and soundfont have separate OFL-1.1 and Apache-2.0 terms. See [alphaTab's attribution guidance](https://alphatab.net/docs/attribution) for scores rendered by alphaTab. |
| [MuseScore Studio](https://github.com/musescore/MuseScore#license) | Runs as a separate GPLv3 application for engraving and PDF export through its [command line](https://musescore.org/en/handbook/4/command-line-usage). Check licenses for individual fonts, sounds and other included resources. |
| [pypdf](https://github.com/py-pdf/pypdf/blob/main/LICENSE), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2#licensing) and [fontTools](https://github.com/fonttools/fonttools) | pypdf uses BSD-3-Clause. The pypdfium2 bindings use Apache-2.0 or BSD-3-Clause. Its documentation and examples use CC BY 4.0. PDFium and its dependencies have additional terms. Keep the wheel's `LICENSES` and `BUILD_LICENSES`. fontTools uses MIT and includes `LICENSE.external`. |

PDF headers and footers use subsets of eligible local TrueType fonts. [Document embedding](https://learn.microsoft.com/en-us/typography/fonts/font-faq) does not authorize distributing Windows font files separately. Check each font's terms before sharing materials.

### Optional tools and project files

- Supply a trusted copy of [yt-dlp](https://github.com/yt-dlp/yt-dlp#licensing) for authorized public links. Its packaged executables can include GPLv3+ code. For stem separation, supply your own compatible PyTorch, torchaudio and HDemucs weights. Verify the rights to the specific weights.
- [BandScribe 0.6.0](https://github.com/huanyinyueye/BandScribe/releases/tag/v0.6.0) runs separately. Review the terms for HTDemucs 6s, Beat This!, Dettato, [NVIDIA cuBLAS](https://docs.nvidia.com/cuda/eula/index.html) and the [ADTOF weights](https://huggingface.co/thebluescreen/adtof-drums-onnx). ADTOF weights carry [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The adapter copies required files into `private/models` in the run directory. Keep that directory out of shared packages. The optional [rhythm_audit.py](https://github.com/kiri603/To-Sheet-Music-Skill/tree/8776444b1ca002aa64790cf55868e6d985493cf1) by kiri603 is separately available under MIT.
- The plugin registers a local Skill. It ships without a remote service, upload endpoint, API credentials or user settings. The local tools do not call a model API. Configure and authorize any external review service separately.
- Recordings, lyrics, reference scores and outputs remain subject to their respective rights. Check permissions before sharing rehearsal materials, which may include audio, names and lyrics.

## 简体中文

**MimiScore 自有软件和 Skill 仅供个人非商业免费使用，禁止商业用途。** 按 [MimiScore 个人非商业使用许可 1.0](LICENSE)，个人可为非商业目的私下修改。出于非商业目的可免费转发完整、未经修改的发行包，并保留许可、署名和声明。第三方作品各自沿用原许可，MimiScore 的限制不影响这些许可授予的权利。

Windows、插件和源码三个 ZIP 包含 MimiScore 的代码、流程、文档和两段原创练习。`fixtures.py` 通过振荡器、噪声和包络生成 Glass Steps、Ferry Lights，无外部录音、商业音色或采样库。包中附有安装程序和 [Windows 依赖清单](skills/mimiscore/environment/windows-x64.lock.json)，不含第三方二进制、字体、模型权重或缓存。

### 安装时下载的组件

清单逐项列出来源网址、版本、字节数、SHA-256 和许可摘要。转发运行环境、缓存或集成版本前，请先核对各组件原始条款和附带声明。MimiScore 的转发许可仅覆盖自有部分。分发第三方二进制时，可能还需提供对应源码、许可全文和署名。

| 组件 | 用途与许可 |
|---|---|
| CPython 和 Node.js | 独立 Python 构建采用 PSF-2.0，Node.js 采用 MIT，均另附第三方声明。 |
| NumPy、SciPy 与音频库 | NumPy 和 SciPy 采用 BSD-3-Clause，另含其他库。[SoundFile](https://github.com/bastibe/python-soundfile) 采用 BSD-3-Clause，动态加载独立的 [libsndfile DLL，适用 LGPL](https://github.com/libsndfile/libsndfile/blob/master/COPYING)。保留原许可赋予的替换库和调试修改等权利。 |
| Python 辅助包 | typing-extensions 采用 PSF-2.0，cffi 采用 MIT-0，pycparser 采用 BSD-3-Clause，mido 采用 MIT，packaging 可选 Apache-2.0 或 BSD-2-Clause。 |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) 和 [FFmpeg](https://www.ffmpeg.org/doxygen/trunk/md_LICENSE.html) | Python 封装采用 BSD-2-Clause，用于定位解码程序。MimiScore 通过独立进程调用解码程序。锁定的 Windows wheel 内含 FFmpeg 9.0.2，适用 GPLv3 或更高版本，可对该程序运行 `-L` 查看条款。 |
| [alphaTab 1.9.0 源码](https://github.com/CoderLine/alphaTab/tree/v1.9.0) | © 2026 Daniel Kuschny and Contributors。Node 加载 alphaTab 读写 Guitar Pro 文件，适用 [MPL-2.0](https://www.mozilla.org/en-US/MPL/2.0/)。再分发该库时保留声明并提供受许可覆盖的对应源码获取方式。其 Bravura 字体和音色库分别适用 OFL-1.1 和 Apache-2.0。由 alphaTab 渲染的谱面请参阅[署名说明](https://alphatab.net/docs/attribution)。 |
| [MuseScore Studio](https://github.com/musescore/MuseScore#license) | 通过[命令行](https://musescore.org/en/handbook/4/command-line-usage)调用独立的 GPLv3 应用完成排谱和 PDF 导出。所含字体、音色和其他资源须分别核对。 |
| [pypdf](https://github.com/py-pdf/pypdf/blob/main/LICENSE)、[pypdfium2](https://github.com/pypdfium2-team/pypdfium2#licensing) 和 [fontTools](https://github.com/fonttools/fonttools) | pypdf 采用 BSD-3-Clause。pypdfium2 绑定可选 Apache-2.0 或 BSD-3-Clause，文档与示例另用 CC BY 4.0。PDFium 和所含依赖另有条款，保留 wheel 的 `LICENSES` 和 `BUILD_LICENSES`。fontTools 采用 MIT，另附 `LICENSE.external`。 |

PDF 页眉和页脚嵌入符合条件的本机 TrueType 字体子集。[文档嵌入权限](https://learn.microsoft.com/en-us/typography/fonts/font-faq)不授权单独分发 Windows 字体文件。分享材料前须核对具体字体条款。

### 可选工具与用户工程

- 获取已获授权的公开链接内容时，另备可信的 [yt-dlp](https://github.com/yt-dlp/yt-dlp#licensing)。其打包程序可能含 GPLv3+ 代码。分轨时另备相互兼容的 PyTorch、torchaudio 和 HDemucs 权重，逐项确认所用权重的授权。
- [BandScribe 0.6.0](https://github.com/huanyinyueye/BandScribe/releases/tag/v0.6.0) 是另备的独立程序。请核对 HTDemucs 6s、Beat This!、Dettato、[NVIDIA cuBLAS](https://docs.nvidia.com/cuda/eula/index.html) 和 [ADTOF 权重](https://huggingface.co/thebluescreen/adtof-drums-onnx)各自的条款。ADTOF 权重采用 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)。适配器会将所需文件复制到运行目录中的 `private/models`，对外分享时请排除该目录。另备的 [rhythm_audit.py](https://github.com/kiri603/To-Sheet-Music-Skill/tree/8776444b1ca002aa64790cf55868e6d985493cf1) 由 kiri603 以 MIT 发布。
- 插件声明本地 Skill，包中无远程服务、上传端点、API 凭据或用户配置。本地工具不调用模型 API。外部复核服务由使用者另行配置和授权。
- 录音、歌词、参考谱和输出各自适用相关权利与许可。排练材料可能含音频、署名和歌词，分享前须核对使用权限。
