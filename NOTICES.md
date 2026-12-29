# MimiScore · 来源与分发边界

本工具包包含本地编写的流程、代码和两段由 fixtures.py 生成的原创练习 Glass Steps、Ferry Lights。试奏波形由数学振荡器、噪声和包络生成。练习无外部录音、商业音色或样本。开启公开仓库、授予开源许可或分发前由权利人决定授权范围。未附带本项目的公开许可。排练包另含用户制作的乐谱与音频，可能保留署名和歌词。请另行核对其使用范围。

每项默认运行依赖的名称、来源网址、版本、字节数、许可提示和 SHA-256 均列在 skills/mimiscore/environment/windows-x64.lock.json。三个包只带清单与安装代码，不含第三方二进制、模型、字体或缓存。

- CPython 独立构建、Node.js、科学计算库和辅助库含独立许可及捆绑组件声明。FFmpeg 实际构建条款可用其 -L 查看，另注意 libsndfile。
- alphaTab、MuseScore、PyMuPDF 的许可提示分别见清单中 MPL、GPL、AGPL 或商业选项。谱字、内嵌字体与系统字体各按原始来源核对。转发运行环境、公开集成软件或商用前需另查组件及其组合的许可义务。
- 可选取源命令通过另备的 yt-dlp 请求指定公开地址。额外的 Torch、torchaudio 和 HDemucs 权重由操作者另备，须自行确认来源与使用许可。轻量安装不会下载它们。
- 插件清单声明本地技能。无远程服务、上传端点、API 消费、用户配置或模型凭据。可选文字复核由使用者另行配置和授权。录音、歌词、参考谱与制作出的谱面由各自权利和许可决定。
- 可选 [BandScribe 0.6.0](https://github.com/huanyinyueye/BandScribe/releases/tag/v0.6.0) 是另备的外部程序。依赖的模型另有许可，尤其 ADTOF 权重登记为 CC BY-NC-SA 4.0。不得据主程序开源许可推定模型、驱动或输出可分发。另备的 [rhythm_audit.py](https://github.com/kiri603/To-Sheet-Music-Skill/tree/8776444b1ca002aa64790cf55868e6d985493cf1) 由 kiri603 以 MIT 发布。两者均非随包组件。
