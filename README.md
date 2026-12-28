# Maa2 Alpha

Maa2 是一个面向《明日方舟》本地进度查看与受监督游戏控制的社区开源实验项目。本仓库当前为 **v0.2.0-preview.14「自包含 Maa-Agent 运行时 + 人工批准门禁」未签名预发布**，包含三个相对独立的组件：

| 目录 | 组件 | 作用 |
| --- | --- | --- |
| [`frostline/`](frostline/) | Maa2 / Frostline 桌面应用 | 原创夜航主题、进度总览、本地数据接入与 **自选 AI 后端的只读聊天预览**；Windows 自包含安装器由此组件构建 |
| [`arknights-progress/`](arknights-progress/) | DSH 进度面板插件（可选集成） | 读取本机 MAA 运行记录，在 DeepSeek Harness 中展示关卡进度，并为原有可选的 DSH 聊天模式提供桥；不再是直接 AI 模式的前提 |
| [`maa-agent/`](maa-agent/) | Maa-Agent 游戏控制工作区 | 面向受监督游戏操作的 Agent 工作区与脚本；v0.2.0-preview.14 安装器捆绑其源码与可移植 Python 依赖（MaaFw/MAAgentBinary/NumPy/Pillow/StrEnum），仍不含官方 MAA/maa-cli、Core 资源、模拟器或用户凭据。直接 AI 的开始工具必须逐次人工批准，未授权不会执行。 |

## Alpha 状态与重要说明

- **这是未签名的开发者预览。** Windows 可能提示“未知发布者”；项目尚未声称达到稳定版或完整公开发布标准。
- **Frostline 安装打开即用。** 没有发现真实本地数据时，它会直接展示明确标注的原创虚构演示进度；发现本机已有的真实 MAA/关卡表数据时会自动切换，无需手写配置。演示不是你的游戏记录，也不会写入游戏或运行数据。
- **DSH 从必需依赖改为可选后端。** `0.2.0-preview.2` 支持应用内「AI 设置」、OpenAI 兼容 API / 本地模型及三个**只读进度工具**；模型需支持 tools/function calling。DSH 插件桥仅作可选旧后端。直接 AI 的只读查询自动执行；启动 Maa-Agent Copilot 必须逐次人工批准，模型不能自行批准。安装器自 preview.6 起内置可移植 Maa-Agent 运行时，但仍依赖用户已有官方 MAA/maa-cli/Core 资源和模拟器配置，不含官方游戏数据或用户凭据。
- **不附带官方游戏美术、关卡表或第三方 Wiki 标题表。** 原版/再分发的边界见各组件 `THIRD_PARTY_NOTICES.md`；主题、图标与封面为项目原创或用户自行提供的本地素材。
- **不启动游戏就不会操作游戏。** Frostline 的进度查看只读本地文件；游戏操作能力只存在于单独配置的 Agent 工作流，并应始终受用户监督。
- **AGPL-3.0-only**：项目自有代码与原创资产采用 GNU Affero General Public License v3.0 only。非盈利运营不等于“非商业许可”，也不授予任何第三方游戏美术、数据或 Wiki 内容的使用权。

## 下载与安装 Frostline（Alpha）

预发布资产由本仓库的 **Releases** 页面提供：

> **源码主干提示：** 公开 `main` 在 preview.14 后包含尚未构建发布的改进（显式清除已保存 Key、只读环境健康页、DSH 可选会话真实检测、本机模型主动发现）；它们不在 preview.14 安装器中，将在下一里程碑统一构建。未发布源码不等于已验收成品。DSH 仍是可选的旧后端：检测成功也不会自动切换，安装器不会自动注册插件或修改 DSH profile。

