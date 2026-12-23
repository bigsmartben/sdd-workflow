# SDD Workflow

想从一句需求走到验收，可以启动完整工作流。只想澄清一个问题、调研现有代码或检查遗漏，也可以单独调用对应的技能。

下面以「导出筛选后的订单」为例。首次使用请先看[安装与初始化](#安装与初始化)。在编码助手中按它支持的方式选择技能，再粘贴提示词。把示例中的订单场景换成你的需求即可。

## 选择场景

| 入口 | 适用场景 |
| --- | --- |
| `sdd-workflow` | 统一入口（输入 `goal`）：自动分流至五个上游规格产出 Skill（`sdd-specify`、`sdd-research`、`sdd-refactor`、`sdd-bug`、只读 `sdd-converge`）、统一的 `sdd-tasks` / `sdd-implement` 工程闭环与结构化人工验收 |

在 Codex CLI 输入 `$sdd-workflow`，在 Claude Code 输入 `/sdd-workflow`，后面写上目标（`goal`）。
审核时通过门禁选项作答（如 `approve` / `reject` 或逐项选择）。中断后把原运行 ID 交给同一入口恢复。
Hook 不可用时，用项目固定版本执行 `workflow next <run_id> --json`，先核对已有证据。
参见[客户端配置、人工审核和恢复](docs/workflows/scenarios.md)。

每个需求契约都要交付 `spec.md` 和只含验收预期的 `uat.md`。只要新增或改变界面、交互或反馈状态，就必须生成 `prototype.html`，审核通过后按原型还原。保持界面和交互不变的内部重构等需求，在规格中声明 `NOT_APPLICABLE` 并说明原因，无需生成 HTML。执行证据与人工签收记录写入独立的 `EVD-###` / `DEC-###`，不得回写 `uat.md`。

## 从需求到交付

先使用 `sdd-workflow` 明确并评审需求契约，直接发送这段话：

```text
请启动 specify 工作流。客服要把订单列表中符合当前筛选条件的所有订单导出为 CSV，
包括其他分页的结果。只导出订单号、下单时间和金额。
请给我看 spec.md、可操作的 prototype.html 和只含预期的 uat.md，仅做评审不进入开发。
```

工作流会保存进度。审核通过冻结契约（`CONTRACT_APPROVED`）后，再由人工启动 `sdd-workflow` 提交交付目标，授权并执行 `sdd-tasks`、`sdd-implement`、交付物实测与只读 `sdd-converge`。

## 按场景单独使用技能

### 需求还在讨论

**`sdd-align` · 用仓库 DSL 输出结构化需求对齐契约**

```text
请对照订单列表界面和现有用例，用结构化需求对齐契约说明「导出当前页」「导出勾选项」和
「导出全部筛选结果」的差异。等我确认后，将约定的 DSL 符号沉淀到 .sdd/memory/domain.md。
```

**`sdd-align` · 用仓库 DSL 输出结构化方案对齐契约**

```text
请使用仓库 DSL 与项目宪章中的组件边界，输出结构化方案对齐契约，对比直接下载和后台生成
文件两种方案。从触发导出动作开始，追踪数据流向、等待态与失败重试归属。
```

**`sdd-research` · 接手旧项目，想知道现有能力能否复用**

```text
请从订单列表的筛选入口追踪到查询接口和数据模型，画出调用时序。
标出分页和权限过滤发生在哪里，附上代码位置，列出测试还没覆盖的分支。
```

**`sdd-research` · 要为大批量导出比较技术方案**

```text
请做一次 TECH 调研。以导出 10 万条订单为例，比较流式下载和后台生成文件的
内存占用、超时风险与恢复成本。注明来源和日期，把需要实测的假设单独列出。
```

**`sdd-constitution` · 需要把跨功能的约束写进项目宪章**

```text
请结合仓库调研结果和现有系统边界，更新项目宪章。所有批量读取操作都必须
遵守与单条读取相同的数据访问权限。列出这条原则影响的子系统，冲突处请我确认。
```

### 准备规格和验收场景

**`sdd-specify` · 需求已明确，想先试用原型**

```text
客服需要把符合当前筛选条件的所有订单导出为 CSV，跨页导出，仅包含订单号、
下单时间和金额。请生成 spec.md、可操作的 prototype.html 和 uat.md
中的期望验收场景，覆盖多页结果、没有匹配订单和无导出权限三种情况。
```

**`sdd-clarify` · 已有规格，但拆任务前还有决定要做**

```text
请检查订单导出规格中「没有匹配订单」的处理。按钮应禁用，还是允许下载只有表头的文件？
一次问我一个问题，把确认后的决定写回 spec.md。
```

**`sdd-checklist` · 评审时想知道需求是否写得足够具体**

```text
请生成一份需求评审清单，检查规格是否明确了跨页范围、金额单位、时间所在时区、
权限不足时的提示，以及空结果的处理。每项都要能对照规格回答。
```

### 从审核通过到交付

**`sdd-tasks` · 已审核规格、原型和验收场景，需要拆分工作**

```text
请根据已审核的订单导出规格、原型和验收场景生成 tasks.md。按依赖顺序排列工作包，
标明每个工作包对应的需求和验收场景，把技术选型留给实现阶段。
```

**`sdd-analyze` · 已有任务清单，想在动工前排查遗漏**

```text
请交叉检查 spec.md、prototype.html、uat.md 和 tasks.md。
重点看「全部筛选结果」是否被写成了「当前页」，以及无权限场景是否有对应任务。
列出冲突或遗漏及其文件位置。
```

**`sdd-implement` · 任务已就绪，需要实现并验证**

```text
请按 tasks.md 实现订单导出，自行选择符合项目宪章的技术方案。
用真实构建产物逐项运行 uat.md 中的验收场景，将实测结果和证据记入独立 EVD-### 记录，
不要修改 uat.md；无法执行的项请说明原因。
```

**`sdd-converge` · 已有实现，想找出还需要补做的工作**

```text
请对照已审核的规格、原型、验收场景和项目宪章只读检查现有实现，重点排查跨页漏单
和越权导出。仅输出 `CONVERGED` 或 `REMEDIATION_SPEC_READY` 结论，不直接修改 `tasks.md` 或代码。
```

## 安装与初始化

安装 `uv` 和 Git 后，只需一条 `uvx` 命令即可安装全局引导 Skill，无需先安装项目 CLI。请选择本仓库已验证的提交或标签：

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

在 Harness 中打开项目并调用 `sdd-init`。它会将 Core 安装到 `.sdd/`，
初始化或更新仓库根目录的 `AGENTS.md`，按当前 Harness 的约定注册这些 Skill，
并验证工作流交接。不需要向 `PATH` 添加命令。

**`sdd-init` · 首次在仓库中使用 SDD Workflow**

```text
请在当前仓库初始化 SDD Workflow，检查编码助手能否发现 13 个原子技能和统一的 `sdd-workflow` 入口，并报告验证结果。
```

## 关于项目

SDD Workflow 提供十三个可独立调用的原子 Skill、五份按需加载的 `sdd-implement` 指引和统一的可暂停、可恢复工作流入口 `sdd-workflow`。
引擎保存执行进度并运行只读确定性 `validate` 门禁（不包含 `shell` 步骤），编码助手（Harness）执行 Skill 并回报结果。Core 不会安装或启动编码助手。

本仓库是 `sdd-workbench` 中可独立安装的工作流子系统。同一项目还包括面向程序员的本地终端工作台 [SDD Terminal Workbench](https://github.com/bigsmartben/sdd-terminal-workbench)，以及面向普通用户的 Chatbox [SDD Harness](https://github.com/bigsmartben/sdd-harness)，其移动端和桌面端处于规划阶段。

参见[文档索引](docs/README.md)、[安装说明](docs/installation.md)、[快速上手](docs/quickstart.md)、[五类场景与人工审核/中断恢复](docs/workflows/scenarios.md)、[产物契约](docs/reference/scenario-contracts.md)、[CLI 协议](docs/workflows/cli.md)和[升级说明](docs/upgrade.md)。
原项目署名见 [NOTICE.md](NOTICE.md)，许可证见 [LICENSE](LICENSE)。
其他语言：[English](README.md)。
