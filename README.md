# Maa2 Alpha

Maa2 是一个面向《明日方舟》本地进度查看与受监督游戏控制的社区开源实验项目。本仓库是 **v0.1.0-alpha 未签名预发布**的源码总仓库，包含三个相对独立的组件：

| 目录 | 组件 | 作用 |
| --- | --- | --- |
| [`frostline/`](frostline/) | Frostline 桌面进度查看器 | 原创夜航主题、进度总览、活动/主线关卡、本地数据接入；Windows 自包含安装器由此组件构建 |
| [`arknights-progress/`](arknights-progress/) | DSH 进度面板插件 | 读取本机 MAA 运行记录，在 DeepSeek Harness 中展示关卡进度，并提供受控聊天桥 |
| [`maa-agent/`](maa-agent/) | Maa-Agent 游戏控制工作区 | 面向受监督游戏操作的 Agent 工作区与脚本；本 Alpha 不随安装器分发其运行依赖或游戏资源 |

## Alpha 状态与重要说明

- **这是未签名的开发者预览。** Windows 可能提示“未知发布者”；项目尚未声称达到稳定版或完整公开发布标准。
- **仅 Frostline 有安装器。** DSH 插件与 Maa-Agent 当前需要开发者按各自 README 配置；安装器不自动安装 DSH、Maa-Agent、MAA 资源、模拟器或游戏数据。
- **不附带官方游戏美术、关卡表或第三方 Wiki 标题表。** 原版/再分发的边界见各组件 `THIRD_PARTY_NOTICES.md`；主题、图标与封面为项目原创或用户自行提供的本地素材。
- **不启动游戏就不会操作游戏。** Frostline 的进度查看只读本地文件；游戏操作能力只存在于单独配置的 Agent 工作流，并应始终受用户监督。
- **AGPL-3.0-only**：项目自有代码与原创资产采用 GNU Affero General Public License v3.0 only。非盈利运营不等于“非商业许可”，也不授予任何第三方游戏美术、数据或 Wiki 内容的使用权。

## 下载与安装 Frostline（Alpha）

预发布资产由本仓库的 **Releases** 页面提供：

1. 下载 `Maa2Frostline-Setup-0.1.0-alpha.exe`。它是自包含的 Windows 安装器，内嵌本地 Python 运行时、`imgui-bundle`、Frostline 源码与许可证。
2. 可选：下载同页的 `SHA256SUMS.txt` 并核对安装器 SHA-256。
3. 在资源管理器中双击安装器。未签名提示是否继续由你决定；请只运行你信任来源的文件。
4. 正常情况可选择安装目录并完成安装。若当前未签名程序被系统拒绝写入默认用户目录，安装器会探测可写性，自动改用安装器旁的 `Maa2FrostlineInstalled` 并启用 **Portable install**（不创建开始菜单或 HKCU 卸载项）。
5. 安装结束可立即启动。首次没有数据时会显示原创夜航界面和配置指引。

关于已知限制：

- 标准每用户安装中的开始菜单/HKCU 注册路径在受限环境中仍未完成最终验收；便携模式已实际安装并启动。若失败，请查看安装器旁的 `Maa2Frostline-installer.log`。
- 安装器与启动器未做 Authenticode 签名，无公开时间戳。校验和只用于确认文件完整性，不代表 Windows 信任签名。
- 在做出正式稳定发布声明前，仍需最终第三方通知、SBOM 与法务复核。

### 提供你自己的本地数据

公开包不分发游戏数据。Frostline 可读取你自行提供的：

- `stage_table.json`：本地关卡表；
- MAA 运行目录（其下通常包含 `runs/`，里面是 MAA/Maa-Agent 的运行结果）；
- 可选的手动补录 JSON（剧情、教学、CLI 未进入运行目录的已验证记录）。

无数据首启页提供「选择关卡表…」「选择运行目录…」「手动补录（可选）…」和「保存并重新读取」。保存会校验路径并原子写入 Frostline 安装目录的 `config.json`，随后重启只读数据线程。也可手工配置 `config.json` 或 `MAA2_HOME`、`ARK_STAGE_TABLE`、`ARK_RUNTIME_DIR`、`ARK_MANUAL_STATE`，详见 [`frostline/README.md`](frostline/README.md)。

**不要提交或公开**自己的 `runtime/`、`runs/`、截图、`settings.json`、`config.json`、桥描述符、令牌、日志或任何私人数据。

## 从源码运行与验证

开发环境以 Windows、Python 3.12、Node.js 22/24 为主要参考。Frostline 的依赖见 `frostline/requirements.txt`；插件只使用 Node 内置模块。

```powershell
# Maa-Agent 离线测试（标准库/mock，不连接设备；从组件目录运行）
Push-Location maa-agent
python -m unittest discover -s tests
Pop-Location

# 插件测试（Node 内置测试运行器）
node --test arknights-progress/tests/chat-bridge.test.mjs arknights-progress/tests/progress-config.test.mjs

# Frostline 测试（需先准备带 imgui-bundle 的 Python 环境）
python -m unittest discover -s frostline/tests

# Frostline 无窗口运行时自检
python frostline/main.py --self-test
```

CI 工作流位于 `.github/workflows/tests.yml`。测试均为离线性质，不启动游戏、模拟器或真实设备；个别 POSIX/符号链接用例可能因平台权限跳过。

Frostline 安装器源码与离线构建说明见 [`frostline/packaging/windows/README.md`](frostline/packaging/windows/README.md)。应用内按钮的真实鼠标流程、注册式安装、签名的信任效果与不同机器的 DPI/字号仍属于发布验收事项，不由单元测试替代。

## 安全与隐私

- 聊天桥仅监听本机回环、使用随机令牌并限制描述符文件权限；不要把桥文件或令牌贴到 Issue。
- 漏洞或隐私问题请优先通过仓库的 GitHub Security Advisories 私下报告，不要在公开 Issue 中附带真实凭据、运行记录或截图。
- 本项目是非官方社区工具，与 Hypergryph、Yostar、MaaFramework、DeepSeek、Wiki 或其他相关方没有隶属或背书关系。

更多信息见 [`SECURITY.md`](SECURITY.md)、[`SOURCE_PROVENANCE.md`](SOURCE_PROVENANCE.md) 与 [`docs/releases/v0.1.0-alpha.md`](docs/releases/v0.1.0-alpha.md)。
