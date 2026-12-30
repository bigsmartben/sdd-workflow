# SDD Workflow

用户只需通过唯一的项目业务入口 `sdd-workflow` 表达目标，无需挑选角色、背诵步骤或记忆十余个垂直 Skill。系统由五个写入主权互斥的逻辑 Role 与九个高内聚 Command 模块组成，以版本化 JSON SSOT 契约与 Engine 原生确定性落盘驱动八个逻辑阶段。参见 [Core 概览](docs/overview/core.md)、[产物契约](docs/reference/scenario-contracts.md) 与 [Role 与 Command 参考](docs/reference/agentic-sdd.md)。

首次使用请先完成[安装与初始化](#安装与初始化)，随后在编码助手（Harness）中直接调用 `sdd-workflow`。

## 运行架构

| 层级 | 核心职责 |
| --- | --- |
| **用户级引导（`sdd-init`）** | 通过 `uvx --from <approved-source> sdd install` 仅全局安装一次。负责项目级 Core 与共享入口安装、`AGENTS.md` 受管入口机械初始化及可选续跑 Hook 说明。 |
| **唯一项目业务 Skill（`sdd-workflow`）** | 直接安装于 `.agents/skills/sdd-workflow/SKILL.md`（`workflow run sdd --input "goal=..."`），驱动 Engine 循环、按当前请求交接完整逻辑 Role 契约（`--role` / `--mode`），并以严格选项呈现真人门禁。 |
| **五个逻辑 Role** | `sdd-analyst`（需求分析师）、`sdd-architect`（架构师）、`sdd-planner`（工程规划师）、`sdd-implementer`（软件工程师）、`sdd-qa`（独立 QA）。SDD 定义职责与隔离边界，执行载体由 Harness 自主决定。 |
| **9 个按需 Command 模块与 5 份专项 Guide** | 安装于 `.sdd/commands/` 与 `.sdd/commands/implement/guides/`（`FEATURE`、`BUGFIX`、`RESEARCH`、`DEMO`、`REFACTOR`），仅由所属 Role 按需加载，不注册为独立业务 Skill 或 Agent。 |
| **确定性 Workflow Engine** | 运行唯一内置 `workflows/sdd/workflow.yml`（`checkpoint_schema: 4`、`data_contract_version: 3`），在门禁结算时通过 `FileHelper` 原子落盘 `DEC-###.json`、`contract.json`（`APPROVED`/`ABANDONED`）冻结、`acceptance.json` UAT 轮次与场景状态，强制严格选项门禁与只读 `validate` 检查（`validate_contract`、`validate_qa_coverage`、`verify_authorization`、`compute_task_assignment`、`evaluate_cycle`、治理基线与准出守卫），零 `shell` 步骤、零 `prompt` 步骤，05–07 工程循环内零真人业务决策节点。 |

系统将真人交互收口为两种方式：（1）在当前对话中阅读精简摘要或体验交互原型，并用自然语言提出反馈；（2）在**三个独立、不可合并的强制门禁**上做显式严格选择（绝不从自然语言或沉默自动推断）：

1. **需求确认（Requirement Confirmation）**——在编写规格与原型之前，先确认精简需求摘要（目标、纳入/排除范围、约束与版本基线）。
2. **原型 / 非 UI 规格评审（Prototype / Spec Review）**——有界面变更时直接体验 `prototype.html`，无界面变更（`NOT_APPLICABLE`）时评审精简规格摘要；此步骤**仅冻结规格**（`REVIEW_APPROVAL`），不触发开发。
3. **独立交付授权（Delivery Authorization）**——在规格冻结后单独选择全量授权、两步法部分范围授权或暂缓开发（`DELIVERY_AUTHORIZATION`）。

持久化工程工件（`.sdd/governance.json`、`contract.json`、只含验收预期的 `uat.json`、`tasks.json`、`acceptance.json`、专项工作包 JSON、`EVD-###.json` 与 `DEC-###.json`）100% 为版本化 JSON SSOT 契约——非 JSON 项目工件仅保留 `AGENTS.md` 与适用 UI 场景下的 `prototype.html`。支持按 ID 按需读取（含 `.sdd/contracts/domain-rules.json`，覆盖 7 类需求与 12 个垂直领域）及受控原子更新。在规格冻结或专项工作包授权前，Engine 确定性校验与上下文隔离的独立 QA 会逐维检查覆盖率（每维均须 100% 且无未决关键项/冲突）。纯治理、调研、缺陷或重构需求绝不虚构 Feature 契约或改写 `.sdd/feature.json`。

## 用 `sdd-workflow` 表达目标

在 Codex CLI 输入 `$sdd-workflow`（或在其他 Harness 使用对应 Skill 语法）并直接写出你的目标：

- **分析并完整交付新功能（阶段 01–07）**

  ```text
  给现有订单列表增加跨页 CSV 导出（包含订单号、下单时间、金额），帮我分析并开发。
  ```

  Analyst 先整理需求摘要供你完成**需求确认**；确认后再产出内部规格、UAT 与可体验原型并经 QA 独立评审；你在**原型 / 规格评审**中仅确认冻结，再在独立的**交付授权**中明确全量或部分范围授权；随后 Planner、Implementer 与 QA 在阶段 05–07 自主完成规划、开发、测试与授权内纠偏，无需反复打断你做业务决策。

- **仅梳理规格与原型，不进入开发（阶段 01–04）**

  ```text
  只梳理会员积分需求并输出原型，先不要开发。
  ```

  完成需求确认、QA 独立评审与真人确认冻结后直接结束，零工程授权询问，零 Planner/Implementer 调用与代码变更。

- **按已批准规则修复缺陷**

  ```text
  按已批准规则，登录失败五次应锁定，第六次还能登录，请修复。
  ```

  Analyst 登记 `F-###` 与复现证据，确认最小修复范围后进入统一的 Planner → Implementer（BUGFIX Guide）→ QA 复验闭环，产出修复前后回归对照证据。

- **组合需求：调研 + 可运行 Demo + 条件集成**

  ```text
  调研本地检索，做可运行 Demo，验证可行后再集成。
  ```

  分列研究、Demo 与条件集成三项义务；假设被证伪仅阻断依赖可行性的 `FEATURE`，独立 Demo 仍以真实运行验证，绝不以研究报告替代 Demo。

- **只读合规审计（零修改）**

  ```text
  只检查当前实现是否符合已批准规格，不要修改任何文件。
  ```

  `sdd-qa` 以严格只读 `sdd.converge(AUDIT)` 输出带范围与依据的偏差报告后直接结束，不写工单、不改代码、不索取修复授权。

- **显式退役资产清理**
  - 仅在明确提出清理时由 `sdd-architect` 执行 `sdd.refactor(CLEANUP_PLAN)` → 真人确认 → 基准提交复核 → 由 `sdd-implementer` 执行 `sdd.implement(CLEANUP_APPLY)`，绝不自动触发。

详见[八阶段流程、门禁与中断恢复](docs/workflows/scenarios.md)。

## 安装与初始化

安装 `uv` 和 Git 后，通过一条 `uvx` 命令安装全局 `sdd-init` 引导 Skill（不向 `PATH` 添加全局命令）：

```bash
uvx --from 'git+https://github.com/bigsmartben/sdd-workflow@<commit-or-tag>' sdd install
```

在每个要接入的 Harness（Codex CLI、agy CLI 或 GitHub Copilot CLI）中打开仓库并调用 `sdd-init`。三个 CLI 共用同一份 `.agents/skills/sdd-workflow/SKILL.md`，分别确认本地模型映射。模型升级后，重新运行 `sdd-init` 刷新当前 Harness 的角色实例。

1. 安装锁定版本 Core 资产至 `.sdd/`（`.sdd/roles/`、`.sdd/commands/`、`.sdd/contracts/`、`.sdd/scripts/`、`.sdd/templates/`），并将唯一项目 Skill 直接安装至 `.agents/skills/sdd-workflow/SKILL.md`（由 `.sdd/core.manifest.json` 追踪）。
2. 机械初始化或增量更新 `AGENTS.md` 中的受管入口段落，保留用户自有内容。治理规则仅保存在 `.sdd/governance.json` 中。初始文件仅为种子，首次正式工作前须完成[宪章审批](docs/reference/agentic-sdd.md#governance-admission)。
3. 按确认的模型档位和推理强度生成并校验五个原生角色实例。
4. 验证共享入口与工作流可用性（可选续跑 Hook `guard.py` 与 `verify.py` 随 `sdd-init` 分发，按需独立启用，不影响基础初始化）。

```text
请在当前仓库初始化 SDD Workflow：安装锁定版本 Core 资产与共享入口 `.agents/skills/sdd-workflow/SKILL.md`，更新 `AGENTS.md` 机械索引，并报告验证结果。
```

## 关于项目

本仓库是 `sdd-workbench` 中可独立安装的工作流子系统，配套项目包括 [SDD Terminal Workbench](https://github.com/bigsmartben/sdd-terminal-workbench) 与 [SDD Harness](https://github.com/bigsmartben/sdd-harness)。

参见[文档索引](docs/README.md)、[安装说明](docs/installation.md)、[快速上手](docs/quickstart.md)、[八阶段场景与恢复](docs/workflows/scenarios.md)、[产物契约](docs/reference/scenario-contracts.md)、[CLI 协议](docs/workflows/cli.md)和[原地升级说明](docs/upgrade.md)。
原项目署名见 [NOTICE.md](NOTICE.md)，许可证见 [LICENSE](LICENSE)。
其他语言：[English](README.md)。
