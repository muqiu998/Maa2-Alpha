# Source provenance / 源码来源与再分发边界

本仓库**源自一个新的、清理后的公开源码快照**，不是任何内部开发仓库的完整历史导出；当前公开历史由该快照及此后的公开迭代提交组成。

- `frostline/`：Frostline 自有原创代码与原创品牌资产，AGPL-3.0-only。删除的本地官方主题/图标、私人设置、运行日志与游戏数据不在快照中。原创生成器与许可文本随源码保留。
- `arknights-progress/`：DSH 路径进度面板的原创代码与测试，AGPL-3.0-only。可选活动标题映射不再随源码分发；用户如自行提供，须对来源和许可负责。
- `maa-agent/`：基于公开 Maa-Agent 工作区继续开发的修改版，AGPL-3.0-only；其上游与传递依赖的许可见该目录 `LICENSE`、`THIRD_PARTY_NOTICES.md` 和源清单。公开快照不包含开发者虚拟环境、MAA 资源、模型、官方图标或运行记录。

本项目不捆绑或再分发：

- 《明日方舟》官方立绘、CG、图标、Logo、游戏关卡表或 Wiki 标题数据库；
- MAA Core/CLI 二进制、OCR 模型、模板资源或模拟器；
- DeepSeek Harness 本身或任何 API 密钥、会话凭据。

AGPL 只覆盖项目贡献者有权许可的代码和原创资产，不会把第三方游戏内容或 Wiki 数据库“自动开源”。组件目录内的 `THIRD_PARTY_NOTICES.md` 记录已知第三方组件与边界；Frostline Windows 安装器的候选运行库通知随安装包 `LICENSES/` 附带。正式稳定发布前仍应由维护者/专业人员完成最终 SBOM 与法务复核。

本仓库不保留原始内部 Git 历史、旧 logo 对象、本地路径或受限素材；请仅通过公开 GitHub 仓库和 Releases 获取本项目。
