# Changelog

本项目按时间记录公开里程碑。各版本完整说明保存在 [`docs/releases/`](docs/releases/)；当前推荐版本与下载以 [Releases](https://github.com/muqiu998/Maa2-Alpha/releases) 顶部标注为准。未签名预览均不是正式稳定版；真实模型、真机控制和最终法务签核另列边界。

## Unreleased — 待下一里程碑构建

- AI 设置页新增“清除当前地址已保存的 Key”：仅删除当前配置目标对应的 Windows 凭据；二次点击 10 秒内确认；保留路由配置并重置当前会话；失败不改动凭据，不显示或记录明文。
- 新增只读“环境健康”页与 `environment_health.py`：静态汇总真实/演示数据、AI 配置、Key 是否存在、内置 Maa-Agent 检测及应用内工具策略；明确外部 MAA/Core/ADB 与模拟器“未自动检查”，不运行 doctor、不触碰 ADB、不发网络请求。
- 补充凭据清除成功/失败/重复操作/不回显测试与环境健康纯逻辑测试。
- 新增 `dsh_integration.py`：只读检查安装痕迹和本机桥描述符；仅在描述符格式与回环地址有效时后台 GET `/state` 验证。不可用/未验证的 DSH 卡片不可选，旧 `provider=dsh` 未通过验证时不能重新保存；验证成功也只选择草稿，用户点击「保存 DSH 选择」才生效。不启动 DSH、不修改 profile、不复制或显示令牌、不自动授予完全权限。
- 新增 `local_model_discovery.py`：用户点击「发现本机模型」后在后台只探测 Ollama/LM Studio/vLLM/llama.cpp 的固定 `127.0.0.1` 默认端口，拒绝重定向、不扫描局域网、不发送 Key；成功后只填入未保存草稿并清除草稿中的旧 Key，仍需用户保存。未发现时保持手动配置路径。
- 环境健康页新增 DSH 可选会话状态；外部 MAA/Core/ADB 仍不自动探测。**这些源码改进尚未包含在 preview.14 安装器中，也未发新 Release。**

## v0.2.0-preview.14 — 2026-12-27

- AI 设置页主动提示优先选择支持 tools/function calling 的模型，并说明明确拒绝工具时自动降级为无工具纯聊天。
- 新增 `tool_activity.py`：本轮工具活动以琥珀色记录气泡展示，区分只读自动执行、需用户批准的控制、安全停止请求与未注册工具拒绝；只显示脱敏元数据，不显示参数或结果。
- 修正设置页、README 中仍写“只能只读、未捆绑 Maa-Agent”的过时文案。
- 路径测试改为结构化精确比较；依赖主程序/imgui 的 AI 白盒状态测试拆分并支持缺依赖时明确跳过。
- 清理三个组件目录下不再被 GitHub 执行的重复 workflow；重写 preview.14 说明为只列本版变化并建立本 CHANGELOG。
- 标准环境 Frostline 103 项：102 通过、1 权限跳过；无 imgui 轻量环境 103 项无错误、14 项相关跳过。未新增真实模型或真机验收。

## v0.2.0-preview.13 — 2026-12-26

- 修复真实内置 Maa-Agent 只读 `poll` 错误会带回本机绝对路径的问题。
- 不存在的 run 返回结构化 `maa_run_not_found`；其他 CLI 错误脱敏 Windows/UNC/POSIX 路径并限长。
- Frostline 96 项：95 通过、1 权限跳过；固定真实 CLI 输出到安全错误映射的回归测试。

## v0.2.0-preview.12 — 2026-12-26

- 独立停止跟踪对齐真实执行器终态，补入 `timed_out`；活动状态保持启动保护。
- 终态解除重复启动保护不等于确认游戏通关、撤退或关闭；结算仍需用户核实。

## v0.2.0-preview.11 — 2026-12-26

- 修复停止审计发布竞态：先落盘 `independent_stop` 记录，再发布界面停止提示。
- preview.10 的 CI 失败由本版修复并取代。

## v0.2.0-preview.10 — 2026-12-26

- 回复生成中点停止：同时取消模型流并请求取消本轮 AI 获批启动的任务。
- AI 流异常失败自动请求取消；完成后保留独立取消入口；未确认终态前拒绝 AI 再启动第二个任务。
- 取消只是停止请求，不保证撤退或关闭游戏。

## v0.2.0-preview.9 — 2026-12-26

- 仅在服务明确以 HTTP 400/422 拒绝 tools/function calling 时，重试一次无工具纯只读聊天并显示橙色降级提示。
- 认证失败、限流、无关参数错误、成功空响应等不会降级。

## v0.2.0-preview.8 — 2026-12-26

- 批准前检查 Copilot 作业 `stage_name` 与预期关卡一致、动作类型白名单、数量与 2 MB 大小限制。
- 确认卡显示动作统计与 SHA-256 前缀，屏幕动作明确提示人工审阅坐标。
- 批准后启动前重新核对完整哈希；文件改变或被删除则拒绝并要求重新批准。

## v0.2.0-preview.7 — 2026-12-26

- 修正安装包内 `THIRD_PARTY_NOTICES.md` 对已捆绑依赖的过时描述并重建；运行时功能同 preview.6。

## v0.2.0-preview.6 — 2026-12-26

- 安装器捆绑便携 Maa-Agent 源码与 MAAgentBinary、MaaFw、NumPy、Pillow、StrEnum、共享 CPython。
- 不含开发 venv、pip、`.runtime`、截图、用户配置或凭据；官方 MAA/maa-cli、Core、模拟器、ADB 仍需用户已有。
- 隔离安装自检确认内置后端可发现、Maa-Agent `--help` 可运行；未实际执行真实任务。

## v0.2.0-preview.5 — 2026-12-26

- 新增脱敏轮转本机审计 `ai_audit.jsonl`；只记录工具/批准/停止白名单元数据，不记聊天正文、Key、参数、结果或路径。
- 磁盘不可写不影响对话；坏行忽略，日志不随包上传。

## v0.2.0-preview.4 — 2026-12-26

- 统一规范 Maa-Agent root/python/runtime 的 resolve 路径，修复 Windows runner 短路径测试失败；取代 preview.3。

## v0.2.0-preview.3 — 2026-12-26

- 引入人工逐次批准门、只读状态查询、安全取消请求及受控 `maa_start_copilot` 包装。
- 默认拒绝、单待审批、随机 ID 恒定时间比对、拒绝/超时/停止不执行；模型不能批准。

## v0.2.0-preview.2 — 2026-12-26

- 直接 AI 新增三个只读进度工具与多轮 OpenAI 兼容工具循环。
- 严格参数验证与错误回传、轮次/调用上限；没有写文件、shell、网络工具或游戏控制。

## v0.2.0-preview.1 — 2026-12-26

- 新增应用内 AI 设置，OpenAI 兼容 API/本地模型流式只读聊天；API Key 使用 Windows Credential Manager。
- DSH 从必需项降为可选后端；远程强制 HTTPS、回环才允许 HTTP，错误脱敏且不跟随重定向。

## v0.1.0-alpha.1 — 2026-12-24

- 新增 Windows 自包含安装器、原创虚构演示自动入口、真实本机进度自动发现与数据选择。

## v0.1.0-alpha — 2026-12-24

- 首个公开源码快照：Frostline 原创界面、DSH 可选进度面板、Maa-Agent 受控执行工作区。