1. 下载 `Maa2Frostline-Setup-0.2.0-preview.14.exe`。它是自包含的 Windows 安装器，内嵌本地 Python 运行时、`imgui-bundle`、Frostline 源码、自选 AI 提供方、安全凭据与工具模块、可移植 Maa-Agent 及依赖、内置原创演示数据及许可证；约 163 MB，不随包附带 API Key、运行记录或用户配置。官方 MAA/maa-cli、Core 资源、模拟器和 ADB 需用户已有。
2. 可选：下载同页的 `SHA256SUMS.txt` 并核对安装器 SHA-256。
3. 在资源管理器中双击安装器。未签名提示是否继续由你决定；请只运行你信任来源的文件。
4. 正常情况可选择安装目录并完成安装。若当前未签名程序被系统拒绝写入默认用户目录，安装器会探测可写性，自动改用安装器旁的 `Maa2FrostlineInstalled` 并启用 **Portable install**（不创建开始菜单或 HKCU 卸载项）。
5. 安装结束即可打开使用。首次没有真实数据时直接进入原创夜航界面和完整虚构演示；顶部徽标、侧栏和底部均会标明“原创演示 · 非真实进度” / `ORIGINAL DEMO / FICTIONAL`。

关于已知限制：

- 标准每用户安装中的开始菜单/HKCU 注册路径在受限环境中仍未完成最终验收；便携模式已实际安装并启动。若失败，请查看安装器旁的 `Maa2Frostline-installer.log`。
- 安装器与启动器未做 Authenticode 签名，无公开时间戳。校验和只用于确认文件完整性，不代表 Windows 信任签名。
- 在做出正式稳定发布声明前，仍需最终第三方通知、SBOM 与法务复核。

### 在应用内选择自己的 AI（0.2.0-preview.14）

安装并打开后，左侧选择 **「AI 设置」**：

- **OpenAI 兼容 / 本地模型**：填写 Base URL、模型名与 API Key。DeepSeek API、OpenAI、OpenRouter、兼容网关以及本地 Ollama/LM Studio/vLLM 可按各自兼容性选用。远程必须使用 HTTPS；明文 HTTP 只允许 localhost/回环地址，本地服务可不填 Key。
- **API Key 安全保存**：存到当前用户的 Windows Credential Manager；普通配置文件 `ai_config.json` 仅保存路由字段和哈希凭据目标，不保存明文或回显。错误与日志会脱敏，不自动跟随重定向，避免向其他地址转发认证头。不要把 Key 写进 Issue、截图或仓库；可在系统凭据管理器撤销。
- **测试连接**：调用用户填写服务的 `/models`（不是测试平台默认额度）；部分兼容服务不提供模型列表时可手动填写模型直接聊天验证。
- **只读流式聊天与工具调用**：在「指挥」页输入，通过 `/chat/completions` 流式接收，可停止、清空对话。模型可按需调用 `get_progress_overview`、`list_chapters`、`get_current_chapter_stages`（可按 main/ex/story/tutorial 等过滤）查询应用的白名单进度投影。返回数据包括演示/真实标记、篇章摘要、目标、关卡模式/通关/星级/尝试次数；不包含本地路径、凭据、截图、原始运行记录或文件内容。模型需支持 OpenAI 兼容 tools/function calling；单纯聊天仍可使用。
- **人工批准与受控 Maa-Agent**：preview.6 的隔离安装自检确认内置 Maa-Agent 后端可用。`maa_agent_poll` 查询状态，`maa_cancel_run` 只请求取消；`maa_start_copilot` 先显示本次关卡、模式、次数、编队、超时与资源风险，只有用户点击“批准本次执行”才调用一次，拒绝/错误 ID/超时/停止都不执行，模型与工具结果不能调用批准接口。作业只允许运行目录顶层普通 JSON，模式次数严格限制，返回过滤证据路径。取消不保证已撤退或关闭游戏。**自动测试只用 fake runner；未实际执行内置 Maa-Agent 控制或真机/真实模型验收，不能保证每台环境开箱能运行任务。**
- **当前安全边界**：只有只读进度查询自动执行；Maa-Agent 开始是唯一需人工逐次批准的写操作；没有任意 shell、文件写入、通用网络或模型自定义工具。批准只对本次有效；停止请求独立于模型网络连接。消息、所需工具结果、进度与开始计划参数会发送到用户选择的 AI 服务；演示模式明确标为虚构，模型 API 费用由用户账号承担。
- **工具活动可见且脱敏**：`tool_activity.py` 在对话末尾显示琥珀色的本轮工具活动记录，逐条标出“只读查询·自动执行”“高风险控制·你未批准/已获你本次批准”“安全停止请求·自动执行”；记录仅含工具名、成功布尔、范围与批准结果，不显示参数、结果、Key 或路径，也不会写回模型上下文。AI 设置页同时提示优先选择支持 tools/function calling 的模型，并说明明确不支持时会自动降级为无工具纯聊天。
- **DSH 可选保留**：选择 DSH 后端后继续走原有插件桥、专用会话和人工完全权限流程。直接模式与 DSH 模式互不替代安全授权。

