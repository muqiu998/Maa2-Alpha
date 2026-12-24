<div align="center">

<img src="./logo.png" alt="Maa-Agent Logo" width="256" />

# Maa-Agent

**让 Agent 看懂战局，用好你的干员。**

基于 maa-cli 与 MaaFramework 的明日方舟 Agent 工具集

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS-0078D4)
![Status](https://img.shields.io/badge/Status-Alpha-orange)
[![License](https://img.shields.io/badge/License-AGPL--3.0-blue)](./LICENSE)

**简体中文** | [English](./README.en.md)

[快速开始](#快速开始) · [干员档案](./docs/onboarding.md) · [Agent 指南](./AGENTS.md) · [问题反馈](https://github.com/TURLEing/Maa-Agent/issues)

</div>

## 项目介绍

Maa-Agent 为能够执行本地命令的 Agent 提供观察游戏、维护干员档案、运行作业和核验战果的工具。Agent 负责理解任务、挑选作业和分析异常；maa-cli 负责执行自动化任务；MaaFramework 提供截图、识别与必要的交互。

我们的终极愿景：根据自己的干员调整作业、自主完成活动关卡、结合局势思考并通关肉鸽，以及危机合约登顶！ 目前为 **Alpha** 版本，这些长期目标尚未全部实现。

## 亮点功能

- **环境诊断** — 逐项检查配置、MAA、识别资源和设备连接，返回具体修复提示；可额外验证截图与 OCR。
- **恢复证据** — 查询任务时汇总上下文、父任务、最后观测和日志路径，方便 Agent 处理执行中断。
- **观察游戏**：输出截图、OCR 与页面判断，让 Agent 在操作前确认现场。
- **维护干员档案**：通过 MAA 扫描已有干员，结合 PRTS 元数据整理名字、等级、精英阶段和职业分支，保留完整档案与精二列表。
- **在线抄作业**：支持 Agent 在线到作业网站寻找作业，并根据你的干员档案调整配队与作业，再执行战斗。
- **核验战果**：区分执行器结束与游戏通关，结合结算星数、剿灭击杀数等证据判断结果；无法确认时返回未知。
- **接入已有 Agent**：CLI 返回 JSON，[AGENTS.md](./AGENTS.md) 沉淀搜索作业、检查练度与分析替换干员的经验。

## 快速开始

### 1. 准备环境

安装 Python（已测试 3.13）、模拟器与游戏、ADB，以及官方 [maa-cli](https://github.com/MaaAssistantArknights/maa-cli) 和 MAA Core 资源。自行登录游戏，配置 maa-cli 的 `default` JSON profile，确保它能连接模拟器。

已验证 **Windows + MuMu + 国服**，并支持 **macOS Apple Silicon + MuMu** 部署。
Windows 验证版本为 maa-cli 0.7.5 / MAA Core 6.20.1；macOS 为 maa-cli 0.7.5 /
MAA Core 6.21.1，两者均使用 MaaFramework 5.14.3。具体验证范围见
[macOS 部署指南](./docs/macos.md)，配置字段与路径覆盖方式见 [配置说明](./docs/configuration.md)。

### 2. 安装并观察游戏

**macOS（Apple Silicon + MuMu）**：参照 [macOS 部署指南](./docs/macos.md)，在仓库根目录运行：

```bash
bash scripts/setup_macos.sh
.venv/bin/python -m maa_agent doctor
.venv/bin/python -m maa_agent observe
```

**Windows**：

```powershell
git clone https://github.com/TURLEing/Maa-Agent.git
cd Maa-Agent
python -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
.venv\Scripts\python.exe -m maa_agent doctor
.venv\Scripts\python.exe -m maa_agent observe
```

当前支持从源码目录安装和运行，尚未支持独立 wheel 安装流程。仓库不附带 MAA 模型、模板、游戏资源、社区作业或玩家账号数据。

### 3. 首先建立自己的干员档案

**首次配队前，请先完成 [干员档案初始化](./docs/onboarding.md)。** 扫描完整持有列表，而不只是精二干员，才能区分“没有这名干员”和“有，但尚未练成”。技能、专精与模组目前不在扫描范围内，需要另行确认。

初始化暂时由多个命令完成；切换账号后需要重新建立对应档案，当前尚无自动账号绑定。

### 4. 交给你的 Agent

让能够访问本地终端的 Agent 阅读 [AGENTS.md](./AGENTS.md)，然后给它具体任务，例如：

> 先观察当前游戏并检查干员档案，再寻找适合我现有干员的 H8-1 作业。核对关卡、技能与练度要求后执行，并通过结算画面确认是否三星。不要使用源石。

Maa-Agent 本身不内置模型，也不要求模型服务密钥；Agent 由你自己的工具提供。让你的 Agent 阅读这份说明和 [操作指南](./AGENTS.md)，它就知道如何操作了！

## 使用说明

运行 `python -m maa_agent --help` 查看完整参数。

| 命令 | 用途 |
| --- | --- |
| `doctor [--observe]` | 检查环境并提供修复提示；`--observe` 额外检查截图与 OCR |
| `setup-macos [--address ADDRESS]` | 发现 MuMu 实例并创建连接配置，保留已有配置 |
| `observe` / `verify` | 观察页面 / 核验结果 |
| `home` / `stage CODE` | 返回主页 / 在当前章节地图寻找关卡 |
| `annihilation --expected-stage NAME` | 进入并核对剿灭关卡 |
| `run-copilot FILE --expected-stage NAME` | 执行本地作业 |
| `poll RUN_ID --observe` | 查询任务并观察游戏 |
| `cancel RUN_ID` | 停止执行器；不会自动撤退 |
| `exit-battle --run-id RUN_ID --expected-stage CODE` | 停止执行器、退出对局并核验返回关卡页；[详细说明](./docs/battle-exit.md) |
| `resume --parent RUN_ID --actions FILE` | 原执行已停止且仍在战斗时续接动作 |

`run-copilot` 默认会修改第 4 编队，并可能消耗正常理智；当前禁用助战与理智药。关卡导航从当前章节地图开始，不能自动选择任意章节。运行记录默认保存在 `.runtime/`，账号档案、截图、日志及本地配置不应提交到仓库。

漏怪守护与当前编队（2026-12-21 新增）：

- `run-copilot FILE --expected-stage CODE --current-formation` 使用当前编队、不自动编队（自动编队失败时可以走这条已记录的执行路径）。
- `run-copilot` 用 `--mode normal|raid|hard` 明确声明关卡准备页当前选中的模式，缺省为 `normal`。worker 在启动执行器前核对关卡标题和底部模式控件：突袭已选中时右侧是「开始突袭」、左侧是「普通难度」；可突袭关卡处于普通模式时右侧是「开始行动」、左侧是「突袭模式」。声明与实际观察不符（包括突袭命令漏写 `--mode raid`）会在预检失败，不会启动执行器。`hard` 目前只能由调用方明确声明，见下方限制。
- 追加 `--abort-on-leak --max-attempts 3`（可选 `--guard-interval 0.5`）后，worker 会在 MAA CLI 运行期间以短间隔读取战斗顶部 HUD 的剩余生命值。确认生命下降后它立即停止 CLI、调用有验证的 `exit_battle`、重新进入同一关并用同一作业重试，最高 `--max-attempts` 次总尝试。`normal`/`raid` 的重开会核对模式：`raid` 只在观察到「突袭模式」控件时单击一次，随后必须重新观察同一关且读到「开始突袭」；否则以 `retry_navigation_failed` 停止，不再启动下一次战斗。`normal` 若回到突袭界面，也可通过可见的「普通难度」控件切回并核验。
- **磨难/险地（`--mode hard`）限制**：当前没有经过实机证据验证的磨难界面识别与自动切换，因此 `hard` 只能作为调用方声明记录；与突袭控件明显冲突会被拒绝，但不会声称已机器核验磨难界面。`--mode hard --abort-on-leak` 只允许 `--max-attempts 1`（多个尝试会在启动 worker/设备前直接报 `hard_auto_retry_unsupported`）；漏怪后仍会退出战斗，但**不会自动重开**。下一次须人工确认并选好磨难环境后再运行。不要把默认的 `normal` 用于磨难关卡。
- 结果仍在 `.runtime/runs/<run_id>/result.json`：`context.mode` 是声明的模式；`mode_check` 记录期望/观察到的模式、底部 OCR 标签与是否机器核验，`mode_verified` 对 normal/raid 为真、对仅声明的 hard 为假；守护尝试的 `retry_mode_check` 记录重开核验。`attempts` 记录每次的 leak/exit/after，顶层 `guard` 摘要显示基线、最后一次读数、`health` 与错误；只有非漏怪的最后一次结算会成为顶层 `after`/`game_result`。
- **守护健康状态不是装饰**：`guard.health` 为 `awaiting_baseline`（尚无连续两次有效基线）、`protecting`（基线已锁定、当前正常观察）、`degraded`（连续 3 次截图/OCR 异常阈值达到）、`recovered_after_degraded`（异常后恢复；历史降级仍保留）、`leak_confirmed`（已确认漏怪）。成功完成一次截图/OCR（即使是加载页/没有战斗 HUD）会打断连续错误计数，但不会伪造基线或漏怪证据。若任一守护尝试曾经 `degraded`、恢复过降级或结束时仍未建立基线，结果保留真实结算但增加 `guard_warning` 与 `guard_degraded_attempts`，最终结算的 `next` 为 `review_result_with_guard_warning`。这只是如实告警，不会声称已保护或已漏怪；须查看证据并人工复核。守护检测使用只读截图/OCR，不依赖 Agent 轮询。
- 实际开打过的运行结束时，worker 会自动清理早于本轮开始的旧截图（`observations` 里的图片和 `.runtime` 顶层旧截图），只保留本轮开始后的图片；作业 JSON、`runs/*/result.json`、OCR JSON 不会删除。清理摘要写入结果的 `evidence_cleanup` 字段。旧运行的截图路径可能因此失效，但文字 OCR 与结果仍可追溯。
- `HE-EX-7` 这类带中间段的活动关卡代码现在也能被 `exit_battle` 和 `open_stage` 识别与重开；主动放弃后“行动结束 / 理智返还”结果页按结算页关闭，使用右上角安全点击区。

## 当前进展

- [x] 环境诊断与逐项修复提示
- [x] 任务恢复证据汇总与观测及时保存
- [x] 游戏截图、OCR 与页面识别
- [x] 干员扫描、档案维护与精二列表
- [x] Agent 在线寻找作业，并结合干员档案调整配队与作业
- [x] 作业执行、进度查询、取消与有条件的战斗续接
- [x] 连贯退出战斗与返回关卡页核验
- [x] 结合结算画面核验战果
- [ ] 一键初始化干员档案与账号绑定
- [ ] 自动化作业匹配与干员替换评估工具
- [ ] 干员养成任务
- [ ] 活动关卡规划与连续攻略
- [ ] 肉鸽局势分析与自主决策
- [ ] 危机合约
      
## 参与开发

欢迎通过 [Issues](https://github.com/TURLEing/Maa-Agent/issues) 反馈问题或提交 Pull Request。复现信息请注明工具版本、游戏页面与相关命令，移除账号及个人信息。

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

简体中文为主要文档语言，英文入口为 [README.en.md](./README.en.md)。

## 致谢与许可

感谢 [MAA](https://github.com/MaaAssistantArknights/MaaAssistantArknights)、[maa-cli](https://github.com/MaaAssistantArknights/maa-cli)、[MaaFramework](https://github.com/MaaXYZ/MaaFramework)、[PRTS Wiki](https://prts.wiki/) 与 [PRTS 作业站](https://prts.plus/) 及其贡献者。Maa-Agent 是独立社区项目，项目代码采用 [GNU AGPL v3.0（AGPL-3.0-only）](./LICENSE)。第三方依赖、数据、作业及游戏相关素材的权利仍归各自权利人，详见 [第三方说明](./THIRD_PARTY_NOTICES.md)。
