# Third-party notices / 第三方声明

项目自有代码与原创资产采用 **AGPL-3.0-only**（见根 `LICENSE`）。各组件可能包含或依赖独立授权的第三方软件，其声明位于：

- [`arknights-progress/THIRD_PARTY_NOTICES.md`](arknights-progress/THIRD_PARTY_NOTICES.md)
- [`frostline/THIRD_PARTY_NOTICES.md`](frostline/THIRD_PARTY_NOTICES.md)
- [`maa-agent/THIRD_PARTY_NOTICES.md`](maa-agent/THIRD_PARTY_NOTICES.md)

Frostline 的 Windows 安装器内嵌 CPython 运行时与 `imgui-bundle`；对应候选许可证文本随安装后的 `LICENSES/` 分发，包括 Python、imgui-bundle、OpenSSL 与 XZ Utils 的通知。

**从 `v0.2.0-preview.6` 起，安装器也捆绑可移植 Maa-Agent 运行时。** payload 包含 AGPL-3.0-only 的 Maa-Agent 源码/工作区，以及安装元数据中保留的第三方许可证：MaaFw `5.14.3`（安装文件注明 LGPLv3；元数据未声明 SPDX 表达式）、MAAgentBinary `1.0.1`（安装文件注明 AGPLv3）、NumPy `2.5.5`（BSD 等多许可证及捆绑组件通知）、Pillow `13.0.0`（MIT-CMU/HPND 风格许可证及 SBOM）、StrEnum `0.5.0`（MIT）。这些文本位于安装后的 `Lib/site-packages/*.dist-info/licenses` 等原始元数据位置；对应源码/许可证也见 [`maa-agent/`](maa-agent/)。开发者 venv、pip、editable 元数据、`.runtime`、截图、个人配置和凭据未打包。LGPL 动态库替换/重链接义务、AGPL 对应源码及整体 SBOM 仍需最终人工法务复核；这不是已签核结论。官方 MAA/maa-cli、Core 资源、模拟器、ADB 配置、游戏数据和 AI API Key 仍不随包分发。

本项目不是官方游戏工具；所有游戏名称、角色与相关商标归其各自权利人所有。本项目不声称对任何官方游戏内容拥有权利。