后续工具调用、权限确认与受控游戏控制仍是未完成阶段；本仓库不会把路线图描述成当前已具备的能力。

### 提供你自己的本地数据

公开包不分发游戏数据。Frostline 可读取你自行提供的：

- `stage_table.json`：本地关卡表；
- MAA 运行目录（其下通常包含 `runs/`，里面是 MAA/Maa-Agent 的运行结果）；
- 可选的手动补录 JSON（剧情、教学、CLI 未进入运行目录的已验证记录）。

**自动发现真实数据：** 后台只读线程按刷新间隔查找已有数据。优先级为显式 `MAA2_HOME` / `ARK_*` 覆盖、安装目录的 `config.json`、完整的本地工作区布局（从程序目录向上最多五层，必须同时存在 `data/stage_table.json` 与 `maa-agent/.runtime`）、用户数据目录 `%LOCALAPPDATA%\Maa2`。有效真实数据一旦可用，会自动替换演示，不需要重启。读取失败则继续显示演示并保留诊断原因。

**可选的手动接入：** 演示模式的「数据」页提供「选择关卡表…」「选择运行目录…」「手动补录（可选）…」和「保存并重新读取」。保存会校验路径并原子写入 Frostline 安装目录的 `config.json`，随后重启只读数据线程。也可手工配置 `config.json` 或 `MAA2_HOME`、`ARK_STAGE_TABLE`、`ARK_RUNTIME_DIR`、`ARK_MANUAL_STATE`，详见 [`frostline/README.md`](frostline/README.md)。公开演示完全由原创代码在内存中生成，不含官方关卡表、官方名称、星级或任何玩家真实进度。

**不要提交或公开**自己的 `runtime/`、`runs/`、截图、`settings.json`、`ai_config.json`、`config.json`、桥描述符、令牌、API Key、日志或任何私人数据。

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

- 使用第三方 AI 即表示你选择把对话内容与该服务商交互，受其条款、计费与数据处理规则约束；请勿发送不愿交给该服务商的信息，API 费用由用户自己的账号承担。
- 聊天桥仅监听本机回环、使用随机令牌并限制描述符文件权限；不要把桥文件或令牌贴到 Issue。AI Key 只应通过应用设置保存，绝不能提交到仓库。
- 漏洞或隐私问题请优先通过仓库的 GitHub Security Advisories 私下报告，不要在公开 Issue 中附带真实凭据、运行记录或截图。
- 本项目是非官方社区工具，与 Hypergryph、Yostar、MaaFramework、DeepSeek、Wiki 或其他相关方没有隶属或背书关系。

更多信息见 [`SECURITY.md`](SECURITY.md)、[`SOURCE_PROVENANCE.md`](SOURCE_PROVENANCE.md)、[`CHANGELOG.md`](CHANGELOG.md) 与当前版本说明 [`docs/releases/v0.2.0-preview.14.md`](docs/releases/v0.2.0-preview.14.md)。更早版本说明保留在 [`docs/releases/`](docs/releases/) 作为历史记录；其中旧功能或限制的描述不代表最新预览状态。
